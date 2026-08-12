# Databricks notebook source
# MAGIC %pip install docling

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

from docling.document_converter import DocumentConverter

# Test: raw_articles'daki gerçek bir arXiv PDF'i ile deneyelim
test_pdf_url = "https://arxiv.org/pdf/2608.11"  # gerçek bir URL ile değiştireceğiz

converter = DocumentConverter()
sonuc = converter.convert(test_pdf_url)

print(sonuc.document.export_to_markdown()[:1000])