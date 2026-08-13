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
    from llama_index.vector_stores.postgres import PGVectorStore
    from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
    from llama_index.llms.google_genai import GoogleGenAI
    from llama_index.core.schema import TransformComponent
    from llama_index.core import Settings
    import time
    import psycopg2
    
    GEMINI_API_KEY = Variable.get("gemini_api_key")
    DATABRICKS_TOKEN = Variable.get("databricks_token")

    # --- Gemini modellerini LlamaIndex'e tanıt ---
    EMBED_MODEL_VERSION = "gemini-embedding-001"  # A1: metadata'ya da yazılacak

    Settings.embed_model = GoogleGenAIEmbedding(
        model_name=EMBED_MODEL_VERSION,
        api_key=GEMINI_API_KEY,
        embed_batch_size=20,  # RPM (100/dk) tüketimini azaltır, TPM'i değiştirmez
    )
    Settings.llm = GoogleGenAI(
        model="gemini-flash-latest",
        api_key=GEMINI_API_KEY,
    )
     # --- YENİ: chunk'lara sıra numarası ekleyen transform adımı ---
    class ChunkSirasiEkle(TransformComponent):
        def __call__(self, nodes, **kwargs):
            toplamlar = defaultdict(int)
            for node in nodes:
                toplamlar[node.ref_doc_id] += 1

            sayaclar = defaultdict(int)
            for node in nodes:
                ref_id = node.ref_doc_id
                node.metadata["chunk_index"] = sayaclar[ref_id]
                node.metadata["toplam_chunk"] = toplamlar[ref_id]
                sayaclar[ref_id] += 1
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
    """)
    makaleler = cursor.fetchall()
    cursor.close()
    connection.close()

    print(f"{len(makaleler)} makale bulundu.")

    # --- pgvector'da zaten embed edilmiş (link, content_hash) çiftlerini kontrol et ---
    # content_hash farkında kontrol: sadece "link daha önce görüldü mü" değil,
    # "bu link ŞU ANKİ içerikle (hash) mi embed edildi" sorusuna bakıyoruz.
    # Böylece bir makale abstract_only -> full_paper geçişi yaptığında (B2/B3),
    # ya da RSS makalesi yeniden çekilip içeriği güncellendiğinde (content_hash
    # değişir), eski (bayat) embedding'ler silinip yeni içerikle yeniden
    # embed edilir - "link zaten var" diye sessizce atlanmaz.
    pg_conn = psycopg2.connect(
        host="pgvector",
        port=5432,
        dbname="articles_vectordb",
        user="rag_user",
        password="rag_password",
    )
    pg_cursor = pg_conn.cursor()
    pg_cursor.execute("""
        SELECT DISTINCT metadata_->>'ref_doc_id', metadata_->>'content_hash'
        FROM data_article_embeddings
    """)
    islenmis_hash_haritasi = {row[0]: row[1] for row in pg_cursor.fetchall() if row[0]}
    pg_cursor.close()
    pg_conn.close()

    print(f"{len(islenmis_hash_haritasi)} makale (link, hash) daha önce embed edilmiş.")

    # --- Sadece YENİ veya İÇERİĞİ DEĞİŞMİŞ makaleleri filtrele ---
    yeni_makaleler = []
    guncellenecek_linkler = []  # içeriği değişmiş, eski embedding'i silinecek

    for m in makaleler:
        link = m[0]
        # makaleler tuple sırası: link, title, domain, source, published_ts,
        # full_text, source_type, doc_type, extra - full_text index 5
        guncel_hash = icerik_hash_hesapla(m[5])

        eski_hash = islenmis_hash_haritasi.get(link)
        if eski_hash is None:
            yeni_makaleler.append(m)  # hiç embed edilmemiş
        elif eski_hash != guncel_hash:
            yeni_makaleler.append(m)  # içerik değişmiş, yeniden embed edilecek
            guncellenecek_linkler.append(link)

    print(f"{len(yeni_makaleler)} makale işlenecek "
          f"({len(guncellenecek_linkler)} tanesi içerik güncellemesi).")

    if guncellenecek_linkler:
        pg_conn = psycopg2.connect(
            host="pgvector", port=5432, dbname="articles_vectordb",
            user="rag_user", password="rag_password",
        )
        pg_cursor = pg_conn.cursor()
        pg_cursor.execute(
            "DELETE FROM data_article_embeddings WHERE metadata_->>'ref_doc_id' = ANY(%s)",
            (guncellenecek_linkler,),
        )
        silinen = pg_cursor.rowcount
        pg_conn.commit()
        pg_cursor.close()
        pg_conn.close()
        print(f"  {silinen} eski (bayat) chunk silindi.")

    if not yeni_makaleler:
        print("İşlenecek yeni makale yok, çıkılıyor.")
        return

    vector_store = PGVectorStore.from_params(
        host="pgvector",
        port=5432,
        database="articles_vectordb",
        user="rag_user",
        password="rag_password",
        table_name="article_embeddings",
        embed_dim=3072,
    )
    storage_context = StorageContext.from_defaults(vector_store=vector_store)

    # --- B3: doc_type'a göre chunking policy ---
    # Araştırma bulgusu (Vecta Şub 2026, 50 akademik makale kıyaslaması):
    # 512-token recursive bölme %69 doğrulukla en iyi sonucu verdi, daha büyük
    # pencereler ("context cliff" ~2500 token'da kalite düşüyor) daha kötü
    # performans gösterdi. Bu yüzden full_paper için chunk_size'ı BÜYÜTMÜYORUZ,
    # news ile aynı ayarı kullanıyoruz - fark chunk sayısında değil, referans/
    # bibliyografya bölümünün embed öncesi kesilmiş olmasında (03_arxiv_pdf_parse.py,
    # referanslari_kes fonksiyonu).
    splitter = SentenceSplitter(chunk_size=1024, chunk_overlap=200)
    MAKALE_BASINA_MAX_CHUNK = 40  # RPD/top-k koruması için son güvenlik ağı

    def belge_tipine_gore_chunkla(document) -> list:
        doc_type = document.metadata.get("doc_type", "news")

        if doc_type == "abstract_only":
            # Abstract zaten kısa (~1500-2500 karakter) - bölmek anlamsız
            # parçalara yol açar, tek chunk olarak bırakılır.
            from llama_index.core.schema import TextNode
            return [TextNode(text=document.text, metadata=document.metadata)]

        # news ve full_paper AYNI splitter'ı kullanıyor (yukarıdaki not).
        nodes = splitter.get_nodes_from_documents([document])
        if len(nodes) > MAKALE_BASINA_MAX_CHUNK:
            print(f"    '{document.metadata.get('title', '')[:40]}...' -> "
                  f"{len(nodes)} chunk, {MAKALE_BASINA_MAX_CHUNK}'e kırpılıyor")
            nodes = nodes[:MAKALE_BASINA_MAX_CHUNK]
        return nodes

    # --- TPM (dakikalık token) bütçe takibi ---
    # Gemini Embedding 1: RPM 100, TPM 30.000, RPD 1.000. embed_batch_size
    # RPM'i korur ama TPM'i DEĞİŞTİRMEZ (araştırma: "batching TPM'i düşürmez,
    # sadece istek sayısını azaltır"). Bu yüzden gönderdiğimiz tahmini token
    # miktarını kendimiz takip edip, güvenli sınıra (%80 = 24.000) yaklaşınca
    # dakikalık pencerenin sıfırlanmasını bekliyoruz.
    TPM_GUVENLI_SINIR = 24000
    _pencere_baslangic = time.time()
    _pencere_token_sayaci = 0

    def token_tahmini(metin: str) -> int:
        return max(1, len(metin) // 4)  # kaba tahmin: ~4 karakter = 1 token

    def tpm_bekle_gerekirse(eklenecek_token: int):
        nonlocal _pencere_baslangic, _pencere_token_sayaci
        gecen_sure = time.time() - _pencere_baslangic
        if gecen_sure > 60:
            _pencere_baslangic = time.time()
            _pencere_token_sayaci = 0
            return
        if _pencere_token_sayaci + eklenecek_token > TPM_GUVENLI_SINIR:
            bekleme = max(0, 60 - gecen_sure) + 2
            print(f"    TPM güvenli sınıra yaklaşıldı, {bekleme:.0f}sn bekleniyor...")
            time.sleep(bekleme)
            _pencere_baslangic = time.time()
            _pencere_token_sayaci = 0

    def index_e_yaz_retry_ile(nodes, max_deneme: int = 3):
        for deneme in range(1, max_deneme + 1):
            try:
                VectorStoreIndex(nodes=nodes, storage_context=storage_context)
                return True
            except Exception as e:
                if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                    bekleme = 30 * deneme
                    print(f"    429 (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
                    time.sleep(bekleme)
                else:
                    print(f"    Beklenmeyen hata: {e}")
                    return False
        print(f"    {max_deneme} denemeden sonra vazgeçildi, bir sonraki DAG çalışmasında tekrar denenecek.")
        return False

    # --- B3 + TPM koruması: doc_type'a göre GRUP BOYUTU da değişiyor ---
    # full_paper tek başına ~40 chunk x ~1024 token = ~41K token'a çıkabilir,
    # TPM sınırının (30K) üstünde - bu yüzden full_paper TEK TEK işlenir.
    # news/abstract_only küçük (~2-5 chunk), 5'li grup halinde işlenmeye devam eder.
    full_paper_makaleler = [m for m in yeni_makaleler if m[7] == "full_paper"]  # index 7 = doc_type
    diger_makaleler = [m for m in yeni_makaleler if m[7] != "full_paper"]

    def grup_isle(makale_listesi, grup_boyutu):
        nonlocal _pencere_token_sayaci
        for i in range(0, len(makale_listesi), grup_boyutu):
            grup = makale_listesi[i:i+grup_boyutu]
            documents = []
            for (link, title, domain, source, published_ts, full_text,
                 source_type, doc_type, extra) in grup:
                documents.append(Document(
                    text=full_text,
                    metadata={
                        "link": link,
                        "title": title,
                        "domain": domain,
                        "source": source,
                        "published_at": str(published_ts),
                        "source_type": source_type,
                        "doc_type": doc_type,
                        "extra": extra,
                        "content_hash": icerik_hash_hesapla(full_text),
                        "embed_model_version": EMBED_MODEL_VERSION,
                    },
                    doc_id=link,
                ))

            tum_node_lar = []
            for doc in documents:
                tum_node_lar.extend(belge_tipine_gore_chunkla(doc))
            tum_node_lar = ChunkSirasiEkle()(tum_node_lar)

            tahmini_toplam_token = sum(token_tahmini(n.text) for n in tum_node_lar)
            tpm_bekle_gerekirse(tahmini_toplam_token)

            basarili = index_e_yaz_retry_ile(tum_node_lar)
            if basarili:
                _pencere_token_sayaci += tahmini_toplam_token
                print(f"  İşlendi: {len(grup)} makale, {len(tum_node_lar)} chunk, "
                      f"~{tahmini_toplam_token} token.")
            time.sleep(5)

    print(f"full_paper: {len(full_paper_makaleler)} makale (tek tek işlenecek)")
    grup_isle(full_paper_makaleler, grup_boyutu=1)

    print(f"news/abstract_only: {len(diger_makaleler)} makale (5'li grup)")
    grup_isle(diger_makaleler, grup_boyutu=5)

    print("Tüm yeni makaleler işlendi.")

with DAG(
    dag_id="fetch_articles_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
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
    fetch_arxiv >> arxiv_pdf_parse
    [fetch_articles, arxiv_pdf_parse] >> run_dbt_models >> run_dbt_tests >> generate_embeddings
