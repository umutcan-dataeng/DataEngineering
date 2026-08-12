# Databricks notebook source
# MAGIC %pip install pdfplumber requests

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# KARAR NOTU (B2): Docling denendi, Databricks Serverless'te model indirme
# aşamasında kernel'i çökertti (hem convert() hem download_models() tek başına
# SIGABRT/exit 134 ile crash etti - Databricks'in kendi tanı aracı da aynı
# sonuca vardı). PyMuPDF alternatif olarak değerlendirildi ama AGPL-3.0 lisans
# riski taşıyor. pdfplumber'a karar verildi: MIT lisanslı, saf Python (derlenmiş
# uzantı/model indirme yok), koordinat bazlı okuma sayesinde çok sütunlu
# akademik PDF'leri doğru sırayla okuyor. Hız pypdf/PyMuPDF'ten düşük ama
# bizim ölçekte (günde onlarca-yüzlerce makale) önemsiz.

import json
import requests
import io
import pdfplumber

satir = spark.sql("""
    SELECT title, extra
    FROM workspace.default.raw_articles
    WHERE source_type = 'arxiv_api'
    LIMIT 1
""").collect()[0]

extra = json.loads(satir["extra"])
test_pdf_url = extra["pdf_url"]
print("Test edilecek makale:", satir["title"])
print("PDF URL:", test_pdf_url)

# COMMAND ----------

def arxiv_pdf_metnini_cek(pdf_url: str, timeout: int = 30) -> str | None:
    """
    arXiv PDF'ini indirip pdfplumber ile düz metne çevirir. Koordinat bazlı
    okuma sayesinde çok sütunlu akademik düzeni doğru sırayla okur.

    x_tolerance=1: pdfplumber'ın varsayılan boşluk toleransı (3) LaTeX
    üretimi PDF'lerde kelimeleri birbirine yapıştırıyor (canlıda gözlemlendi:
    "AgenticcodingREADMEslikeCLAUDE.md"). Düşük tolerans karakterler arası
    mesafeyi daha sıkı yorumlayıp boşlukları doğru tespit ediyor.
    """
    try:
        response = requests.get(pdf_url, timeout=timeout)
        response.raise_for_status()

        with pdfplumber.open(io.BytesIO(response.content)) as pdf:
            sayfalar = [sayfa.extract_text(x_tolerance=1) or "" for sayfa in pdf.pages]
        tam_metin = "\n".join(sayfalar).strip()

        return tam_metin if tam_metin else None
    except Exception as e:
        print(f"  PDF çekme hatası ({pdf_url}): {e}")
        return None

# COMMAND ----------

import time

baslangic = time.time()
tam_metin = arxiv_pdf_metnini_cek(test_pdf_url)
sure = time.time() - baslangic

if tam_metin:
    print(f"Dönüştürme süresi: {sure:.1f} saniye")
    print(f"Toplam karakter: {len(tam_metin)}")
    print("--- İlk 1500 karakter ---")
    print(tam_metin[:1500])
else:
    print("Metin çıkarılamadı.")