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
        embed_batch_size=1,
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

     # --- YENİ: pgvector'da zaten işlenmiş linkleri kontrol et ---
    pg_conn = psycopg2.connect(
        host="pgvector",
        port=5432,
        dbname="articles_vectordb",
        user="rag_user",
        password="rag_password",
    )
    pg_cursor = pg_conn.cursor()
    pg_cursor.execute("SELECT DISTINCT metadata_->>'ref_doc_id' FROM data_article_embeddings")
    islenmis_linkler = set(row[0] for row in pg_cursor.fetchall())
    pg_cursor.close()
    pg_conn.close()

    print(f"{len(islenmis_linkler)} makale zaten işlenmiş.")

    # --- Sadece YENİ makaleleri filtrele ---
    yeni_makaleler = [m for m in makaleler if m[0] not in islenmis_linkler]
    print(f"{len(yeni_makaleler)} yeni makale işlenecek.")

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
    splitter = SentenceSplitter(chunk_size=1024, chunk_overlap=200)

    grup_boyutu = 5
    for i in range(0, len(yeni_makaleler), grup_boyutu):
        grup = yeni_makaleler[i:i+grup_boyutu]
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
                    # --- A1: canonical document model alanları ---
                    "source_type": source_type,
                    "doc_type": doc_type,
                    "extra": extra,
                    "content_hash": icerik_hash_hesapla(full_text),
                    "embed_model_version": EMBED_MODEL_VERSION,
                },
                doc_id=link,
            ))
        try:
            VectorStoreIndex.from_documents(
                documents,
                storage_context=storage_context,
                transformations=[splitter, ChunkSirasiEkle()],   # ← sadece bu satır değişti
            )
            print(f"Grup {i//grup_boyutu + 1} işlendi ({len(grup)} makale).")
        except Exception as e:
            print(f"Grup {i//grup_boyutu + 1} hata verdi: {e}")
        time.sleep(20)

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

    fetch_articles >> run_dbt_models >> run_dbt_tests >> generate_embeddings