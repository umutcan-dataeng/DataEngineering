# Databricks notebook source
# /// script
# [tool.databricks.environment]
# environment_version = "5"
# dependencies = [
#   "feedparser",
#   "requests",
# ]
# ///
# MAGIC %pip install feedparser requests

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

import feedparser
import time
import json
import yaml
import requests
from pyspark.sql.types import StructType, StructField, StringType

with open("/Volumes/workspace/default/config_domain/domains.yml", "r") as f:
    domains_config_yaml = yaml.safe_load(f)

# COMMAND ----------

def arxiv_kategorisinden_cek(arxiv_category: str, max_sonuc: int = 50, max_deneme: int = 5) -> list[dict]:
    """
    arXiv Atom API'den belirtilen kategorideki en yeni makaleleri çeker.

    NEZAKET KURALI: arXiv istekler arası en az 3 saniye bekleme istiyor.
    Buna ek olarak 429 (rate limit) yanıtına karşı üstel geri çekilme (exponential
    backoff) ile retry yapıyoruz - canlıda gözlemlendi: art arda denemeler (özellikle
    Run All sırasında önceki başarısız çalıştırmalardan kalan istekler) 429'a
    sebep oluyor. requests + User-Agent kullanıyoruz (feedparser'ın kendi HTTP
    istemcisi User-Agent göndermiyor, bu bazı API'lerde daha sıkı limitlemeye
    yol açabiliyor).
    """
    url = (
        f"http://export.arxiv.org/api/query?"
        f"search_query=cat:{arxiv_category}"
        f"&sortBy=submittedDate&sortOrder=descending"
        f"&start=0&max_results={max_sonuc}"
    )
    headers = {"User-Agent": "ArticlesPipeline/1.0 (mailto:umutcan.okumus23@gmail.com)"}

    ham_icerik = None
    for deneme in range(1, max_deneme + 1):
        try:
            response = requests.get(url, headers=headers, timeout=45)
        except requests.exceptions.RequestException as e:
            # ReadTimeout, ConnectionError vb. - arXiv sunucusu yavaş/erişilemez
            bekleme = 10 * deneme
            print(f"  [arXiv] Bağlantı hatası (deneme {deneme}/{max_deneme}): {e}")
            print(f"  [arXiv] {bekleme}sn bekleniyor...")
            time.sleep(bekleme)
            continue

        if response.status_code == 200:
            ham_icerik = response.text
            break
        if response.status_code == 429:
            bekleme = 10 * deneme
            print(f"  [arXiv] 429 rate limit (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
            time.sleep(bekleme)
        else:
            print(f"  [arXiv] Beklenmeyen HTTP {response.status_code}, atlanıyor.")
            return []

    if ham_icerik is None:
        print(f"  [arXiv] {max_deneme} denemeden sonra vazgeçildi: {arxiv_category}")
        return []

    feed = feedparser.parse(ham_icerik)

    makaleler = []
    for entry in feed.entries:
        pdf_url = None
        for link in entry.get("links", []):
            if link.get("type") == "application/pdf":
                pdf_url = link.get("href")
                break

        yazarlar = [a.get("name") for a in entry.get("authors", []) if a.get("name")]

        makaleler.append({
            "arxiv_id": entry.id,  # örn. http://arxiv.org/abs/2401.12345v1
            "title": entry.title.replace("\n", " ").strip(),
            "summary": entry.summary.replace("\n", " ").strip(),
            "published": entry.get("published"),
            "authors": yazarlar,
            "pdf_url": pdf_url,
            "primary_category": entry.get("arxiv_primary_category", {}).get("term", arxiv_category),
        })

    return makaleler

# COMMAND ----------

import feedparser
import requests

# 1. Ham HTTP isteğini test et
test_url = "http://export.arxiv.org/api/query?search_query=cat:cs.SE&start=0&max_results=5"
try:
    response = requests.get(test_url, timeout=15)
    print("HTTP status:", response.status_code)
    print("İlk 500 karakter:", response.text[:500])
except Exception as e:
    print("HATA:", e)

# COMMAND ----------

def openalex_ile_zenginlestir(arxiv_id: str) -> dict:
    """
    OpenAlex'te bu arXiv makalesinin yayın durumunu arar.
    ÜÇÜNCÜ YOL (kullanıcıyla kararlaştırıldı): makaleyi FİLTRELEMEK için değil,
    ETİKETLEMEK için kullanılıyor. is_published=False olan makaleler de
    korpusa girer - sadece "bu bir preprint" bilgisi extra'da taşınır.

    OpenAlex, arXiv ID'lerini kendi ID sisteminde 'https://openalex.org/W...'
    şeklinde tutar ama arXiv ID ile de aranabilir (filter=ids.openalex ya da
    doğrudan arXiv URL'iyle arama). Kimlik doğrulama gerekmez, nazik kullanım
    için User-Agent'ta iletişim bilgisi eklemek OpenAlex'in kendi önerisidir.
    """
    try:
        temiz_id = arxiv_id.split("/abs/")[-1].split("v")[0]  # örn. 2401.12345
        url = f"https://api.openalex.org/works/https://arxiv.org/abs/{temiz_id}"
        headers = {"User-Agent": "ArticlesPipeline/1.0 (mailto:umutcan.okumus23@gmail.com)"}
        response = requests.get(url, headers=headers, timeout=10)

        if response.status_code != 200:
            return {"is_published": False, "venue": None, "citation_count": None}

        veri = response.json()
        return {
            "is_published": veri.get("primary_location", {}).get("source") is not None,
            "venue": (veri.get("primary_location", {}) or {}).get("source", {}).get("display_name")
                     if veri.get("primary_location") else None,
            "citation_count": veri.get("cited_by_count"),
        }
    except Exception as e:
        print(f"  OpenAlex zenginleştirme hatası ({arxiv_id}): {e}")
        return {"is_published": False, "venue": None, "citation_count": None}

# COMMAND ----------

def fetch_arxiv_domain_articles(domain_config: dict) -> list[dict]:
    """
    01_fetch_articles.py'deki fetch_domain_articles ile AYNI çıktı sözleşmesine
    uyar (domain, source, title, link, published, summary, full_text,
    source_type, doc_type, extra) - staging katmanı (stg_articles.sql) hangi
    source_type geldiğini bilmeden aynı şekilde işleyebilsin diye.
    """
    domain_name = domain_config["name"]
    makaleler = []

    for source in domain_config["sources"]:
        if source.get("type") != "arxiv_api":
            continue  # bu fonksiyon sadece arxiv_api kaynaklarını işler

        kategori = source["arxiv_category"]
        max_sonuc = source.get("max_sonuc", 50)

        print(f"[arXiv] {kategori} kategorisinden çekiliyor (max {max_sonuc})...")
        arxiv_makaleleri = arxiv_kategorisinden_cek(kategori, max_sonuc)
        print(f"[arXiv] {len(arxiv_makaleleri)} makale bulundu.")

        for i, makale in enumerate(arxiv_makaleleri):
            zenginlestirme = openalex_ile_zenginlestir(makale["arxiv_id"])
            time.sleep(1)  # OpenAlex nazik kullanım (arXiv'in 3sn'sinden ayrı, kendi limiti)

            makaleler.append({
                "domain": domain_name,
                "source": source["name"],
                "title": makale["title"],
                "link": makale["arxiv_id"],
                "published": makale["published"],
                "summary": makale["summary"],
                "full_text": None,  # B2'de Docling ile PDF'ten doldurulacak
                "source_type": "arxiv_api",
                "doc_type": "abstract_only",  # B2'ye kadar sadece abstract var
                "extra": json.dumps({
                    "authors": makale["authors"],
                    "pdf_url": makale["pdf_url"],
                    "arxiv_category": makale["primary_category"],
                    "is_published": zenginlestirme["is_published"],
                    "venue": zenginlestirme["venue"],
                    "citation_count": zenginlestirme["citation_count"],
                    "dal": source.get("dal"),  # domains.yml'deki alt-dal etiketi (örn. 'yazilim')
                }),
            })

            if (i + 1) % 10 == 0:
                print(f"  [{i+1}/{len(arxiv_makaleleri)}] zenginleştirildi")

        time.sleep(3)  # arXiv nezaket kuralı - bir sonraki kategori/kaynak öncesi

    return makaleler

# COMMAND ----------

tum_arxiv_makaleleri = []
for domain in domains_config_yaml["domains"]:
    tum_arxiv_makaleleri.extend(fetch_arxiv_domain_articles(domain))

print(f"\nToplam {len(tum_arxiv_makaleleri)} arXiv makalesi çekildi.")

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

if tum_arxiv_makaleleri:
    df_arxiv = spark.createDataFrame(tum_arxiv_makaleleri, schema=schema)
else:
    df_arxiv = spark.createDataFrame([], schema=schema)
    print("UYARI: Hiç arXiv makalesi çekilmedi.")

# COMMAND ----------

from pyspark.sql.functions import lit

if spark.catalog.tableExists("workspace.default.raw_articles"):
    mevcut_df = spark.read.table("workspace.default.raw_articles")

    if "published_ts" not in df_arxiv.columns:
        df_arxiv = df_arxiv.withColumn("published_ts", lit(None).cast("timestamp"))
    if "summary_clean" not in df_arxiv.columns:
        df_arxiv = df_arxiv.withColumn("summary_clean", lit(None).cast("string"))

    birlesik_df = mevcut_df.unionByName(df_arxiv)
else:
    birlesik_df = df_arxiv

temiz_df = birlesik_df.dropDuplicates(["link"])
temiz_df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable("workspace.default.raw_articles")

print(f"Tabloda toplam {temiz_df.count()} benzersiz makale var.")

# COMMAND ----------

spark.sql("""
    SELECT domain, source, source_type, doc_type, COUNT(*) as adet
    FROM workspace.default.raw_articles
    GROUP BY domain, source, source_type, doc_type
""").show(truncate=False)

# COMMAND ----------

spark.sql("""
    SELECT domain, source, source_type, doc_type, COUNT(*) as adet
    FROM workspace.default.raw_articles
    GROUP BY domain, source, source_type, doc_type
    ORDER BY adet DESC
""").show(truncate=False)

# COMMAND ----------

spark.sql("""
    SELECT title, summary, extra, published, published_ts, summary_clean
    FROM workspace.default.raw_articles
    WHERE source_type = 'arxiv_api'
    LIMIT 3
""").show(truncate=80)

# COMMAND ----------

# COMMAND ----------

# Tüm tabloyu (kaynak fark etmeksizin) tarih/özet temizliğinden geçir.
# 01_fetch_articles.py'deki mantıkla AYNI - RSS makaleleri "EEE, dd MMM..."
# formatında tarih taşıyor, arXiv ise ISO 8601 ("2026-08-11T16:00:55Z").
# to_timestamp'e İKİ formatı da deneyen bir coalesce ile besliyoruz ki
# tek hücre her iki source_type'ı da doğru parse etsin.

spark.conf.set("spark.sql.legacy.timeParserPolicy", "LEGACY")

# COMMAND ----------

from pyspark.sql.functions import to_timestamp, regexp_replace, coalesce, col

df_clean = spark.table("workspace.default.raw_articles")

from pyspark.sql.functions import expr

df_clean = df_clean.withColumn(
    "published_ts",
    coalesce(
        expr("try_to_timestamp(published, 'EEE, dd MMM yyyy HH:mm:ss Z')"),   # RSS formatı
        expr("try_to_timestamp(published, \"yyyy-MM-dd'T'HH:mm:ss'Z'\")"),    # arXiv ISO 8601 formatı
    )
)

df_clean = df_clean.withColumn(
    "summary_clean",
    regexp_replace(col("summary"), "<[^>]+>", "")  # arXiv'de HTML tag'i yok ama zararsız, RSS için gerekli
)

df_clean.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable("workspace.default.raw_articles")

spark.sql("""
    SELECT source_type, COUNT(*) as toplam,
           COUNT(published_ts) as published_ts_dolu,
           COUNT(summary_clean) as summary_clean_dolu
    FROM workspace.default.raw_articles
    GROUP BY source_type
""").show(truncate=False)

# COMMAND ----------

spark.sql("""
    SELECT source_type, doc_type, COUNT(*) as adet
    FROM workspace.default.stg_articles
    GROUP BY source_type, doc_type
""").show(truncate=False)