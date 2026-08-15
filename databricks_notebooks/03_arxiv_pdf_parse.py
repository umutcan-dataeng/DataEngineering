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
# akademik PDF'leri doğru sırayla okuyor.

import json
import requests
import io
import time
import pdfplumber

# COMMAND ----------

import re

def referanslari_kes(tam_metin: str) -> str:
    """
    'References' / 'Bibliography' başlığından sonrasını atar. Bu bölüm
    (yazar/dergi/DOI listesi) retrieval için düşük bilgi değeri taşır ama
    chunk sayısını (dolayısıyla embed maliyetini) önemli ölçüde şişirir.
    Kayıpsız bir azaltma - atılan kısım zaten "bilgi" değil "kaynakça".

    NOT: content_hash bu KESILMIŞ metin üzerinden hesaplanacak (raw_articles'a
    yazılan full_text zaten temizlenmiş halidir) - böylece hash, gerçekte
    embed edilecek içeriği temsil eder.
    """
    
    desen = re.compile(r'\n\s*(references|bibliography)\s*\n', re.IGNORECASE)
    eslesme = desen.search(tam_metin)
    if eslesme:
        return tam_metin[:eslesme.start()].strip()
    return tam_metin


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
        tam_metin = tam_metin.replace("\x00", "")
        tam_metin = referanslari_kes(tam_metin)

        return tam_metin if tam_metin else None
    except Exception as e:
        print(f"  PDF çekme hatası ({pdf_url}): {e}")
        return None

# COMMAND ----------

# --- Tekil doğrulama testi (isteğe bağlı, ana akışı etkilemez) ---

satir = spark.sql("""
    SELECT title, extra
    FROM workspace.default.raw_articles
    WHERE source_type = 'arxiv_api'
    LIMIT 1
""").collect()[0]

extra_test = json.loads(satir["extra"])
test_pdf_url = extra_test["pdf_url"]
print("Test edilecek makale:", satir["title"])
print("PDF URL:", test_pdf_url)

baslangic = time.time()
test_metin = arxiv_pdf_metnini_cek(test_pdf_url)
sure = time.time() - baslangic

if test_metin:
    print(f"Dönüştürme süresi: {sure:.1f} saniye")
    print(f"Toplam karakter: {len(test_metin)}")
    print("--- İlk 1500 karakter ---")
    print(test_metin[:1500])
else:
    print("Metin çıkarılamadı.")

# COMMAND ----------

# --- Tüm arXiv makalelerini işle ---
# Her satır için: pdf_url'i extra'dan çek, PDF'i indir, metni çıkar,
# raw_articles'da full_text + doc_type güncelle.
#
# IDEMPOTENCY (kullanıcıyla kararlaştırıldı): full_text IS NULL OR
# doc_type = 'abstract_only' - flag'e (doc_type) ek olarak gerçek hedef
# durumuna (full_text) da bakıyoruz. Böylece bir önceki çalıştırma yarıda
# kesilse bile (network hatası, job timeout) hiçbir makale atlanmaz, ama
# zaten tamamlanmış makaleler gereksiz yere tekrar işlenmez.

arxiv_satirlari = spark.sql("""
    SELECT link, extra
    FROM workspace.default.raw_articles
    WHERE source_type = 'arxiv_api'
      AND (full_text IS NULL OR doc_type = 'abstract_only')
""").collect()

print(f"{len(arxiv_satirlari)} arXiv makalesi PDF'ten metne çevrilecek.")

guncellemeler = []
basarisiz = []

for i, satir in enumerate(arxiv_satirlari, start=1):
    extra = json.loads(satir["extra"])
    pdf_url = extra.get("pdf_url")

    if not pdf_url:
        basarisiz.append(satir["link"])
        continue

    metin = arxiv_pdf_metnini_cek(pdf_url)

    if metin:
        guncellemeler.append({"link": satir["link"], "full_text": metin})
    else:
        basarisiz.append(satir["link"])

    if i % 10 == 0 or i == len(arxiv_satirlari):
        print(f"  [{i}/{len(arxiv_satirlari)}] işlendi ({len(guncellemeler)} başarılı, {len(basarisiz)} başarısız)")

    time.sleep(1)  # arXiv sunucusuna nazik olmak için PDF indirmeler arası bekleme

print(f"\nToplam: {len(guncellemeler)} başarılı, {len(basarisiz)} başarısız.")
if basarisiz:
    print("Başarısız linkler:", basarisiz)

# COMMAND ----------

# --- raw_articles'ı güncelle: full_text yaz, doc_type'ı 'full_paper' yap ---

from pyspark.sql import Row

if guncellemeler:
    guncelleme_df = spark.createDataFrame([Row(**g) for g in guncellemeler])
    guncelleme_df.createOrReplaceTempView("arxiv_full_text_guncellemeleri")

    spark.sql("""
        MERGE INTO workspace.default.raw_articles AS hedef
        USING arxiv_full_text_guncellemeleri AS kaynak
        ON hedef.link = kaynak.link
        WHEN MATCHED THEN UPDATE SET
            hedef.full_text = kaynak.full_text,
            hedef.doc_type = 'full_paper'
    """)

    print(f"{len(guncellemeler)} makale güncellendi (full_text dolduruldu, doc_type='full_paper').")
else:
    print("Güncellenecek makale yok.")

# COMMAND ----------

spark.sql("""
    SELECT source_type, doc_type, COUNT(*) as adet,
           COUNT(full_text) as full_text_dolu
    FROM workspace.default.raw_articles
    GROUP BY source_type, doc_type
""").show(truncate=False)