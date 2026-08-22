# Databricks notebook source
# MAGIC %md
# MAGIC ### 04_fetch_pubmed.py
# MAGIC PubMed E-utilities (esearch + efetch) ile domains.yml'deki pubmed_api
# MAGIC kaynaklarından metadata + abstract + MeSH terimlerini çeker. Full text
# MAGIC BURADA YOK (05_europepmc_fulltext.py'nin işi, henüz yazılmadı) -
# MAGIC arXiv'deki 02/03 ayrımının aynısı: bu notebook 02_fetch_arxiv.py'nin
# MAGIC PubMed karşılığı.

# COMMAND ----------

dbutils.widgets.text("pubmed_api_key", "")
PUBMED_API_KEY = dbutils.widgets.get("pubmed_api_key")

# COMMAND ----------

import requests
import time
import json
import yaml
import xml.etree.ElementTree as ET
from pyspark.sql.types import StructType, StructField, StringType

with open("/Volumes/workspace/default/config_domain/domains.yml", "r") as f:
    domains_config_yaml = yaml.safe_load(f)

# COMMAND ----------

EUTILS_BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
HEADERS = {"User-Agent": "ArticlesPipeline/1.0 (mailto:umutcan.okumus23@gmail.com)"}

# Key varsa 10 istek/sn, yoksa 3 istek/sn (NCBI resmi limiti). Aradaki
# bekleme süresini buna göre ayarlıyoruz - arXiv'deki sabit 3sn nezaket
# kuralının PubMed karşılığı.
BEKLEME_SANIYE = 0.11 if PUBMED_API_KEY else 0.35

def _eutils_istek(endpoint: str, params: dict, max_deneme: int = 5) -> str | None:
    """
    esearch/efetch için ORTAK retry+backoff sarmalayıcı. arXiv'deki
    arxiv_kategorisinden_cek()'in 429 mantığıyla aynı - kod tekrarını
    önlemek için burada tek fonksiyonda topladık (PubMed'de iki ayrı
    endpoint var, arXiv'de tekti).
    """
    if PUBMED_API_KEY:
        params = {**params, "api_key": PUBMED_API_KEY}

    for deneme in range(1, max_deneme + 1):
        try:
            response = requests.get(
                f"{EUTILS_BASE}/{endpoint}", params=params,
                headers=HEADERS, timeout=30,
            )
        except requests.exceptions.RequestException as e:
            bekleme = 10 * deneme
            print(f"  [PubMed/{endpoint}] Bağlantı hatası (deneme {deneme}/{max_deneme}): {e}")
            time.sleep(bekleme)
            continue

        if response.status_code == 200:
            return response.text
        if response.status_code == 429:
            bekleme = 10 * deneme
            print(f"  [PubMed/{endpoint}] 429 rate limit (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
            time.sleep(bekleme)
        else:
            print(f"  [PubMed/{endpoint}] Beklenmeyen HTTP {response.status_code}, atlanıyor.")
            return None

    print(f"  [PubMed/{endpoint}] {max_deneme} denemeden sonra vazgeçildi.")
    return None

# COMMAND ----------

EUROPEPMC_SEARCH_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

def europepmc_acik_erisim_pmidleri_bul(sorgu: str, max_sonuc: int) -> list[dict]:
    """
    Keşif artık Europe PMC üzerinden. SRC:MED = sadece MEDLINE/PubMed kaydı
    (hakem denetimi garantisi), OPEN_ACCESS:Y = full-text'in Europe PMC'de
    GERÇEKTEN bulunacağı garantisi (05'teki "bulundu ama boştu" riski biter).
    Dönüş: [{pmid, pmcid}, ...] - pmcid burada zaten elimizde.
    """
    try:
        response = requests.get(EUROPEPMC_SEARCH_URL, params={
            "query": f"SRC:MED AND OPEN_ACCESS:Y AND ({sorgu})",
            "format": "json", "resultType": "core",
            "pageSize": max_sonuc, "sort": "P_PDATE_D desc",
        }, headers=HEADERS, timeout=30)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        print(f"  [EuropePMC] Keşif hatası: {e}")
        return []

    sonuclar = response.json().get("resultList", {}).get("result", [])
    return [{"pmid": s.get("pmid"), "pmcid": s.get("pmcid")}
            for s in sonuclar if s.get("pmid") and s.get("pmcid")]

# COMMAND ----------

def _pubdate_parse(pubdate_el) -> str | None:
    """
    PubDate düzensiz: <Year>/<Month>/<Day> ayrı ayrı olabilir, Month bazen
    isim ("Jan") bazen sayı, Day çoğunlukla hiç yok. Eksikleri 01 ile
    dolduruyoruz - arXiv'in ISO formatıyla (yyyy-MM-dd'T'HH:mm:ss'Z')
    BİREBİR aynı çıktı üretmek için (01/02'deki try_to_timestamp coalesce'i
    yeni bir dal EKLEMEDEN bunu da yakalasın diye).
    """
    if pubdate_el is None:
        return None
    yil_el = pubdate_el.find("Year")
    if yil_el is None or not yil_el.text:
        return None  # MedlineDate gibi serbest metin formatları için pes ediyoruz

    ay_haritasi = {"Jan":"01","Feb":"02","Mar":"03","Apr":"04","May":"05","Jun":"06",
                   "Jul":"07","Aug":"08","Sep":"09","Oct":"10","Nov":"11","Dec":"12"}
    ay_el = pubdate_el.find("Month")
    ay = ay_haritasi.get(ay_el.text, ay_el.text) if ay_el is not None and ay_el.text else "01"
    if not ay.isdigit():
        ay = "01"
    gun_el = pubdate_el.find("Day")
    gun = gun_el.text if gun_el is not None and gun_el.text else "01"

    return f"{yil_el.text}-{ay.zfill(2)}-{gun.zfill(2)}T00:00:00Z"

def _abstract_parse(makale_el) -> str:
    """AbstractText birden fazla parça olabilir (Background/Methods/Results/
    Conclusion gibi Label'lı bölümler) - hepsini birleştiriyoruz."""
    parcalar = makale_el.findall(".//Abstract/AbstractText")
    if not parcalar:
        return ""
    metinler = []
    for p in parcalar:
        etiket = p.get("Label")
        metin = "".join(p.itertext()).strip()
        metinler.append(f"{etiket}: {metin}" if etiket else metin)
    return "\n".join(metinler)

def _mesh_terimleri_parse(makale_el) -> list[str]:
    return [d.text for d in makale_el.findall(".//MeshHeading/DescriptorName") if d.text]

def _yazarlari_parse(makale_el) -> list[str]:
    yazarlar = []
    for a in makale_el.findall(".//AuthorList/Author"):
        soyad = a.findtext("LastName")
        ad = a.findtext("ForeName")
        if soyad:
            yazarlar.append(f"{ad} {soyad}".strip() if ad else soyad)
    return yazarlar

def _doi_parse(makale_el) -> str | None:
    for eloc in makale_el.findall(".//ELocationID"):
        if eloc.get("EIdType") == "doi":
            return eloc.text
    return None

# COMMAND ----------

def _publication_type_parse(makale_el) -> list[str]:
    """PubMed'in kendi MeSH PublicationType etiketleri - kanıt hiyerarşisinin ana kaynağı."""
    return [pt.text for pt in makale_el.findall(".//PublicationTypeList/PublicationType") if pt.text]

def _retraction_kontrolu(makale_el) -> dict:
    """
    PubMed'in kendi efetch XML'i, bir makale geri çekildiğinde orijinal kayda
    otomatik olarak CommentsCorrections[RefType=RetractionIn] ekler - ekstra
    bir API çağrısı (Retraction Watch/Crossref) GEREKMİYOR, zaten elimizdeki
    veride. RetractionIn = "bu makale geri çekildi", retraction notice'ın
    PMID'si RefSource/PMID alanında taşınır.
    """
    for cc in makale_el.findall(".//CommentsCorrectionsList/CommentsCorrections"):
        if cc.get("RefType") == "RetractionIn":
            notice_pmid = cc.findtext("PMID")
            return {"geri_cekildi_mi": True, "retraction_notice_pmid": notice_pmid}
    return {"geri_cekildi_mi": False, "retraction_notice_pmid": None}

def _study_type_belirle(publication_types: list[str], title: str, abstract: str) -> str:
    """
    MeSH PublicationType'tan kanıt hiyerarşisi seviyesi çıkarır (meta-analiz en üstte,
    vaka raporu en altta). PublicationType alanı BİLİNEN BİR SORUNLA gelir: araştırmalar
    (MS2 - arXiv 2104.06486) bu alanın sistematik olarak eksik etiketlendiğini gösteriyor -
    gerçek bir RCT, MeSH'te "Randomized Controlled Trial" etiketini taşımayabiliyor.
    Bu yüzden etiket boşsa/eşleşmiyorsa başlık+abstract'ta "randomized"/"randomised"
    geçip geçmediğine bakan bir yedek kontrol var - MeSH'in kaçırdığı RCT'leri
    "şüpheli" olarak işaretler, sessizce "bilinmiyor"a düşürmez.
    """
    pt_lower = {p.lower() for p in publication_types}
    if "meta-analysis" in pt_lower or "systematic review" in pt_lower:
        return "meta_analiz"
    if "randomized controlled trial" in pt_lower:
        return "rct"
    if "clinical trial" in pt_lower or "controlled clinical trial" in pt_lower:
        return "klinik_calisma"
    if "cohort studies" in pt_lower or "observational study" in pt_lower or "multicenter study" in pt_lower:
        return "kohort"
    if "case reports" in pt_lower:
        return "vaka_raporu"
    if "review" in pt_lower:
        return "derleme"

    metin = f"{title} {abstract}".lower()
    if "randomized" in metin or "randomised" in metin:
        return "rct_supheli"  # MeSH etiketi yok ama metinde geçiyor - elle doğrulama önerilir

    # DÜZELTME: PublicationType sözlüğü esas olarak KLİNİK/insan çalışmaları
    # için tasarlanmış - hücre/hayvan deneyleri (in vitro/in vivo) doğal olarak
    # sadece "Journal Article" taşır, bu "etiketleme eksikliği" değil, kanıt
    # hiyerarşisinin bu makalelere hiç uygulanamayacağı anlamına gelir.
    # Abstract'ta yaygın preklinik sinyalleri arayarak bunları ayrı bir
    # kovaya (klinik olmayan) ayırıyoruz - "bilinmiyor" sadece gerçekten
    # belirsiz kalanlar için kalsın.
    preklinik_isaretleri = ("in vitro", "in vivo", "mice", "mouse", "murine",
                             "rat model", "cell line", "cell viability", "rats")
    if any(isaret in metin for isaret in preklinik_isaretleri):
        return "preklinik"

    return "bilinmiyor"

# COMMAND ----------

def pubmed_detaylarini_cek(pmid_listesi: list[str]) -> list[dict]:
    """
    efetch: PMID listesini XML detaya çevirir. NCBI TEK istekte yüzlerce ID
    kabul ediyor ama nezaket için 100'lük gruplara bölüyoruz (arXiv'in
    max_sonuc sınırlamasıyla aynı temkinli yaklaşım).
    """
    tum_makaleler = []
    for i in range(0, len(pmid_listesi), 100):
        grup = pmid_listesi[i:i+100]
        ham = _eutils_istek("efetch.fcgi", {
            "db": "pubmed", "id": ",".join(grup), "retmode": "xml",
        })
        time.sleep(BEKLEME_SANIYE)
        if not ham:
            continue

        kok = ET.fromstring(ham)
        for makale_el in kok.findall(".//PubmedArticle"):
            pmid = makale_el.findtext(".//PMID")
            baslik = makale_el.findtext(".//ArticleTitle") or ""
            dergi = makale_el.findtext(".//Journal/Title") or ""
            pubdate_el = makale_el.find(".//Journal/JournalIssue/PubDate")

            abstract = _abstract_parse(makale_el)
            baslik_temiz = baslik.strip()
            publication_types = _publication_type_parse(makale_el)
            retraction = _retraction_kontrolu(makale_el)

            tum_makaleler.append({
                "pmid": pmid,
                "title": baslik_temiz,
                "journal": dergi,
                "published": _pubdate_parse(pubdate_el),
                "abstract": abstract,
                "mesh_terms": _mesh_terimleri_parse(makale_el),
                "authors": _yazarlari_parse(makale_el),
                "doi": _doi_parse(makale_el),
                "publication_types": publication_types,
                "study_type": _study_type_belirle(publication_types, baslik_temiz, abstract),
                "geri_cekildi_mi": retraction["geri_cekildi_mi"],
                "retraction_notice_pmid": retraction["retraction_notice_pmid"],
            })
    return tum_makaleler

# COMMAND ----------

def fetch_pubmed_domain_articles(domain_config: dict) -> list[dict]:
    """
    01_fetch_articles.py / 02_fetch_arxiv.py ile AYNI çıktı sözleşmesi
    (domain, source, title, link, published, summary, full_text,
    source_type, doc_type, extra) - stg_articles hangi source_type
    geldiğini bilmeden aynı şekilde işleyebilsin diye.
    """
    domain_name = domain_config["name"]
    makaleler = []

    for source in domain_config["sources"]:
        if source.get("type") != "pubmed_api":
            continue  # bu fonksiyon sadece pubmed_api kaynaklarını işler

        sorgu = source["pubmed_sorgu"]
        max_sonuc = source.get("max_sonuc", 50)

        print(f"[EuropePMC] '{sorgu}' için açık erişimli hakemli makaleler aranıyor (max {max_sonuc})...")
        eslesmeler = europepmc_acik_erisim_pmidleri_bul(sorgu, max_sonuc)
        pmid_listesi = [e["pmid"] for e in eslesmeler]
        pmcid_haritasi = {e["pmid"]: e["pmcid"] for e in eslesmeler}
        print(f"[EuropePMC] {len(pmid_listesi)} açık erişimli PMID bulundu.")
        time.sleep(0.5)

        detaylar = pubmed_detaylarini_cek(pmid_listesi)  # MeSH/yazar/dergi zenginleştirmesi - DEĞİŞMEDİ
        print(f"[PubMed] {len(detaylar)} makale detayı zenginleştirildi.")

        for d in detaylar:
            if not d["pmid"]:
                continue
            makaleler.append({
                "domain": domain_name,
                "source": source["name"],
                "title": d["title"],
                "link": f"https://pubmed.ncbi.nlm.nih.gov/{d['pmid']}/",
                "published": d["published"],
                "summary": d["abstract"],
                "full_text": None,  # 05_europepmc_fulltext.py'de doldurulacak
                "source_type": "pubmed_api",
                "doc_type": "abstract_only",
                "extra": json.dumps({
                    "pmid": d["pmid"],
                    "pmcid": pmcid_haritasi.get(d["pmid"]),
                    "doi": d["doi"],
                    "journal": d["journal"],
                    "authors": d["authors"],
                    "mesh_terms": d["mesh_terms"],
                    "publication_types": d["publication_types"],
                    "study_type": d["study_type"],
                    "geri_cekildi_mi": d["geri_cekildi_mi"],
                    "retraction_notice_pmid": d["retraction_notice_pmid"],
                }),
            })

    return makaleler

# COMMAND ----------

tum_pubmed_makaleleri = []
for domain in domains_config_yaml["domains"]:
    tum_pubmed_makaleleri.extend(fetch_pubmed_domain_articles(domain))

print(f"\nToplam {len(tum_pubmed_makaleleri)} PubMed makalesi çekildi.")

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

if tum_pubmed_makaleleri:
    df_pubmed = spark.createDataFrame(tum_pubmed_makaleleri, schema=schema)
else:
    df_pubmed = spark.createDataFrame([], schema=schema)
    print("UYARI: Hiç PubMed makalesi çekilmedi.")

# COMMAND ----------

from pyspark.sql.functions import lit

if "published_ts" not in df_pubmed.columns:
    df_pubmed = df_pubmed.withColumn("published_ts", lit(None).cast("timestamp"))
if "summary_clean" not in df_pubmed.columns:
    df_pubmed = df_pubmed.withColumn("summary_clean", lit(None).cast("string"))

if spark.catalog.tableExists("workspace.default.raw_articles"):
    # DÜZELTME: df_pubmed'in KENDİ İÇİNDE aynı link'ten birden fazla satır
    # olabilir (pubmed_goz ve pubmed_beyin_cerrahi sorguları aynı PMID'i
    # bulmuş olabilir - bir makale hem göz hem nöroşirürji MeSH'i taşıyabilir).
    # MERGE, kaynak tarafta tekillik zorunlu tutuyor (DELTA_MULTIPLE_SOURCE_ROW
    # hatası) - hedefte değil. dropDuplicates burada güvenli: iki kopya da
    # aynı efetch sonucundan geldiği için içerik özdeş, hangisi kalırsa kalsın.
    df_pubmed = df_pubmed.dropDuplicates(["link"])
    df_pubmed.createOrReplaceTempView("pubmed_yeni_veri")

    # full_text VE doc_type KASITLI olarak güncellenmiyor: 05_europepmc_fulltext.py
    # bu satırı zaten full_paper'a yükseltmiş olabilir. 04'ün ürettiği her satır
    # full_text=None/doc_type='abstract_only' taşıdığı için, bunları da MERGE
    # edersek 05'in kazandırdığı tam metni SESSİZCE SİLERİZ - bu satır tam
    # olarak o regresyonu önlüyor. Tazelenmesi güvenli olan alanlar (başlık,
    # özet, MeSH/study_type/publication_types) güncelleniyor.
    spark.sql("""
        MERGE INTO workspace.default.raw_articles AS hedef
        USING pubmed_yeni_veri AS kaynak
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
    df_pubmed.write.mode("overwrite").saveAsTable("workspace.default.raw_articles")
    print(f"Tablo ilk kez oluşturuldu, {df_pubmed.count()} satır.")

# COMMAND ----------

# --- Tarih/özet temizliği: 01/02'deki AYNI iki formatlı coalesce ---
# PubMed'in published'ı zaten arXiv'in ISO formatına eşlendiği için
# (_pubdate_parse) YENİ bir format dalı eklemeye gerek yok - ikinci
# try_to_timestamp zaten yakalıyor.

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
           COUNT(published_ts) as published_ts_dolu
    FROM workspace.default.raw_articles
    WHERE source_type = 'pubmed_api'
    GROUP BY source_type, doc_type
""").show(truncate=False)

spark.sql("""
    SELECT title, summary_clean, extra, published_ts
    FROM workspace.default.raw_articles
    WHERE source_type = 'pubmed_api'
    LIMIT 3
""").show(truncate=80)