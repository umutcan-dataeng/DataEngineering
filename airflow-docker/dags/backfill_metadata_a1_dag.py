"""
Faz A1 — TEK SEFERLİK geriye dönük dolgu scripti. DAG DEĞİL, otomatik çalışmaz.

Bugüne kadar embed edilmiş satırlar (baseline: 236 satır) source_type/doc_type/
extra/content_hash/embed_model_version alanlarını taşımıyor - bu alanlar
embed_ve_kaydet() güncellemesinden SONRA embed edilen makalelerde var.

Bu script, raw_articles'daki (artık dolu) bu alanları link üzerinden pgvector'daki
mevcut satırlara eşleyip UPDATE eder. chunk_index'te NULL bırakıp fallback
sıralamaya güvendiğimiz yöntemden FARKLI: o bilginin kaynağı kayıptı, bu bilginin
kaynağı (raw_articles) hâlâ elimizde - o yüzden NULL bırakmak yerine dolduruyoruz.

ÇALIŞTIRMA (bir kez):
    docker compose exec airflow-worker python /opt/airflow/dags/backfill_metadata_a1.py
"""
from airflow.sdk import Variable
from databricks import sql
import psycopg2
import json
import hashlib


def icerik_hash_hesapla(full_text: str) -> str:
    """embed_ve_kaydet() ile AYNI fonksiyon - iki dosyada da tutarlı hash için."""
    return hashlib.sha256((full_text or "").encode("utf-8")).hexdigest()

import os
DATABRICKS_TOKEN = os.environ["DATABRICKS_TOKEN_BACKFILL"]
EMBED_MODEL_VERSION = "gemini-embedding-001"  # embed_ve_kaydet() ile AYNI değer olmalı

connection = sql.connect(
    server_hostname="dbc-d003f1d7-ca08.cloud.databricks.com",
    http_path="/sql/1.0/warehouses/e0cdc8d66e7fab12",
    access_token=DATABRICKS_TOKEN,
)
cursor = connection.cursor()
cursor.execute("""
    SELECT link, source_type, doc_type, extra, full_text
    FROM workspace.default.raw_articles
""")
kaynak_veri = cursor.fetchall()
cursor.close()
connection.close()

print(f"{len(kaynak_veri)} makale raw_articles'dan okundu.")

pg_conn = psycopg2.connect(
    host="pgvector", port=5432, dbname="articles_vectordb",
    user="rag_user", password="rag_password",
)
pg_cursor = pg_conn.cursor()

toplam_guncellenen_satir = 0
eslesen_link_sayisi = 0

for link, source_type, doc_type, extra, full_text in kaynak_veri:
    ek_alanlar = json.dumps({
        "source_type": source_type,
        "doc_type": doc_type,
        "extra": extra,
        "content_hash": icerik_hash_hesapla(full_text),
        "embed_model_version": EMBED_MODEL_VERSION,
    })
    # metadata_ || %s::jsonb -> JSONB birleştirme operatörü. Var olan alanları
    # (link, title, domain, ...) korur, sadece yeni anahtarları ekler/üzerine yazar.
    pg_cursor.execute(
        """
        UPDATE data_article_embeddings
        SET metadata_ = (metadata_::jsonb || %s::jsonb)::json
        WHERE metadata_->>'link' = %s
        """,
        (ek_alanlar, link),
    )
    if pg_cursor.rowcount > 0:
        eslesen_link_sayisi += 1
        toplam_guncellenen_satir += pg_cursor.rowcount

pg_conn.commit()
pg_cursor.close()
pg_conn.close()

print(f"{eslesen_link_sayisi} link eşleşti, toplam {toplam_guncellenen_satir} chunk satırı güncellendi.")