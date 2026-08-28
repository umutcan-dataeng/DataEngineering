# Databricks notebook source
# MAGIC %md
# MAGIC ### 06_fetch_core.py
# MAGIC CORE API (/search/works) ile domains.yml'deki core_api kaynaklarından
# MAGIC metadata + (varsa) fullText çeker. 04_fetch_pubmed.py'nin PubMed
# MAGIC karşılığı, ama fark önemli: CORE çoğu zaman fullText'i AYNI çağrıda
# MAGIC search response'un içinde veriyor - 02+03 (arXiv: ayrı PDF-indir adımı)
# MAGIC değil, PubMed'in "detay çekimi tek adımda" mantığına daha yakın.
# MAGIC fullText boş/kısa kalan makaleler için full-text fallback
# MAGIC 07_core_fulltext_fallback.py'nin işi.

# COMMAND ----------

dbutils.widgets.text("core_api_key", "")
CORE_API_KEY = dbutils.widgets.get("core_api_key")

# COMMAND ----------

import requests
import time
import json
import re
import yaml
from pyspark.sql.types import StructType, StructField, StringType

with open("/Volumes/workspace/default/config_domain/domains.yml", "r") as f:
    domains_config_yaml = yaml.safe_load(f)

# COMMAND ----------

CORE_BASE = "https://api.core.ac.uk/v3"
HEADERS = {"User-Agent": "ArticlesPipeline/1.0 (mailto:umutcan.okumus23@gmail.com)",
           "Accept": "application/json"}
if CORE_API_KEY:
    HEADERS["Authorization"] = f"Bearer {CORE_API_KEY}"

# Kayıtsız (keyless) kullanım: 10 saniyede 5 tekil istek (CORE'un resmi
# limiti). Bir source için TEK search/works çağrısı (limit=100'e kadar tek
# istekte) yeterli olduğundan - arXiv/PubMed'deki gibi makale başına ayrı
# zenginleştirme çağrısı YOK - kaynaklar arası 2.2sn bekleme fazlasıyla
# güvenli tarafta kalır.
BEKLEME_SANIYE = 3.0


def _core_istek(params: dict, max_deneme: int = 5) -> dict | None:
    """
    04_fetch_pubmed.py'deki _eutils_istek ile AYNI retry/backoff mantığı.
    CORE'un 429 davranışı diğer API'lerle aynı varsayılıyor (üstel geri
    çekilme + sabit tavan), resmi dokümantasyonda özel bir Retry-After
    formatı belirtilmiyor.
    """
    for deneme in range(1, max_deneme + 1):
        try:
            response = requests.get(
                f"{CORE_BASE}/search/works", params=params,
                headers=HEADERS, timeout=30,
            )
        except requests.exceptions.RequestException as e:
            bekleme = 10 * deneme
            print(f"  [CORE] Bağlantı hatası (deneme {deneme}/{max_deneme}): {e}")
            time.sleep(bekleme)
            continue

        if response.status_code == 200:
            return response.json()
        if response.status_code == 429:
            bekleme = 10 * deneme
            print(f"  [CORE] 429 rate limit (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
            time.sleep(bekleme)
        else:
            print(f"  [CORE] Beklenmeyen HTTP {response.status_code}: {response.text[:200]}")
            return None

    print(f"  [CORE] {max_deneme} denemeden sonra vazgeçildi.")
    return None

# COMMAND ----------

import re as _re

_REFERANS_DESENI = _re.compile(r'\n\s*(references|bibliography)\s*\n', _re.IGNORECASE)


def _referanslari_kes(tam_metin: str) -> str:
    """03_arxiv_pdf_parse.py'deki referanslari_kes ile AYNI mantık - CORE'un
    fullText alanı da genelde ham/az işlenmiş PDF metnidir, aynı kesme
    kaynakça bölümünü embed dışı bırakır."""
    eslesme = _REFERANS_DESENI.search(tam_metin)
    if eslesme:
        return tam_metin[:eslesme.start()].strip()
    return tam_metin


def _core_tarih_normalize(work: dict) -> str | None:
    """
    01/02/04 ile AYNI hedef format: arXiv'in ISO 8601'i (yyyy-MM-dd'T'HH:mm:ss'Z').
    CORE 'publishedDate' alanını genelde bu formata yakın (ör. '2020-05-12')
    veriyor ama garantili değil - sadece 'yearPublished' dolu olabilir.
    04_fetch_pubmed.py'deki _pubdate_parse ile AYNI "eksikleri 01 ile
    doldur" stratejisi.
    """
    tarih = work.get("publishedDate")
    if tarih:
        # Zaten "2020-05-12" ya da "2020-05-12T00:00:00" gibi gelebilir -
        # sadece ilk 10 karakteri (tarih kısmını) alıp saat kısmını sabitliyoruz.
        return f"{tarih[:10]}T00:00:00Z"
    yil = work.get("yearPublished")
    if yil:
        return f"{yil}-01-01T00:00:00Z"
    return None


def _core_yazarlari_parse(work: dict) -> list[str]:
    yazarlar = []
    for a in (work.get("authors") or []):
        if isinstance(a, dict) and a.get("name"):
            yazarlar.append(a["name"])
        elif isinstance(a, str):
            yazarlar.append(a)
    return yazarlar

# COMMAND ----------

MIN_FULLTEXT_UZUNLUK = 500  # bundan kısa fullText, "gerçek tam metin" sayılmaz
# Canlıda doğrulandı: anonim/key'siz erişimde CORE, fullText alanına gerçek
# metin yerine bu sabit uyarı string'ini koyuyor. MIN_FULLTEXT_UZUNLUK zaten
# bunu (36 karakter) örtük olarak eliyor, ama örtük davranışa güvenmek yerine
# AÇIKÇA kontrol ediyoruz - hem okunabilirlik hem ileride CORE bu mesajın
# metnini değiştirirse (uzunluk eşiği yine de güvenli tarafta kalır).
CORE_FULLTEXT_KISITLI_MESAJI = "Not available for public API users."

def _core_sonuclari_makaleye_cevir(sonuclar: list, domain_name: str, source_adi: str, dal: str) -> list[dict]:
    """
    Tek bir search/works yanıtındaki 'results' listesini, raw_articles
    sözleşmesine uygun makale dict'lerine çevirir. Hem ilk deneme hem de
    gecikmeli tekrar deneme (aşağıdaki iki-geçişli döngü) bu fonksiyonu
    çağırıyor - dönüşüm mantığı TEK yerde, tekrar edilmiyor.
    """
    makaleler = []
    for work in sonuclar:
        core_id = work.get("id")
        if not core_id:
            continue

        fulltext_ham = (work.get("fullText") or "").replace("\x00", "").strip()
        if fulltext_ham == CORE_FULLTEXT_KISITLI_MESAJI:
            fulltext_ham = ""  # key'siz erişim kısıtlaması - gerçek içerik değil
        fulltext_var_mi = len(fulltext_ham) >= MIN_FULLTEXT_UZUNLUK
        full_text = _referanslari_kes(fulltext_ham) if fulltext_var_mi else None

        makaleler.append({
            "domain": domain_name,
            "source": source_adi,
            "title": (work.get("title") or "").strip(),
            "link": f"https://core.ac.uk/works/{core_id}",
            "published": _core_tarih_normalize(work),
            "summary": (work.get("abstract") or "").strip() or None,
            "full_text": full_text,
            "source_type": "core_api",
            "doc_type": "full_paper" if fulltext_var_mi else "abstract_only",
            "extra": json.dumps({
                "core_id": core_id,
                "doi": work.get("doi"),
                "authors": _core_yazarlari_parse(work),
                "download_url": work.get("downloadUrl"),
                "source_fulltext_urls": work.get("sourceFulltextUrls") or [],
                "dal": dal,
                "core_fulltext_kontrol_edildi": fulltext_var_mi,
            }),
        })
    return makaleler


def fetch_core_domain_articles(domain_config: dict) -> list[dict]:
    """
    01/02/04 ile AYNI çıktı sözleşmesi (domain, source, title, link,
    published, summary, full_text, source_type, doc_type, extra) - stg_articles
    hangi source_type geldiğini bilmeden aynı şekilde işleyebilsin diye.

    İKİ GEÇİŞLİ (deferred retry) TASARIM: Canlıda gözlemlendi - domains.yml'de
    SONRA gelen kaynaklar (ör. core_cevre, core_enerji), önceki kaynakların
    biriktirdiği rate-limit baskısını yiyip 5 denemede de 429 alıp
    ATLANIYORDU. Sonuç: liste sırasına bağlı SİSTEMATİK bir önyargı - hep
    aynı dallar sığ kalırdı, kaynağın kendi kalitesiyle alakasız.
    Çözüm: bir kaynak ilk geçişte başarısız olursa hemen pes etmek yerine
    'basarisiz_kaynaklar'a not düşülüyor, TÜM liste bitince onlar TEKRAR
    denenıyor - diğer kaynakları işlerken geçen doğal süre (~1-2 dakika),
    ekstra bekleme eklemeden rate-limit penceresinin boşalmasına yetiyor.
    """
    domain_name = domain_config["name"]
    makaleler = []
    basarisiz_kaynaklar = []

    core_kaynaklari = [s for s in domain_config["sources"] if s.get("type") == "core_api"]

    # --- 1. geçiş: tüm kaynakları sırayla dene ---
    for source in core_kaynaklari:
        sorgu = source["core_sorgu"]
        max_sonuc = min(source.get("max_sonuc", 20), 100)
        dal = source.get("dal")

        print(f"[CORE] '{sorgu}' için aranıyor (max {max_sonuc}, dal={dal})...")
        yanit = _core_istek({"q": sorgu, "limit": max_sonuc})
        time.sleep(BEKLEME_SANIYE)

        if not yanit:
            print(f"  [CORE] '{source['name']}' 1. geçişte başarısız - "
                  f"liste sonunda TEKRAR denenecek (deferred retry).")
            basarisiz_kaynaklar.append(source)
            continue

        sonuclar = yanit.get("results", [])
        kisitli_sayisi = sum(
            1 for w in sonuclar if (w.get("fullText") or "").strip() == CORE_FULLTEXT_KISITLI_MESAJI
        )
        print(f"[CORE] {len(sonuclar)} makale bulundu "
              f"({kisitli_sayisi} tanesinde fullText key kısıtlaması var - "
              f"07_core_fulltext_fallback.py downloadUrl/sourceFulltextUrls ile deneyecek).")
        makaleler.extend(_core_sonuclari_makaleye_cevir(sonuclar, domain_name, source["name"], dal))

    # --- 2. geçiş: SADECE 1. geçişte başarısız olanlar, bir kez daha ---
    if basarisiz_kaynaklar:
        print(f"\n[CORE] Gecikmeli tekrar deneme: {len(basarisiz_kaynaklar)} kaynak "
              f"({', '.join(s['name'] for s in basarisiz_kaynaklar)})")
        for source in basarisiz_kaynaklar:
            sorgu = source["core_sorgu"]
            max_sonuc = min(source.get("max_sonuc", 20), 100)
            dal = source.get("dal")

            print(f"[CORE] (gecikmeli) '{sorgu}' için tekrar aranıyor (max {max_sonuc}, dal={dal})...")
            yanit = _core_istek({"q": sorgu, "limit": max_sonuc})
            time.sleep(BEKLEME_SANIYE)

            if not yanit:
                print(f"  [CORE] '{source['name']}' gecikmeli denemede de başarısız - "
                      f"bu çalıştırmada ATLANIYOR (bir sonraki DAG/manuel çalıştırmada tekrar denenecek).")
                continue

            sonuclar = yanit.get("results", [])
            kisitli_sayisi = sum(
                1 for w in sonuclar if (w.get("fullText") or "").strip() == CORE_FULLTEXT_KISITLI_MESAJI
            )
            print(f"[CORE] (gecikmeli) {len(sonuclar)} makale bulundu ({kisitli_sayisi} kısıtlı fullText).")
            makaleler.extend(_core_sonuclari_makaleye_cevir(sonuclar, domain_name, source["name"], dal))

    return makaleler

# COMMAND ----------

tum_core_makaleleri = []
for domain in domains_config_yaml["domains"]:
    tum_core_makaleleri.extend(fetch_core_domain_articles(domain))

print(f"\nToplam {len(tum_core_makaleleri)} CORE makalesi çekildi.")

# COMMAND ----------

schema = StructType([
    StructField("domain", StringType(), True),
    StructField("source", StringType(), True),
    StructField("title", StringType(), True),
    StructField("link", StringType(), True),
    StructField("published", StringType(), True),
    StructField("summary", StringType(), True),
    StructField("full_text", StringType(), True),
    StructField("source_type", StringType(), True),
    StructField("doc_type", StringType(), True),
    StructField("extra", StringType(), True),
])

if tum_core_makaleleri:
    df_core = spark.createDataFrame(tum_core_makaleleri, schema=schema)
else:
    df_core = spark.createDataFrame([], schema=schema)
    print("UYARI: Hiç CORE makalesi çekilmedi.")

# COMMAND ----------

from pyspark.sql.functions import lit

if "published_ts" not in df_core.columns:
    df_core = df_core.withColumn("published_ts", lit(None).cast("timestamp"))
if "summary_clean" not in df_core.columns:
    df_core = df_core.withColumn("summary_clean", lit(None).cast("string"))

if spark.catalog.tableExists("workspace.default.raw_articles"):
    # 04_fetch_pubmed.py ile AYNI MERGE deseni: full_text/doc_type SADECE
    # search anında fullText bulunduysa güncellenir (WHEN MATCHED bunu
    # kapsamıyor bilerek) - 07_core_fulltext_fallback.py'nin sonradan
    # kazandırdığı full_text'i buradan gelen None'larla EZMEMEK için.
    # Ama BU makale search'te zaten full_paper olduysa (doc_type='full_paper'
    # ile geldi), o durumda güncellemek GÜVENLİ - aşağıdaki UPDATE full_text/
    # doc_type'a hiç dokunmuyor, sadece title/summary/extra tazeleniyor,
    # tıpkı 04'teki gibi. Yeni satırlar (WHEN NOT MATCHED) doğal olarak
    # kendi full_text/doc_type'ıyla INSERT edilir.
    df_core = df_core.dropDuplicates(["link"])
    df_core.createOrReplaceTempView("core_yeni_veri")

    spark.sql("""
        MERGE INTO workspace.default.raw_articles AS hedef
        USING core_yeni_veri AS kaynak
        ON hedef.link = kaynak.link
        WHEN MATCHED THEN UPDATE SET
            hedef.title = kaynak.title,
            hedef.summary = kaynak.summary,
            hedef.extra = kaynak.extra
        WHEN NOT MATCHED THEN INSERT (
            link, title, domain, source, published, summary, full_text,
            source_type, doc_type, extra, published_ts, summary_clean
        ) VALUES (
            kaynak.link, kaynak.title, kaynak.domain, kaynak.source, kaynak.published,
            kaynak.summary, kaynak.full_text, kaynak.source_type, kaynak.doc_type,
            kaynak.extra, kaynak.published_ts, kaynak.summary_clean
        )
    """)
    print("MERGE tamamlandı (mevcut satırlar güncellendi, yeni satırlar eklendi).")
else:
    df_core.write.mode("overwrite").saveAsTable("workspace.default.raw_articles")
    print(f"Tablo ilk kez oluşturuldu, {df_core.count()} satır.")

# COMMAND ----------

# --- Tarih/özet temizliği: 01/02/04 ile AYNI iki formatlı coalesce ---
# _core_tarih_normalize zaten arXiv'in ISO formatına eşliyor, ikinci
# try_to_timestamp dalı yakalar - yeni bir format eklemeye gerek yok.

spark.conf.set("spark.sql.legacy.timeParserPolicy", "LEGACY")

from pyspark.sql.functions import regexp_replace, coalesce, col, expr

df_clean = spark.table("workspace.default.raw_articles")

df_clean = df_clean.withColumn(
    "published_ts",
    coalesce(
        expr("try_to_timestamp(published, 'EEE, dd MMM yyyy HH:mm:ss Z')"),
        expr("try_to_timestamp(published, \"yyyy-MM-dd'T'HH:mm:ss'Z'\")"),
    )
)

df_clean = df_clean.withColumn(
    "summary_clean",
    regexp_replace(col("summary"), "<[^>]+>", "")
)

df_clean.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable("workspace.default.raw_articles")

# COMMAND ----------

spark.sql("""
    SELECT source_type, doc_type, COUNT(*) as adet,
           COUNT(full_text) as full_text_dolu
    FROM workspace.default.raw_articles
    WHERE source_type = 'core_api'
    GROUP BY source_type, doc_type
""").show(truncate=False)

spark.sql("""
    SELECT title, summary_clean, extra, published_ts
    FROM workspace.default.raw_articles
    WHERE source_type = 'core_api'
    LIMIT 3
""").show(truncate=80)