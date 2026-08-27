# Databricks notebook source
# MAGIC %md
# MAGIC ### 07_core_fulltext_fallback.py
# MAGIC core_api kaynaklı, 06_fetch_core.py'de fullText BULUNAMAYAN (doc_type=
# MAGIC 'abstract_only') makaleler için downloadUrl/sourceFulltextUrls üzerinden
# MAGIC PDF indirip pdfplumber ile metne çevirir. 05_europepmc_fulltext.py'nin
# MAGIC idempotency/MERGE desenini izler - fark: JATS XML değil, arXiv'deki gibi
# MAGIC ham PDF parse (03_arxiv_pdf_parse.py'nin core_fulltext_kontrol_edildi
# MAGIC bayraklı hâli, 05'in "kalıcı başarısızlık" mantığıyla).

# COMMAND ----------

# MAGIC %pip install pdfplumber requests

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

import json
import time
import re
import io
import requests
import pdfplumber

HEADERS = {"User-Agent": "ArticlesPipeline/1.0 (mailto:umutcan.okumus23@gmail.com)"}

_REFERANS_DESENI = re.compile(r'\n\s*(references|bibliography)\s*\n', re.IGNORECASE)


def _referanslari_kes(tam_metin: str) -> str:
    """03_arxiv_pdf_parse.py'deki referanslari_kes ile AYNI."""
    eslesme = _REFERANS_DESENI.search(tam_metin)
    if eslesme:
        return tam_metin[:eslesme.start()].strip()
    return tam_metin

# COMMAND ----------

MIN_FULLTEXT_UZUNLUK = 500


def _pdf_url_den_metin_cek(pdf_url: str, timeout: int = 30) -> str | None:
    """
    03_arxiv_pdf_parse.py'deki arxiv_pdf_metnini_cek ile AYNI (x_tolerance=1,
    LaTeX/PDF üretimi metinlerde kelime yapışmasını önler). CORE'daki PDF'ler
    arXiv kadar homojen bir üretim zincirinden gelmiyor (binlerce farklı
    repository) - bu yüzden Content-Type kontrolü eklendi, bazı downloadUrl'ler
    HTML "erişim reddedildi" sayfası döndürebiliyor, pdfplumber bunu sessizce
    boş/çöp metin olarak parse etmek yerine burada elenir.
    """
    try:
        response = requests.get(pdf_url, headers=HEADERS, timeout=timeout)
        response.raise_for_status()

        content_type = response.headers.get("Content-Type", "")
        if "pdf" not in content_type.lower() and not pdf_url.lower().endswith(".pdf"):
            return None

        with pdfplumber.open(io.BytesIO(response.content)) as pdf:
            sayfalar = [sayfa.extract_text(x_tolerance=1) or "" for sayfa in pdf.pages]
        tam_metin = "\n".join(sayfalar).strip()
        tam_metin = tam_metin.replace("\x00", "")
        tam_metin = _referanslari_kes(tam_metin)

        return tam_metin if len(tam_metin) >= MIN_FULLTEXT_UZUNLUK else None
    except Exception as e:
        print(f"    PDF çekme hatası ({pdf_url}): {e}")
        return None


def _core_tam_metni_dene(extra: dict) -> str | None:
    """
    Önce downloadUrl (CORE'un kendi barındırdığı PDF, daha güvenilir),
    bulunamazsa sourceFulltextUrls listesindeki adayları SIRAYLA dener
    (ilk başarılı olanda durur - hepsini denemek gereksiz yük).
    """
    aday_url_ler = []
    if extra.get("download_url"):
        aday_url_ler.append(extra["download_url"])
    aday_url_ler.extend(extra.get("source_fulltext_urls") or [])

    for url in aday_url_ler:
        metin = _pdf_url_den_metin_cek(url)
        if metin:
            return metin
        time.sleep(1)
    return None

# COMMAND ----------

# --- Tekil doğrulama testi (isteğe bağlı, ana akışı etkilemez) ---

satirlar_test = spark.sql("""
    SELECT title, extra
    FROM workspace.default.raw_articles
    WHERE source_type = 'core_api' AND doc_type = 'abstract_only'
    LIMIT 1
""").collect()

if satirlar_test:
    satir = satirlar_test[0]
    extra_test = json.loads(satir["extra"])
    print("Test edilecek makale:", satir["title"])
    test_metin = _core_tam_metni_dene(extra_test)
    if test_metin:
        print(f"Toplam karakter: {len(test_metin)}")
        print("--- İlk 1500 karakter ---")
        print(test_metin[:1500])
    else:
        print("Metin çıkarılamadı (indirilebilir bir PDF adayı bulunamadı).")
else:
    print("Test edilecek abstract_only CORE makalesi yok.")

# COMMAND ----------

# --- Tüm core_api makalelerini işle ---
# IDEMPOTENCY: 05_europepmc_fulltext.py ile AYNI mantık - doc_type=
# 'abstract_only' AND core_fulltext_kontrol_edildi bayrağı henüz True değil.
# "Başarısız" burada da KALICI bir son durum olabilir (repository PDF'i hiç
# yayınlamamış olabilir) - bu yüzden kontrol edilip bulunamayanlar da
# işaretlenir, her DAG çalışmasında tekrar denenmez.

core_satirlari = spark.sql("""
    SELECT link, extra
    FROM workspace.default.raw_articles
    WHERE source_type = 'core_api'
      AND doc_type = 'abstract_only'
      AND (extra NOT LIKE '%"core_fulltext_kontrol_edildi": true%' OR extra IS NULL)
""").collect()

print(f"{len(core_satirlari)} makale (fallback adayı) tam metne çevrilecek.")

guncellemeler, basarisiz = [], []

for i, satir in enumerate(core_satirlari, start=1):
    extra = json.loads(satir["extra"])

    metin = _core_tam_metni_dene(extra)

    yeni_extra = {**extra, "core_fulltext_kontrol_edildi": True}
    if metin:
        guncellemeler.append({"link": satir["link"], "full_text": metin, "extra": json.dumps(yeni_extra)})
    else:
        basarisiz.append({"link": satir["link"], "extra": json.dumps(yeni_extra)})

    if i % 10 == 0 or i == len(core_satirlari):
        print(f"  [{i}/{len(core_satirlari)}] işlendi ({len(guncellemeler)} başarılı, {len(basarisiz)} bulunamadı)")

print(f"\nToplam: {len(guncellemeler)} makale full_paper'a yükseltilecek, "
      f"{len(basarisiz)} makale abstract_only kalacak (kontrol edildi olarak işaretlenecek).")

# COMMAND ----------

# --- raw_articles'ı güncelle: full_text bulunanlar full_paper'a yükselir ---

from pyspark.sql import Row

if guncellemeler:
    guncelleme_df = spark.createDataFrame([Row(**g) for g in guncellemeler])
    guncelleme_df.createOrReplaceTempView("core_fulltext_guncellemeleri")

    spark.sql("""
        MERGE INTO workspace.default.raw_articles AS hedef
        USING core_fulltext_guncellemeleri AS kaynak
        ON hedef.link = kaynak.link
        WHEN MATCHED THEN UPDATE SET
            hedef.full_text = kaynak.full_text,
            hedef.doc_type = 'full_paper',
            hedef.extra = kaynak.extra
    """)
    print(f"{len(guncellemeler)} makale güncellendi (full_text dolduruldu, doc_type='full_paper').")

# --- kontrol edilip full_text bulunamayanları işaretle (tekrar denenmesin) ---

if basarisiz:
    isaretleme_df = spark.createDataFrame([Row(**g) for g in basarisiz])
    isaretleme_df.createOrReplaceTempView("core_kontrol_isaretleri")

    spark.sql("""
        MERGE INTO workspace.default.raw_articles AS hedef
        USING core_kontrol_isaretleri AS kaynak
        ON hedef.link = kaynak.link
        WHEN MATCHED THEN UPDATE SET
            hedef.extra = kaynak.extra
    """)
    print(f"{len(basarisiz)} makale 'kontrol edildi, tam metin bulunamadı' olarak işaretlendi.")

# COMMAND ----------

spark.sql("""
    SELECT source_type, doc_type, COUNT(*) as adet,
           COUNT(full_text) as full_text_dolu
    FROM workspace.default.raw_articles
    WHERE source_type = 'core_api'
    GROUP BY source_type, doc_type
""").show(truncate=False)