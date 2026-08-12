# COMMAND ----------

# --- Tüm arXiv makalelerini işle ---
# Her satır için: pdf_url'i extra'dan çek, PDF'i indir, metni çıkar,
# raw_articles'da full_text + doc_type güncelle.

import time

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