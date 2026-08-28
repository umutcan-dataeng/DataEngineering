from airflow.sdk import DAG
from airflow.providers.databricks.operators.databricks import DatabricksRunNowOperator
from airflow.providers.standard.operators.bash import BashOperator
from airflow.providers.standard.operators.python import PythonOperator
from datetime import datetime
from collections import defaultdict 
import hashlib


def icerik_hash_hesapla(full_text: str) -> str:
    """
    dbt'deki sha2(COALESCE(full_text, summary_clean, ''), 256) ile AYNI mantık.
    raw_articles'da content_hash sütunu yok (o sadece stg_articles'ta hesaplanıyor,
    ama stg_articles full_text taşımıyor) - bu yüzden burada Python'da üretiyoruz.
    İki katmanın aynı içerik için aynı hash'i üretmesi, embed_model_version gibi
    ileride re-embed kararlarını link+hash karşılaştırmasıyla verebilmemiz için şart.
    """
    return hashlib.sha256((full_text or "").encode("utf-8")).hexdigest()

def hata_bildirimi_gonder(context):
    import smtplib
    from email.mime.text import MIMEText
    from airflow.sdk import Variable

    GMAIL_SIFRE = Variable.get("gmail_app_password")
    gonderen = "umutcanokumus23@gmail.com"
    alici = "umutcanokumus23@gmail.com"

    task_id = context["task_instance"].task_id
    dag_id = context["dag"].dag_id
    calisma_tarihi = context["ts"]
    log_url = context["task_instance"].log_url

    mesaj_govdesi = (
        f"Pipeline: {dag_id}\n"
        f"Başarısız olan task: {task_id}\n"
        f"Çalışma zamanı: {calisma_tarihi}\n"
        f"Log linki: {log_url}\n"
    )

    msg = MIMEText(mesaj_govdesi)
    msg["From"] = gonderen
    msg["To"] = alici
    msg["Subject"] = f"[HATA] Airflow: {dag_id} - {task_id}"

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(gonderen, GMAIL_SIFRE)
        server.send_message(msg)


def embed_ve_kaydet():
    from databricks import sql
    from airflow.sdk import Variable
    from llama_index.core import Document, VectorStoreIndex, StorageContext
    from llama_index.core.node_parser import SentenceSplitter
    from llama_index.core.schema import TextNode, NodeRelationship
    from llama_index.vector_stores.postgres import PGVectorStore
    from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
    from llama_index.llms.google_genai import GoogleGenAI
    from llama_index.core.schema import TransformComponent
    from llama_index.core import Settings
    from datetime import datetime as dt, timedelta, timezone
    from collections import defaultdict
    import time
    import math
    import re
    import json
    import psycopg2
    
    
    GEMINI_API_KEY = Variable.get("gemini_api_key")
    DATABRICKS_TOKEN = Variable.get("databricks_token")

    # --- Gemini modellerini LlamaIndex'e tanıt ---
    EMBED_MODEL_VERSION = "gemini-embedding-001"  # A1: metadata'ya da yazılacak

    Settings.embed_model = GoogleGenAIEmbedding(
        model_name=EMBED_MODEL_VERSION,
        api_key=GEMINI_API_KEY,
        embed_batch_size=20,  # NOT: canlı testte istek sayısını azaltmadığı doğrulandı (1 chunk = 1 istek).
    # Tier 1'de RPM/RPD bol olduğu için önemsiz, ama yanlış varsayımı düzeltiyoruz.
    )
    #Settings.llm = GoogleGenAI(
    #    model="gemini-flash-latest",
    #    api_key=GEMINI_API_KEY,
    #)
     # --- YENİ: chunk'lara sıra numarası ekleyen transform adımı ---
    class ChunkSirasiEkle(TransformComponent):
        """
        Her makalenin (ref_doc_id) kendi chunk'larına sırayla chunk_index ve
        toplam_chunk metadata'sı ekler. MODÜL SEVİYESİNDE tanımlı olmalı -
        fonksiyon içinde tanımlanırsa worker'lara dağıtılırken pickle/closure
        hatası veriyor (daha önce doğrulanmış bir sorun).

        DÜZELTME (B4 öncesi): gruplama anahtarı artık `ref_doc_id or node_id`.
        Elle üretilen TextNode'larda SOURCE relationship kurulmazsa ref_doc_id
        None döner; eskiden TÜM bu node'lar tek `None` grubuna düşüyor ve
        toplam_chunk yanlış hesaplanıyordu. Asıl düzeltme aşağıda
        (belge_tipine_gore_chunkla içinde relationship kuruluyor), bu satır
        ikinci savunma katmanı - ileride başka bir yerde elle node üretilirse
        sessizce bozulmasın.
        """
        def __call__(self, nodes, **kwargs):
            gruplar = defaultdict(list)
            for node in nodes:
                gruplar[node.ref_doc_id or node.node_id].append(node)
            for grup_anahtari, ilgili_nodelar in gruplar.items():
                toplam = len(ilgili_nodelar)
                for i, node in enumerate(ilgili_nodelar):
                    node.metadata["chunk_index"] = str(i)
                    node.metadata["toplam_chunk"] = str(toplam)
            return nodes

    # --- Databricks'ten tam metinli makaleleri çek ---
    connection = sql.connect(
        server_hostname="dbc-d003f1d7-ca08.cloud.databricks.com",
        http_path="/sql/1.0/warehouses/e0cdc8d66e7fab12",
        access_token=DATABRICKS_TOKEN,
    )
    cursor = connection.cursor()
    cursor.execute("""
        SELECT link, title, domain, source, published_ts, full_text,
               source_type, doc_type, extra
        FROM workspace.default.raw_articles
        WHERE full_text IS NOT NULL
            AND (published_ts >= current_date() - INTERVAL 30 DAYS
                 OR source_type IN ('pubmed_api', 'core_api'))
    """)
    makaleler = cursor.fetchall()
    cursor.close()
    connection.close()

    print(f"{len(makaleler)} makale raw_articles'dan okundu.")

    # --- content_hash + chunk-tamlık farkında dedup kontrolü ---
    # "link zaten var mı" değil, "link ŞU ANKİ içerikle VE TAM olarak mı
    # embed edildi" sorusuna bakıyoruz. Bir makale kısmi (429 ile yarıda
    # kesilmiş) kalmışsa, TAMAMLANMIŞ sayılmaz - eski kalıntı silinip
    # baştan tam olarak yeniden denenir.
    pg_conn = psycopg2.connect(
        host="pgvector", port=5432, dbname="articles_vectordb",
        user="rag_user", password="rag_password",
    )
    pg_cursor = pg_conn.cursor()
    pg_cursor.execute("""
        SELECT metadata_->>'ref_doc_id', metadata_->>'content_hash',
               COUNT(*) as gercek_chunk, MAX((metadata_->>'toplam_chunk')::int) as beklenen_chunk
        FROM data_article_embeddings
        WHERE metadata_->>'ref_doc_id' IS NOT NULL
        GROUP BY metadata_->>'ref_doc_id', metadata_->>'content_hash'
    """)
    islenmis_hash_haritasi = {}
    for link, hash_, gercek, beklenen in pg_cursor.fetchall():
        if beklenen is not None and gercek == beklenen:
            islenmis_hash_haritasi[link] = hash_
    pg_cursor.close()
    pg_conn.close()

    print(f"{len(islenmis_hash_haritasi)} makale TAM ve GÜNCEL olarak embed edilmiş.")

    yeni_makaleler = []
    guncellenecek_linkler = []

    for m in makaleler:
        link = m[0]
        guncel_hash = icerik_hash_hesapla(m[5])  # full_text index 5
        eski_hash = islenmis_hash_haritasi.get(link)
        if eski_hash is None:
            yeni_makaleler.append(m)
            guncellenecek_linkler.append(link)  # kısmi kalıntı varsa temizle
        elif eski_hash != guncel_hash:
            yeni_makaleler.append(m)
            guncellenecek_linkler.append(link)

    print(f"{len(yeni_makaleler)} makale işlenecek "
          f"({len(guncellenecek_linkler)} tanesi yeni/güncelleme/kısmi-tamamlama).")

    if guncellenecek_linkler:
        pg_conn = psycopg2.connect(
            host="pgvector", port=5432, dbname="articles_vectordb",
            user="rag_user", password="rag_password",
        )
        pg_cursor = pg_conn.cursor()

        # Silmeden ÖNCE, hangi makalelerin (link + başlık + kaç chunk'ının)
        # silineceğini görelim - "27 chunk silindi" yerine "hangi 27 chunk,
        # hangi makalelere ait" bilgisi.
        pg_cursor.execute("""
            SELECT metadata_->>'ref_doc_id', metadata_->>'title', COUNT(*)
            FROM data_article_embeddings
            WHERE metadata_->>'ref_doc_id' = ANY(%s)
            GROUP BY metadata_->>'ref_doc_id', metadata_->>'title'
        """, (guncellenecek_linkler,))
        silinecekler = pg_cursor.fetchall()

        pg_cursor.execute(
            "DELETE FROM data_article_embeddings WHERE metadata_->>'ref_doc_id' = ANY(%s)",
            (guncellenecek_linkler,),
        )
        silinen = pg_cursor.rowcount
        pg_conn.commit()
        pg_cursor.close()
        pg_conn.close()

        print(f"  {silinen} eski/kısmi chunk silindi ({len(silinecekler)} makaleden):")
        for link, baslik, adet in silinecekler:
            baslik_kisa = (baslik or "?")[:55]
            print(f"    - [{baslik_kisa}] {adet} chunk silindi ({link})")
        # guncellenecek_linkler içinde olup pgvector'da HİÇ kaydı olmayanlar
        # (yani "silinen" değil "yeni") - bu farkı da netleştirelim.
        silinen_linkler = {row[0] for row in silinecekler}
        hic_kaydi_olmayanlar = set(guncellenecek_linkler) - silinen_linkler
        if hic_kaydi_olmayanlar:
            print(f"  ({len(hic_kaydi_olmayanlar)} link zaten hiç embed edilmemişti, silinecek bir şey yoktu)")

    if not yeni_makaleler:
        print("İşlenecek yeni makale yok, çıkılıyor.")
        return

    vector_store = PGVectorStore.from_params(
        host="pgvector", port=5432, database="articles_vectordb",
        user="rag_user", password="rag_password",
        table_name="article_embeddings", embed_dim=3072,
    )
    storage_context = StorageContext.from_defaults(vector_store=vector_store)

    # --- B3: doc_type'a göre chunking policy ---
    # news ve full_paper AYNI splitter'ı kullanır (araştırma: 512-1024 token
    # civarı, daha büyük pencere değil - "context cliff" ~2500 token'da
    # kaliteyi düşürüyor). Fark chunk boyutunda değil, referans/bibliyografya
    # bölümünün embed öncesi kesilmiş olmasında (03_arxiv_pdf_parse.py).
    # doc_type'a göre AYRI chunk boyutu:
    # - news: 1024 (A0 baseline'ı bu ayarla ölçüldü, recall@5=0.9309 - kısa
    #   metinlerde küçük chunk daha keskin eşleşme veriyor, ve haberler zaten
    #   az chunk ürettiği için 2048'e çıkarmanın API tasarrufu ihmal edilebilir)
    # - full_paper: 2048 (RPD darboğazı - her chunk 1 istek, günlük 1000 limit;
    #   40 chunk/makale -> ~20 chunk/makale, kotayı yarıya indiriyor)
    splitter_news = SentenceSplitter(chunk_size=1024, chunk_overlap=200)
    # B4-4 bulgusu: chunk_size=2048 ile engineering (full_paper) golden set'inde
    # recall@5=0.067 çıktı (ai_tech'in 0.98'ine karşı). Dönen chunk'ların skorları
    # 0.55-0.68 aralığında sıkışmıştı - hiçbir chunk keskin eşleşme veremiyordu,
    # çünkü 2048 token'lık chunk makalenin birden fazla bölümünü (yöntem+deney+
    # sonuç) tek vektörde "seyreltiyor". 2048 seçimi RPD tasarrufu için yapılmıştı
    # (roadmap B3), retrieval kalitesi ölçülmeden. 1024'e düşürüyoruz - haberle
    # aynı boyut, daha keskin/dar embedding.
    splitter_full_paper = SentenceSplitter(chunk_size=1024, chunk_overlap=200)
    # chunk_size yarıya indiği için makale başına chunk sayısı ~2 katına çıkar
    # (önceki ortalama ~13.4 chunk/makale idi, şimdi ~27 beklenir). MAKALE_BASINA_MAX_CHUNK
    # bunu karşılayacak şekilde artırılıyor (roadmap'te zaten 120 planlanmıştı).
    MAKALE_BASINA_MAX_CHUNK = 120

    def belge_tipine_gore_chunkla(document) -> list:
        doc_type = document.metadata.get("doc_type", "news")
        baslik = document.metadata.get("title", "")[:55]
        if doc_type == "abstract_only":
            # DÜZELTME (B4 öncesi): elle TextNode üretirken SOURCE relationship'i
            # de kurmak ZORUNLU. Aksi halde node.ref_doc_id None kalır ve:
            #   1) ChunkSirasiEkle tüm abstract'ları tek grupta toplar,
            #   2) pgvector'a ref_doc_id NULL yazılır,
            #   3) dedup haritası (metadata_->>'ref_doc_id') bu makaleyi HİÇ
            #      göremez -> makale HER DAG çalışmasında yeniden embed edilir
            #      (kalıcı RPD sızıntısı).
            # as_related_node_info(), document.doc_id'yi (= link) taşıyan bir
            # RelatedNodeInfo üretir; SentenceSplitter'ın kendi node'larına
            # kurduğu ilişkinin birebir aynısı.
            #
            # metadata=dict(...) ile KOPYA veriyoruz: aynı dict referansı
            # paylaşılırsa ChunkSirasiEkle'nin node'a yazdığı chunk_index,
            # document.metadata'yı da mutate eder.
            node = TextNode(text=document.text, metadata=dict(document.metadata))
            node.relationships[NodeRelationship.SOURCE] = document.as_related_node_info()
            print(f"    [{baslik}] abstract_only -> 1 chunk (bölünmedi, ref_doc_id={node.ref_doc_id})")
            return [node]

        aktif_splitter = splitter_full_paper if doc_type == "full_paper" else splitter_news
        nodes = aktif_splitter.get_nodes_from_documents([document])
        orijinal_sayi = len(nodes)
        if orijinal_sayi > MAKALE_BASINA_MAX_CHUNK:
            kirpilan = orijinal_sayi - MAKALE_BASINA_MAX_CHUNK
            print(f"    [{baslik}] {orijinal_sayi} chunk üretildi -> "
                  f"{MAKALE_BASINA_MAX_CHUNK}'e KIRPILDI ({kirpilan} chunk ATLANDI)")
            nodes = nodes[:MAKALE_BASINA_MAX_CHUNK]
        else:
            print(f"    [{baslik}] {orijinal_sayi} chunk üretildi (sınır aşılmadı)")
        return nodes

    # 24000 (%80) yetersiz kaldı - canlıda 429 alındı (grafik: hem TPM hem RPM
    # peak sınıra dayandı). İki muhtemel sebep: (1) karakter/4 token tahmini
    # teknik/akademik metinde gerçek token sayısını düşük gösteriyor olabilir,
    # (2) Gemini'nin TPM penceresi KAYAN (rolling) 60sn, bizim _pencere_baslangic
    # mekanizmamız ise SABİT pencere - ikisi tam hizalı olmayabilir, "bizim
    # pencere temiz" dediğimiz an Gemini'nin gerçek penceresinde önceki
    # makalenin token'ları hâlâ aktif olabilir. %50'lik pay bu iki belirsizliği
    # de yutacak kadar geniş. Alt gruplar artık ~18-19 chunk'a düşer
    # (embed_batch_size=20'ye yakın), bu da gerçek API istek sayısını
    # ARTIRMAZ (ceil(19/20)=1 vs önceki ceil(30/20)=2 - aslında azaltabilir).
    TPM_GUVENLI_SINIR = 500000
    # KAYAN PENCERE: her isteğin (zaman_damgasi, token_miktari) çiftini
    # tutuyoruz. "60 saniye geçti mi, sıfırla" gibi kaba bir sabit pencere
    # yerine, HER kontrol anında "son 60 saniyede gerçekten ne kadar token
    # gönderildi" hesaplanıyor - Gemini'nin kendi kayan pencere davranışıyla
    # birebir örtüşen bir mantık, hizalanma garantisi yok sorununu çözer.
    _istek_gecmisi = []  # [(zaman, token), ...]

    # --- RPD (günlük istek) bütçe takibi ---
    # Büyük birikme (örn. bir gün atlanıp ertesi gün 300+ makale) RPD'yi
    # (1000) aşabilir. Sınıra yaklaşınca İŞİ DURDURUYORUZ (hata değil,
    # bilinçli erteleme) - kalan makaleler idempotency sayesinde ERTESİ GÜN
    # otomatik devam eder.
    RPD_GUVENLI_SINIR = 50000

    def _kota_gunu() -> str:
        # RPD gece yarısı Pasifik'te (08:00 UTC) sıfırlanır
        return (dt.now(timezone.utc) - timedelta(hours=8)).date().isoformat()

    def _rpd_sayaci_oku() -> int:
        conn = psycopg2.connect(host="pgvector", port=5432, dbname="articles_vectordb",
                                user="rag_user", password="rag_password")
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS gemini_kota_kullanim (
                kota_gunu TEXT PRIMARY KEY,
                istek_sayisi INT NOT NULL DEFAULT 0
            )
        """)
        conn.commit()
        cur.execute("SELECT istek_sayisi FROM gemini_kota_kullanim WHERE kota_gunu = %s",
                    (_kota_gunu(),))
        satir = cur.fetchone()
        cur.close(); conn.close()
        return satir[0] if satir else 0

    def _rpd_sayaci_arttir(miktar: int):
        conn = psycopg2.connect(host="pgvector", port=5432, dbname="articles_vectordb",
                                user="rag_user", password="rag_password")
        cur = conn.cursor()
        cur.execute("""
            INSERT INTO gemini_kota_kullanim (kota_gunu, istek_sayisi)
            VALUES (%s, %s)
            ON CONFLICT (kota_gunu) DO UPDATE
            SET istek_sayisi = gemini_kota_kullanim.istek_sayisi + EXCLUDED.istek_sayisi
        """, (_kota_gunu(), miktar))
        conn.commit(); cur.close(); conn.close()

    _gunluk_istek_sayaci = _rpd_sayaci_oku()
    print(f"\nBugünkü ({_kota_gunu()}) RPD kullanımı: "
          f"{_gunluk_istek_sayaci}/{RPD_GUVENLI_SINIR} (gerçek limit: Unlimited, paid tier)")

    
    # _token_sayim_client = genai.Client(api_key=GEMINI_API_KEY)

    def token_tahmini(metin: str) -> int:
        """
        count_tokens API çağrısı KALDIRILDI. Sebep: o çağrılar da embedding
        modelinin TPM sayacına giriyor - her chunk'ı iki kez saydırıyorduk
        (canlıda gözlemlendi: 23.868 token hesapladık ama gerçekte 44K TPM
        tüketildi, ~2 kat).

        Artık API'ye sormuyoruz: SentenceSplitter zaten chunk_size'ı GARANTİ
        ediyor (news 1024, full_paper 2048 token), yani üst sınırı biliyoruz.
        Karakter tabanlı tahmini bu üst sınırla kısıtlıyoruz. //3 kullanıyoruz
        (//4 değil) çünkü //4 gerçek token sayısını sistematik olarak düşük
        gösteriyordu - kötümser tahmin güvenli tarafta kalır.
        """
        return min(2048, max(1, len(metin) // 3))
        
    _token_cache = {}

    def token_cacheli(node) -> int:
        """
        Aynı node'un token tahmini 3 ayrı yerde hesaplanıyor (alt gruplama +
        loglama + işleme). Artık API çağrısı yok (count_tokens kaldırıldı),
        sadece string uzunluğu hesabı - ama cache yine de gereksiz tekrarı
        önlüyor.
        """
        if node.node_id not in _token_cache:
            _token_cache[node.node_id] = token_tahmini(node.text)
        return _token_cache[node.node_id]

    def _pencere_temizle():
        """Son 60 saniyeden eski kayıtları at - kayan pencerenin dışında kalanlar."""
        simdi = time.time()
        while _istek_gecmisi and (simdi - _istek_gecmisi[0][0]) > 60:
            _istek_gecmisi.pop(0)

    def _pencerede_toplam_token() -> int:
        _pencere_temizle()
        return sum(token for _, token in _istek_gecmisi)

    def tpm_bekle_gerekirse(eklenecek_token: int):
        mevcut_toplam = _pencerede_toplam_token()
        if mevcut_toplam + eklenecek_token > TPM_GUVENLI_SINIR:
            # En eski kaydın pencereden çıkmasını bekle - bu, "60sn sabit
            # bekle" yerine SADECE gereken kadar bekler, genelde daha kısa.
            simdi = time.time()
            en_eski_zaman = _istek_gecmisi[0][0] if _istek_gecmisi else simdi
            bekleme = max(0, 60 - (simdi - en_eski_zaman)) + 2
            print(f"    TPM güvenli sınıra ulaşıldı: son 60sn'de (kayan pencere) "
                  f"~{mevcut_toplam} token gönderildi, +{eklenecek_token} token daha "
                  f"eklenirse {mevcut_toplam + eklenecek_token} token olacaktı "
                  f"(sınır: {TPM_GUVENLI_SINIR}). {bekleme:.0f}sn bekleniyor...")
            time.sleep(bekleme)
            _pencere_temizle()

    def _istek_kaydet(token_miktari: int):
        _istek_gecmisi.append((time.time(), token_miktari))

    def rpd_asildi_mi() -> bool:
        return _gunluk_istek_sayaci >= RPD_GUVENLI_SINIR

    def index_e_yaz_retry_ile(nodes, max_deneme: int = 3):
        """True | False | 'RPD_TUKENDI' döner."""
        nonlocal _gunluk_istek_sayaci
        for deneme in range(1, max_deneme + 1):
            try:
                VectorStoreIndex(nodes=nodes, storage_context=storage_context)
                _gunluk_istek_sayaci += len(nodes)
                _rpd_sayaci_arttir(len(nodes))
                return True
            except Exception as e:
                hata_metni = str(e)
                if "429" in hata_metni or "RESOURCE_EXHAUSTED" in hata_metni:
                    kisa_sebep = hata_metni[:2000].replace("\n", " ")
                    _gunluk_istek_sayaci += len(nodes)
                    _rpd_sayaci_arttir(len(nodes))

                    # RPD (günlük) kotası tükendiyse beklemek işe yaramaz -
                    # gece yarısı Pasifik'te (08:00 UTC) sıfırlanır.
                    if "PerDay" in hata_metni or "RequestsPerDay" in hata_metni:
                        print(f"    429 GÜNLÜK KOTA TÜKENMİŞ (RPD). Google'ın kotası "
                              f"gece yarısı Pasifik'te (08:00 UTC) sıfırlanır - beklemek "
                              f"işe yaramaz. TÜM İŞ durduruluyor. Sebep: {kisa_sebep}")
                        return "RPD_TUKENDI"

                    # RPM/TPM tipi geçici hata - Gemini'nin önerdiği süreyi kullan
                    onerilen_bekleme = None
                    eslesme = re.search(r"retry in (\d+\.?\d*)s", hata_metni)
                    if eslesme:
                        onerilen_bekleme = float(eslesme.group(1)) + 2
                    bekleme = onerilen_bekleme if onerilen_bekleme else 30 * deneme

                    print(f"    429 (deneme {deneme}/{max_deneme}), {bekleme:.0f}sn "
                          f"bekleniyor... Sebep: {kisa_sebep}")
                    time.sleep(bekleme)
                else:
                    print(f"    Beklenmeyen hata: {hata_metni[:300]}")
                    return False
        print(f"    {max_deneme} denemeden sonra vazgeçildi, bir sonraki DAG çalışmasında tekrar denenecek.")
        return False

    
    def grup_isle(makale_listesi, grup_boyutu, etiket=""):
        toplam_makale = len(makale_listesi)
        for i in range(0, toplam_makale, grup_boyutu):
            if rpd_asildi_mi():
                kalan = toplam_makale - i
                print(f"  RPD güvenli sınırına ({RPD_GUVENLI_SINIR}) ulaşıldı, "
                      f"{kalan} makale ERTESİ GÜNE bırakılıyor.")
                return

            grup = makale_listesi[i:i+grup_boyutu]
            grup_no = i // grup_boyutu + 1
            grup_toplam = (toplam_makale + grup_boyutu - 1) // grup_boyutu
            baslik_ozet = grup[0][1][:55] if grup_boyutu == 1 else f"{len(grup)} makale"
            print(f"\n{'='*50}\n[{etiket.upper()} — {grup_no}/{grup_toplam}] İşleniyor: {baslik_ozet}\n{'='*50}")

            documents = []
            for (link, title, domain, source, published_ts, full_text,
                 source_type, doc_type, extra) in grup:
                # dal (alt-dal etiketi, örn. 'insaat', 'biyomedikal') extra
                # JSON'unun İÇİNDE geliyor (adapter'lar domains.yml'deki
                # source.dal'ı oraya yazıyor). retrieval.py'de domain/source
                # ile AYNI şekilde (top-level metadata + MetadataFilter)
                # filtrelenebilsin diye burada extra'dan çıkarıp metadata'ya
                # PROMOTE ediyoruz. extra bozuksa/yoksa sessizce None kalır -
                # dal filtresiz makaleler mevcut davranışı korur (geriye uyumlu).
                try:
                    dal = (json.loads(extra) if extra else {}).get("dal")
                except (json.JSONDecodeError, TypeError):
                    dal = None

                documents.append(Document(
                    text=(full_text or "").replace("\x00", ""),
                    metadata={
                        "link": link, "title": title, "domain": domain,
                        "source": source, "dal": dal, "published_at": str(published_ts),
                        "source_type": source_type, "doc_type": doc_type,
                        "extra": extra,
                        "content_hash": icerik_hash_hesapla((full_text or "").replace("\x00", "")),
                        "embed_model_version": EMBED_MODEL_VERSION,
                    },
                    doc_id=link,
                ))

            tum_node_lar = []
            for doc in documents:
                tum_node_lar.extend(belge_tipine_gore_chunkla(doc))
            tum_node_lar = ChunkSirasiEkle()(tum_node_lar)

            alt_gruplar = []
            mevcut_alt_grup = []
            mevcut_alt_grup_token = 0
            # Alt grup hem TOKEN hem CHUNK SAYISI ile sınırlı. Sadece token
            # sınırı yetmiyordu: 10 chunk saniyeler içinde art arda gidince
            # Gemini'nin kayan penceresi bunu tek bir "an" olarak görüp
            # limite değiyor (429, ama QuotaFailure detayı yok = tanımlı
            # kotayı aşmıyoruz, anlık dalgalanma).
            ALT_GRUP_MAX_CHUNK = 20
            for node in tum_node_lar:
                node_token = token_cacheli(node)
                if mevcut_alt_grup and (
                    mevcut_alt_grup_token + node_token > TPM_GUVENLI_SINIR
                    or len(mevcut_alt_grup) >= ALT_GRUP_MAX_CHUNK
                ):
                    # Bu chunk eklenirse sınır aşılacaktı - sepeti burada kapat.
                    alt_gruplar.append(mevcut_alt_grup)
                    mevcut_alt_grup = []
                    mevcut_alt_grup_token = 0
                mevcut_alt_grup.append(node)
                mevcut_alt_grup_token += node_token
            if mevcut_alt_grup:
                alt_gruplar.append(mevcut_alt_grup)

            print(f"    Toplam {len(tum_node_lar)} chunk, {len(alt_gruplar)} alt gruba bölündü "
                  f"(TPM güvenli sınırı: {TPM_GUVENLI_SINIR} token/alt-grup).")
            if len(alt_gruplar) > 1:
                # Her alt grubun neden orada kesildiğini göster: bölme kriteri
                # chunk SAYISI değil, o alt gruptaki chunk'ların TOPLAM tahmini
                # token hacmi - aynı chunk sayısı farklı makalelerde farklı
                # sayıda alt gruba bölünebilir (metnin karakter yoğunluğuna bağlı).
                for alt_i, alt_grup in enumerate(alt_gruplar, start=1):
                    alt_grup_token = sum(token_cacheli(n) for n in alt_grup)
                    print(f"      -> Alt grup {alt_i}: {len(alt_grup)} chunk, "
                          f"~{alt_grup_token} token (sınır {TPM_GUVENLI_SINIR}'e "
                          f"{'yakın, bir sonraki chunk sığmadı' if alt_i < len(alt_gruplar) else 'kadar son parça'})")

            toplam_basarili_chunk = 0
            for alt_i, alt_grup in enumerate(alt_gruplar, start=1):
                if rpd_asildi_mi():
                    kalan_chunk = sum(len(g) for g in alt_gruplar[alt_i-1:])
                    print(f"    RPD sınırına ulaşıldı, {kalan_chunk} chunk ERTESİ GÜNE bırakılıyor.")
                    break

                alt_grup_token = sum(token_cacheli(n) for n in alt_grup)
                tpm_bekle_gerekirse(alt_grup_token)

                basarili = index_e_yaz_retry_ile(alt_grup)
                if basarili == "RPD_TUKENDI":
                    return  # tüm grup_isle'ı durdur, kalanı yarına bırak
                if basarili:
                    _istek_kaydet(alt_grup_token)
                    toplam_basarili_chunk += len(alt_grup)
                    # TAHMİNİ - Gemini'den gerçek istek sayısını doğrulamıyoruz,
                    # sadece embed_batch_size=20 varsayımıyla hesaplıyoruz
                    # (LlamaIndex'in gerçekte kaç HTTP isteği attığını bize
                    # raporlamıyor). Token sayımının aksine bu GERÇEK ölçüm değil.
                    tahmini_api_cagrisi = math.ceil(len(alt_grup) / 20)
                    print(f"    ✓ [{etiket}] Alt grup {alt_i}/{len(alt_gruplar)}: "
                          f"{len(alt_grup)} chunk, {alt_grup_token} token (gerçek), "
                          f"~{tahmini_api_cagrisi} API çağrısı (TAHMİNİ) ile YAZILDI. "
                          f"[RPD: {_gunluk_istek_sayaci}/{RPD_GUVENLI_SINIR}]")
                else:
                    kalan_bu_alt_grup = len(alt_grup)
                    kalan_sonraki = sum(len(g) for g in alt_gruplar[alt_i:])
                    print(f"    ✗ Alt grup {alt_i}/{len(alt_gruplar)}: "
                          f"{kalan_bu_alt_grup} chunk YAZILAMADI (3 deneme tükendi). "
                          f"Bu ve sonraki alt gruplardaki toplam {kalan_bu_alt_grup + kalan_sonraki} chunk "
                          f"bir sonraki DAG çalışmasında baştan denenecek.")
                    break  # bu makalenin kalan alt gruplarını da atla, tutarsız kısmi yazma birikmesin
                time.sleep(1)

            if toplam_basarili_chunk == len(tum_node_lar):
                print(f"    → TAMAMLANDI: {toplam_basarili_chunk}/{len(tum_node_lar)} chunk (tam).")
            elif toplam_basarili_chunk > 0:
                print(f"    → KISMİ: {toplam_basarili_chunk}/{len(tum_node_lar)} chunk yazıldı, "
                      f"kalan bir sonraki çalıştırmada tamamlanacak.")
            else:
                print(f"    → BAŞARISIZ: hiç chunk yazılamadı, bir sonraki çalıştırmada tekrar denenecek.")

    # full_paper TEK TEK işlenir (tek başına TPM'e yaklaşabildiği için),
    # news/abstract_only 5'li grup halinde (küçük, TPM riski düşük).
    full_paper_makaleler = [m for m in yeni_makaleler if m[7] == "full_paper"]
    diger_makaleler = [m for m in yeni_makaleler if m[7] != "full_paper"]

    print(f"\nfull_paper: {len(full_paper_makaleler)} makale (tek tek işlenecek)")
    grup_isle(full_paper_makaleler, grup_boyutu=1, etiket="full_paper")

    print(f"\nnews/abstract_only: {len(diger_makaleler)} makale (5'li grup)")
    grup_isle(diger_makaleler, grup_boyutu=5, etiket="news/abstract")

    # --- SONUÇ RAPORU: pgvector'un GERÇEK durumuna bakarak özetle ---
    # Python'da sayaç tutmak yerine (kısmi yazmalarda yanılma payı olur),
    # bu çalıştırmada işlenmesi GEREKEN her linkin pgvector'daki gerçek
    # chunk durumunu sorguluyoruz - kesin, güvenilir bir özet.
    tum_islenmesi_gereken_linkler = [m[0] for m in yeni_makaleler]

    pg_conn = psycopg2.connect(
        host="pgvector", port=5432, dbname="articles_vectordb",
        user="rag_user", password="rag_password",
    )
    pg_cursor = pg_conn.cursor()
    pg_cursor.execute("""
        SELECT metadata_->>'ref_doc_id',
               COUNT(*) as gercek_chunk,
               MAX((metadata_->>'toplam_chunk')::int) as beklenen_chunk
        FROM data_article_embeddings
        WHERE metadata_->>'ref_doc_id' = ANY(%s)
        GROUP BY metadata_->>'ref_doc_id'
    """, (tum_islenmesi_gereken_linkler,))
    gercek_durum = {row[0]: (row[1], row[2]) for row in pg_cursor.fetchall()}
    pg_cursor.close()
    pg_conn.close()

    tam, kismi, hic = 0, 0, 0
    kismi_detay = []
    for link in tum_islenmesi_gereken_linkler:
        if link not in gercek_durum:
            hic += 1
        else:
            gercek, beklenen = gercek_durum[link]
            if beklenen is not None and gercek == beklenen:
                tam += 1
            else:
                kismi += 1
                kismi_detay.append((link, gercek, beklenen))

    print("\n" + "=" * 60)
    print("EMBED İŞLEMİ ÖZET RAPORU")
    print("=" * 60)
    print(f"Bu çalıştırmada işlenmesi gereken makale : {len(tum_islenmesi_gereken_linkler)}")
    print(f"  ✓ Tam başarılı                          : {tam}")
    print(f"  ~ Kısmi (bir sonraki çalıştırmada devam edecek) : {kismi}")
    print(f"  ✗ Hiç işlenemedi                        : {hic}")
    if kismi_detay:
        print("\nKısmi kalan makaleler:")
        for link, gercek, beklenen in kismi_detay:
            print(f"  - {link}: {gercek}/{beklenen} chunk")
    print("=" * 60)

with DAG(
    dag_id="fetch_articles_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule=None,   #@daily yap sonrasında
    catchup=False,
    default_args={
        "on_failure_callback": hata_bildirimi_gonder,
    },
) as dag:

    fetch_articles = DatabricksRunNowOperator(
        task_id="fetch_articles",
        databricks_conn_id="databricks_default",
        job_id=998396375289778,
    )

    fetch_arxiv = DatabricksRunNowOperator(
        task_id="fetch_arxiv",
        databricks_conn_id="databricks_default",
        job_id=965649450953827,
    )

    arxiv_pdf_parse = DatabricksRunNowOperator(
        task_id="arxiv_pdf_parse",
        databricks_conn_id="databricks_default",
        job_id=833346909439227,
    )

    fetch_pubmed = DatabricksRunNowOperator(
        task_id="fetch_pubmed",
        databricks_conn_id="databricks_default",
        job_id=909285966447557,  # 04_fetch_pubmed.py notebook'u Databricks'te job olarak
                                      # oluşturulunca buraya yazılacak (01/02/03'teki gibi)
    )

    europepmc_fulltext_parse = DatabricksRunNowOperator(
        task_id="europepmc_fulltext_parse",
        databricks_conn_id="databricks_default",
        job_id=271129029187574,  # senin Databricks'ten alacağın ID
    )

    fetch_core = DatabricksRunNowOperator(
        task_id="fetch_core",
        databricks_conn_id="databricks_default",
        job_id=318706595698236,  # 06_fetch_core.py
    )

    core_fulltext_fallback = DatabricksRunNowOperator(
        task_id="core_fulltext_fallback",
        databricks_conn_id="databricks_default",
        job_id=1062887982509437,  # 07_core_fulltext_fallback.py
    )

    run_dbt_models = BashOperator(
    task_id="run_dbt_models",
    bash_command=(
        "cd /opt/airflow/dbt_project && "
        "rm -rf target && "
        "dbt --no-partial-parse run --select stg_articles daily_article_counts "
        "--warn-error-options '{\"error\": [\"NoNodesForSelectionCriteria\"]}' "
        "--profiles-dir /opt/airflow/dbt_project/dbt_profile"
    ),
)

    run_dbt_tests = BashOperator(
    task_id="run_dbt_tests",
    bash_command=(
        "cd /opt/airflow/dbt_project && "
        "dbt --no-partial-parse test --select stg_articles daily_article_counts "
        "--warn-error-options '{\"error\": [\"NoNodesForSelectionCriteria\"]}' "
        "--profiles-dir /opt/airflow/dbt_project/dbt_profile"
    ),
)

    generate_embeddings = PythonOperator(
        task_id="embed_ve_kaydet",
        python_callable=embed_ve_kaydet,
    )

    # fetch_articles (RSS) ve fetch_arxiv PARALEL çalışır, birbirini beklemez.
    # arxiv_pdf_parse SADECE fetch_arxiv'e bağımlı (PDF işlemek için önce
    # arXiv metadata'sının raw_articles'da olması gerekiyor).
    # dbt hem RSS hem arXiv verisinin raw_articles'a yazılmış olmasını bekler
    # - bu yüzden run_dbt_models, fetch_articles VE arxiv_pdf_parse'ın ikisini
    # de bekliyor (RSS zaten hızlı biter, arXiv+PDF parse daha uzun sürer).
        # fetch_articles (RSS), fetch_arxiv, fetch_pubmed ve fetch_core PARALEL
    # başlar, birbirini beklemez. arxiv_pdf_parse SADECE fetch_arxiv'e,
    # europepmc_fulltext_parse SADECE fetch_pubmed'e, core_fulltext_fallback
    # SADECE fetch_core'a bağımlı (her biri kendi metadata adımının
    # raw_articles'a yazılmış olmasını bekler).
    # dbt TÜM kaynakların raw_articles'a yazılmış olmasını bekler - bu yüzden
    # run_dbt_models, dört "son adım" task'ının hepsini bekliyor (RSS en
    # hızlı biter, PDF/JATS/CORE-PDF parse'ları daha uzun sürer).
    fetch_arxiv >> arxiv_pdf_parse
    fetch_pubmed >> europepmc_fulltext_parse
    fetch_core >> core_fulltext_fallback
    [fetch_articles, arxiv_pdf_parse, europepmc_fulltext_parse, core_fulltext_fallback] >> run_dbt_models >> run_dbt_tests >> generate_embeddings