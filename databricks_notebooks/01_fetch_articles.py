# Databricks notebook source
# MAGIC %pip install feedparser
# MAGIC ## %pip venv mantığında çalışan bir kod bloğu bu hücreye özel kütüphane kurulur.
# MAGIC

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %pip install google-genai

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

from google import genai

client = genai.Client(api_key="AQ.Ab8RN6KOiuJw2twM0kNUicz7tKZgQhouCzAJHrwTDJWNfawACw")

result = client.models.embed_content(
    model="gemini-embedding-001",
    contents="Bu bir test cümlesidir, embedding üretimi deniyoruz."
)

embedding_vektoru = result.embeddings[0].values
print(f"Vektör boyutu: {len(embedding_vektoru)}")
print(f"İlk 5 değer: {embedding_vektoru[:5]}")

# COMMAND ----------

import feedparser
import yaml
from pyspark.sql.types import StructType, StructField, StringType

with open("/Volumes/workspace/default/config_domain/domains.yml", "r") as f:
    domains_config_yaml = yaml.safe_load(f)

# COMMAND ----------

import requests
from bs4 import BeautifulSoup

def makale_tam_metnini_cek(url, container_class, paragraph_class=None):
    try:
        response = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        soup = BeautifulSoup(response.text, "html.parser")
        container = soup.find("div", class_=container_class)
        if container is None:
            return None
        if paragraph_class:
            paragraflar = container.find_all("p", class_=paragraph_class)
        else:
            paragraflar = container.find_all("p")
        tam_metin = "\n".join(p.get_text(strip=True) for p in paragraflar)
        return tam_metin
    except Exception as e:
        print(f"Hata ({url}): {e}")
        return None

# COMMAND ----------

import json

def fetch_domain_articles(domain_config):
    """
    SADECE type == 'rss_scrape' olan kaynakları işler. arxiv_api gibi başka
    türdeki kaynaklar 02_fetch_arxiv.py gibi AYRI notebook'larda işlenir -
    bu fonksiyon onları atlar (content_container_class gibi RSS'e özel
    alanlar arxiv_api kaynaklarında hiç yok, KeyError'a yol açardı).
    """
    domain_name = domain_config["name"]
    articles = []
    for source in domain_config["sources"]:
        if source.get("type", "rss_scrape") != "rss_scrape":
            continue  # bu source başka bir notebook'un sorumluluğunda

        feed = feedparser.parse(source["url"])
        for entry in feed.entries:
            tam_metin = makale_tam_metnini_cek(
                entry.link,
                source["content_container_class"],
                source.get("paragraph_class")
            )
            articles.append({
                "domain": domain_name,
                "source": source["name"],
                "title": entry.title,
                "link": entry.link,
                "published": entry.get("published", None),
                "summary": entry.get("summary", None),
                "full_text": tam_metin,
                "source_type": source.get("type", "rss_scrape"),
                "doc_type": "news",
                "extra": json.dumps({}),
            })
    return articles

# COMMAND ----------

tum_makaleler = []
for domain in domains_config_yaml["domains"]:
    tum_makaleler.extend(fetch_domain_articles(domain))

print(f"Toplam {len(tum_makaleler)} makale çekildi.")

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

df_articles = spark.createDataFrame(tum_makaleler, schema=schema)

# COMMAND ----------

from pyspark.sql.functions import lit

if spark.catalog.tableExists("workspace.default.raw_articles"):
    mevcut_df = spark.read.table("workspace.default.raw_articles")

    # Yeni veriye eksik kolonları ekle (mevcut tabloda olup yeni veride olmayanlar)
    df_articles_uyumlu = df_articles
    if "published_ts" not in df_articles_uyumlu.columns:
        df_articles_uyumlu = df_articles_uyumlu.withColumn("published_ts", lit(None).cast("timestamp"))
    if "summary_clean" not in df_articles_uyumlu.columns:
        df_articles_uyumlu = df_articles_uyumlu.withColumn("summary_clean", lit(None).cast("string"))

    # Eski veriye eksik kolonları ekle (yeni veride olup mevcut tabloda olmayanlar)
    if "full_text" not in mevcut_df.columns:
        mevcut_df = mevcut_df.withColumn("full_text", lit(None).cast("string"))

    # --- A1: mevcut satırlar için geriye dönük varsayılan değerler ---
    # Bu ALTER benzeri işlem SADECE bir kez, ilk çalıştırmada bir şey yapar;
    # sonraki her çalıştırmada kolonlar zaten var, if bloğu atlanır (idempotent,
    # tıpkı migrasyonlari_calistir()'deki CREATE TABLE IF NOT EXISTS mantığı gibi).
    if "source_type" not in mevcut_df.columns:
        mevcut_df = mevcut_df.withColumn("source_type", lit("rss_scrape"))
    if "doc_type" not in mevcut_df.columns:
        mevcut_df = mevcut_df.withColumn("doc_type", lit("news"))
    if "extra" not in mevcut_df.columns:
        mevcut_df = mevcut_df.withColumn("extra", lit("{}"))

    if "source_type" not in df_articles_uyumlu.columns:
        df_articles_uyumlu = df_articles_uyumlu.withColumn("source_type", lit("rss_scrape"))
    if "doc_type" not in df_articles_uyumlu.columns:
        df_articles_uyumlu = df_articles_uyumlu.withColumn("doc_type", lit("news"))
    if "extra" not in df_articles_uyumlu.columns:
        df_articles_uyumlu = df_articles_uyumlu.withColumn("extra", lit("{}"))

    birlesik_df = mevcut_df.unionByName(df_articles_uyumlu)
else:
    birlesik_df = df_articles

temiz_df = birlesik_df.dropDuplicates(["link"])
temiz_df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable("workspace.default.raw_articles")

print(f"Tabloda toplam {temiz_df.count()} benzersiz makale var.")

# COMMAND ----------

spark.conf.set("spark.sql.legacy.timeParserPolicy", "LEGACY")

# COMMAND ----------

from pyspark.sql.functions import regexp_replace, coalesce, col, expr

df_clean = spark.table("workspace.default.raw_articles")

# İKİ FORMAT DA DENENİYOR (02_fetch_arxiv.py ile AYNI mantık): RSS "EEE, dd MMM
# yyyy HH:mm:ss Z" formatını, arXiv ise ISO 8601 "yyyy-MM-dd'T'HH:mm:ss'Z'"
# kullanıyor. Bu hücre TÜM raw_articles tablosunu işlediği için (WHERE koşulu
# yok) artık her iki source_type'ı da tanımak zorunda. try_to_timestamp,
# to_timestamp'in aksine format uymazsa hata fırlatmak yerine NULL döner.
df_clean = df_clean.withColumn(
    "published_ts",
    coalesce(
        expr("try_to_timestamp(published, 'EEE, dd MMM yyyy HH:mm:ss Z')"),
        expr("try_to_timestamp(published, \"yyyy-MM-dd'T'HH:mm:ss'Z'\")"),
    )
)

df_clean = df_clean.withColumn(
    "summary_clean",
    regexp_replace(df_clean["summary"], "<[^>]+>", "")
)

# COMMAND ----------

df_clean.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable("workspace.default.raw_articles")

spark.sql("SELECT COUNT(*) FROM workspace.default.raw_articles").show()

# COMMAND ----------

spark.sql("SELECT domain, source, COUNT(*) FROM workspace.default.raw_articles GROUP BY domain, source").show()
spark.sql("SELECT COUNT(*) as toplam FROM workspace.default.raw_articles").show()
spark.sql("SELECT title, published_ts, summary_clean FROM workspace.default.raw_articles LIMIT 3").show(truncate=False)

# COMMAND ----------

# MAGIC %sql
# MAGIC SHOW TABLES IN workspace.default;

# COMMAND ----------

spark.sql("""
    SELECT title, LENGTH(full_text) as metin_uzunlugu 
    FROM workspace.default.raw_articles 
    WHERE full_text IS NOT NULL 
    LIMIT 5
""").show(truncate=False)

# COMMAND ----------

spark.sql("""
    SELECT COUNT(*) as toplam,
           COUNT(full_text) as tam_metin_olan
    FROM workspace.default.raw_articles
""").show()

# COMMAND ----------

# MAGIC %sql DESCRIBE TABLE workspace.default.raw_articles

# COMMAND ----------

# MAGIC %sql SELECT source_type, doc_type, extra FROM workspace.default.raw_articles 