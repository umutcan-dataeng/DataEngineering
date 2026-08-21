# Databricks notebook source
# MAGIC %md
# MAGIC ### 05_europepmc_fulltext.py
# MAGIC pubmed_api kaynaklı, doc_type='abstract_only' kalan makaleler için
# MAGIC Europe PMC üzerinden açık erişim tam metin arar. 03_arxiv_pdf_parse.py'nin
# MAGIC idempotency/MERGE desenini izler - fark: arXiv'de PDF garantiydi, burada
# MAGIC her makale PMC'de bulunmayabilir/açık erişimli olmayabilir (BEKLENEN,
# MAGIC hata değil).

# COMMAND ----------

import json
import time
import requests
import xml.etree.ElementTree as ET

EUROPEPMC_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
HEADERS = {"User-Agent": "ArticlesPipeline/1.0 (mailto:umutcan.okumus23@gmail.com)"}

# COMMAND ----------

def _europepmc_istek(url: str, params: dict = None, max_deneme: int = 5) -> str | None:
    """04_fetch_pubmed.py'deki _eutils_istek ile AYNI retry/backoff mantığı -
    Europe PMC'nin de benzer 429 davranışı olabilir, aynı savunmayı tekrarlıyoruz."""
    for deneme in range(1, max_deneme + 1):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=30)
        except requests.exceptions.RequestException as e:
            bekleme = 10 * deneme
            print(f"  [EuropePMC] Bağlantı hatası (deneme {deneme}/{max_deneme}): {e}")
            time.sleep(bekleme)
            continue

        if response.status_code == 200:
            return response.text
        if response.status_code == 429:
            bekleme = 10 * deneme
            print(f"  [EuropePMC] 429 rate limit (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
            time.sleep(bekleme)
        else:
            print(f"  [EuropePMC] Beklenmeyen HTTP {response.status_code}, atlanıyor.")
            return None

    print(f"  [EuropePMC] {max_deneme} denemeden sonra vazgeçildi.")
    return None

# COMMAND ----------

def pmcid_ve_acik_erisim_bul(pmid: str) -> dict:
    """
    PMID'den Europe PMC kaydını arar. Dönüş: {pmcid, acik_erisim} - pmcid
    None ise makale PMC'de hiç yok (PubMed'de indekslenip PMC'ye hiç
    yüklenmemiş olabilir, GAYET NORMAL). acik_erisim False ise PMC'de var
    ama tam metin lisans kısıtlı - full_text çekmeye ÇALIŞMIYORUZ (401/403
    yerine önceden eleniyor).
    """
    ham = _europepmc_istek(f"{EUROPEPMC_BASE}/search", params={
        "query": f"ext_id:{pmid} AND src:med",
        "format": "json",
        "resultType": "core",
    })
    if not ham:
        return {"pmcid": None, "acik_erisim": False}

    veri = json.loads(ham)
    sonuclar = veri.get("resultList", {}).get("result", [])
    if not sonuclar:
        return {"pmcid": None, "acik_erisim": False}

    kayit = sonuclar[0]
    return {
        "pmcid": kayit.get("pmcid"),
        "acik_erisim": kayit.get("isOpenAccess") == "Y",
    }

# COMMAND ----------

def jats_govdeyi_metne_cevir(pmcid: str) -> str | None:
    """
    Europe PMC'nin fullTextXML'i JATS formatında. <body> (asıl metin) ile
    <back> (kaynakça/ekler) AYRI elementler - 03'teki gibi regex ile
    "References" başlığından sonrasını KESMEYE gerek yok, <back>'i hiç
    okumuyoruz (daha temiz: metne hiç girmiyor).

    Bölüm başlıklarını (<title>) korumak için her <sec>'in başına ekliyoruz -
    tamamen düz metne çevirip başlıkları atmak, chunking sırasında hangi
    bölümde olduğumuz bilgisini kaybettirirdi.
    """
    ham = _europepmc_istek(f"{EUROPEPMC_BASE}/{pmcid}/fullTextXML")
    if not ham:
        return None

    try:
        kok = ET.fromstring(ham)
    except ET.ParseError as e:
        print(f"    XML parse hatası ({pmcid}): {e}")
        return None

    govde = kok.find(".//body")
    if govde is None:
        return None

    parcalar = []
    for sec in govde.iter("sec"):
        baslik_el = sec.find("title")
        if baslik_el is not None and baslik_el.text:
            parcalar.append(f"\n## {baslik_el.text.strip()}\n")
        for p in sec.findall("p"):
            metin = "".join(p.itertext()).strip()
            if metin:
                parcalar.append(metin)

    # Hiç <sec> yoksa (bazı makalelerde düz <p> listesi olabilir) direkt <body>
    # altındaki paragrafları topla - boş full_text yerine ikinci bir deneme.
    if not parcalar:
        for p in govde.findall("p"):
            metin = "".join(p.itertext()).strip()
            if metin:
                parcalar.append(metin)

    tam_metin = "\n".join(parcalar).strip()
    tam_metin = tam_metin.replace("\x00", "")
    return tam_metin if tam_metin else None

# COMMAND ----------

# --- Tekil doğrulama testi (isteğe bağlı, ana akışı etkilemez) ---

satir = spark.sql("""
    SELECT title, extra
    FROM workspace.default.raw_articles
    WHERE source_type = 'pubmed_api'
    LIMIT 1
""").collect()[0]

extra_test = json.loads(satir["extra"])
test_pmid = extra_test["pmid"]
print("Test edilecek makale:", satir["title"])
print("PMID:", test_pmid)

test_kayit = pmcid_ve_acik_erisim_bul(test_pmid)
print("PMC kaydı:", test_kayit)

if test_kayit["pmcid"] and test_kayit["acik_erisim"]:
    test_metin = jats_govdeyi_metne_cevir(test_kayit["pmcid"])
    if test_metin:
        print(f"Toplam karakter: {len(test_metin)}")
        print("--- İlk 1500 karakter ---")
        print(test_metin[:1500])
    else:
        print("Metin çıkarılamadı (body boş ya da parse hatası).")
else:
    print("Bu makale PMC'de yok ya da açık erişimli değil - full_text çekilmeyecek (BEKLENEN).")

# COMMAND ----------

# --- Tüm pubmed_api makalelerini işle ---
# IDEMPOTENCY: 03_arxiv_pdf_parse.py ile AYNI mantık - full_text IS NULL OR
# doc_type='abstract_only'. Fark: burada "başarısız" olmak KALICI bir son
# durum olabilir (makale hiçbir zaman PMC'de açık erişimli olmayabilir) -
# bu yüzden her DAG çalışmasında aynı makaleyi TEKRAR TEKRAR denemek
# gereksiz API yükü. Bunu önlemek için extra'ya 'pmc_kontrol_edildi' bayrağı
# yazıyoruz (aşağıda) - kontrol edilmiş ve sonuç NEGATİF olanlar bir daha
# denenmez, sadece HİÇ kontrol edilmemiş olanlar işlenir.

pubmed_satirlari = spark.sql("""
    SELECT link, extra
    FROM workspace.default.raw_articles
    WHERE source_type = 'pubmed_api'
      AND doc_type = 'abstract_only'
      AND (extra NOT LIKE '%pmc_kontrol_edildi%' OR extra IS NULL)
""").collect()

print(f"{len(pubmed_satirlari)} PubMed makalesi Europe PMC'de kontrol edilecek.")

guncellemeler = []       # full_text bulunanlar -> full_paper'a yükselecek
kontrol_edildi_ama_yok = []  # full_text yok ama tekrar denenmesin diye işaretlenecek

for i, satir in enumerate(pubmed_satirlari, start=1):
    extra = json.loads(satir["extra"])
    pmid = extra.get("pmid")

    if not pmid:
        continue

    kayit = pmcid_ve_acik_erisim_bul(pmid)
    time.sleep(0.5)  # Europe PMC nezaket bekleme (resmi bir sınır yayınlamıyor, temkinli davranıyoruz)

    if kayit["pmcid"] and kayit["acik_erisim"]:
        metin = jats_govdeyi_metne_cevir(kayit["pmcid"])
        time.sleep(0.5)
        if metin:
            yeni_extra = {**extra, "pmcid": kayit["pmcid"], "pmc_kontrol_edildi": True}
            guncellemeler.append({
                "link": satir["link"],
                "full_text": metin,
                "extra": json.dumps(yeni_extra),
            })
        else:
            yeni_extra = {**extra, "pmcid": kayit["pmcid"], "pmc_kontrol_edildi": True}
            kontrol_edildi_ama_yok.append({"link": satir["link"], "extra": json.dumps(yeni_extra)})
    else:
        yeni_extra = {**extra, "pmc_kontrol_edildi": True}
        kontrol_edildi_ama_yok.append({"link": satir["link"], "extra": json.dumps(yeni_extra)})

    if i % 10 == 0 or i == len(pubmed_satirlari):
        print(f"  [{i}/{len(pubmed_satirlari)}] kontrol edildi "
              f"({len(guncellemeler)} full_text bulundu, {len(kontrol_edildi_ama_yok)} bulunamadı/kapalı)")

print(f"\nToplam: {len(guncellemeler)} makale full_paper'a yükseltilecek, "
      f"{len(kontrol_edildi_ama_yok)} makale abstract_only kalacak (kontrol edildi olarak işaretlenecek).")

# COMMAND ----------

# --- raw_articles'ı güncelle: full_text bulunanlar full_paper'a yükselir ---

from pyspark.sql import Row

if guncellemeler:
    guncelleme_df = spark.createDataFrame([Row(**g) for g in guncellemeler])
    guncelleme_df.createOrReplaceTempView("europepmc_fulltext_guncellemeleri")

    spark.sql("""
        MERGE INTO workspace.default.raw_articles AS hedef
        USING europepmc_fulltext_guncellemeleri AS kaynak
        ON hedef.link = kaynak.link
        WHEN MATCHED THEN UPDATE SET
            hedef.full_text = kaynak.full_text,
            hedef.doc_type = 'full_paper',
            hedef.extra = kaynak.extra
    """)
    print(f"{len(guncellemeler)} makale güncellendi (full_text dolduruldu, doc_type='full_paper').")

# --- kontrol edilip full_text bulunamayanları işaretle (tekrar denenmesin) ---

if kontrol_edildi_ama_yok:
    isaretleme_df = spark.createDataFrame([Row(**g) for g in kontrol_edildi_ama_yok])
    isaretleme_df.createOrReplaceTempView("europepmc_kontrol_isaretleri")

    spark.sql("""
        MERGE INTO workspace.default.raw_articles AS hedef
        USING europepmc_kontrol_isaretleri AS kaynak
        ON hedef.link = kaynak.link
        WHEN MATCHED THEN UPDATE SET
            hedef.extra = kaynak.extra
    """)
    print(f"{len(kontrol_edildi_ama_yok)} makale 'kontrol edildi, açık erişim yok' olarak işaretlendi.")

# COMMAND ----------

spark.sql("""
    SELECT source_type, doc_type, COUNT(*) as adet,
           COUNT(full_text) as full_text_dolu
    FROM workspace.default.raw_articles
    WHERE source_type = 'pubmed_api'
    GROUP BY source_type, doc_type
""").show(truncate=False)