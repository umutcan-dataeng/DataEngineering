# Databricks notebook source
# MAGIC %pip install docling

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# Önce gerçek bir arXiv makalesinin pdf_url'ini alalım
import json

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

from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.datamodel.base_models import InputFormat
import time

# HAFİF MOD: OCR ve gelişmiş tablo/layout modellerini kapatıyoruz.
# arXiv PDF'leri dijital (taranmış değil, native metin), OCR'a gerek yok.
# Bu ayarlar olmadan Docling varsayılan olarak ağır ML modelleri indirmeye
# çalışıyor ve Databricks Serverless'te kernel'i tıkayabiliyor (canlıda
# gözlemlendi: "Fatal error: Python kernel is unresponsive").
pipeline_options = PdfPipelineOptions()
pipeline_options.do_ocr = False
pipeline_options.do_table_structure = False

converter = DocumentConverter(
    format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
    }
)

baslangic = time.time()
sonuc = converter.convert(test_pdf_url)
sure = time.time() - baslangic

print(f"Dönüştürme süresi: {sure:.1f} saniye")
print("--- İlk 1000 karakter ---")
print(sonuc.document.export_to_markdown()[:1000])