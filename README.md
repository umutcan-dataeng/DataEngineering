# ArticlesPipeline

Makale toplama, dönüştürme, embedding ve RAG (soru-cevap) uçtan uca veri mühendisliği projesi.

Makaleler Databricks'te toplanır → dbt ile modellenir → Gemini embedding'leri `pgvector`'a yazılır → FastAPI + HTML tabanlı bir sohbet arayüzünden (RAG) sorgulanır. Airflow tüm akışı orkestre eder, haftalık özet e-postası gönderir ve Power BI panosu raporlar.

---

## Mimari

```
                          ┌──────────────────────────────────────────────┐
                          │                  AIRFLOW                       │
                          │  (docker-compose, CeleryExecutor)              │
                          └──────────────────────────────────────────────┘
                                            │ orkestrasyon
        ┌───────────────────────────────────┼────────────────────────────────┐
        ▼                                    ▼                                 ▼
  fetch_articles_pipeline (@daily)   weekly_report_pipeline (@weekly)   diğer DAG'ler
        │                                    │                          (kitap_scraper,
        │ 1) Databricks job                  │  Databricks'ten haftalık    databricks_delivery)
        │    (raw_articles doldur)           │  özet → Excel → Gmail
        ▼                                    ▼
  raw_articles (Databricks)          umutcanokumus23@gmail.com
        │
        │ 2) dbt run (stg_articles, daily_article_counts)
        ▼
  daily_article_counts ───────────────► Power BI (article_pipeline_dashboard.pbix)
        │
        │ 3) embed_ve_kaydet (LlamaIndex + Gemini embedding)
        ▼
  pgvector  (articles_vectordb / article_embeddings, embed_dim=3072)
        │
        │ RAG sorgusu
        ▼
  rag_webapp  (FastAPI /sor  +  frontend/index.html)  ◄── Gemini flash ile cevap üretimi
```

---

## Dizin Yapısı

```
ArticlesPipeline/
├── airflow-docker/                  # Airflow orkestrasyon katmanı
│   ├── docker-compose.yaml          # Airflow (Celery+Redis+Postgres), pgvector, rag-backend servisleri
│   ├── config/airflow.cfg
│   └── dags/
│       ├── fetch_articles_dagProject.py   # ANA PIPELINE: fetch → dbt → embed
│       ├── weekly_report_dag-py           # Haftalık Excel raporu + Gmail
│       ├── test_sorgu.py                  # RAG'i terminalden test eden script (DAG değil)
│       ├── databricks_pipeline_dag.py     # Tekil Databricks delivery job tetikleyici
│       ├── kitap_scraper_dag.py           # Deneme: books.toscrape.com scraper
│       └── ilk_dag.py                     # İlk deneme DAG'i
│
├── dbt_local_project/               # dbt dönüşüm katmanı (hedef: Databricks)
│   ├── dbt_project.yml              # proje adı: olist_analytics
│   ├── dbt_profile/profiles.yml     # Databricks bağlantısı (GITIGNORE'da)
│   └── models/
│       ├── Articles/               # ── AKTİF KULLANILAN MODELLER ──
│       │   ├── stg_articles.sql            # raw_articles staging (view)
│       │   ├── daily_article_counts.sql    # günlük domain/source bazında sayım (table)
│       │   ├── _articles_sources.yml       # workspace.default.raw_articles kaynağı
│       │   └── _articles_schema.yml        # unique/not_null testleri
│       ├── staging/ & marts/       # Olist (e-ticaret) örnek modelleri — bu projeyle ilgisiz, eski
│       └── example/
│
├── rag_webapp/                      # RAG soru-cevap uygulaması
│   ├── backend/
│   │   ├── main.py                 # FastAPI: POST /sor, GET /health
│   │   ├── requirements.txt
│   │   ├── Dockerfile              # uvicorn, port 8001
│   │   └── .env                    # GEMINI_API_KEY (GITIGNORE'da)
│   └── frontend/
│       └── index.html             # "Makale Araştırma Asistanı" sohbet arayüzü
│
├── article_pipeline_dashboard.pbix  # Power BI panosu
└── .gitignore
```

---

## Bileşenler

### 1. Airflow — `airflow-docker/`

`docker-compose.yaml` üç ana grup servisi ayağa kaldırır:

| Servis | Açıklama | Port |
|---|---|---|
| `airflow-*` | apiserver, scheduler, worker, triggerer, dag-processor (CeleryExecutor) | 8080 (UI) |
| `postgres` / `redis` | Airflow metadata DB ve Celery broker | — |
| `pgvector` | RAG için vektör veritabanı (`articles_vectordb`) | 5433→5432 |
| `rag-backend` | FastAPI RAG servisi | 8001 |

> Ek Python bağımlılıkları `_PIP_ADDITIONAL_REQUIREMENTS` ile konteyner başlangıcında kuruluyor (dbt, databricks, llama-index, google-genai, psycopg2). dbt projesi `../dbt_local_project` olarak `/opt/airflow/dbt_project`'e mount edilir.

**Ana pipeline — `fetch_articles_pipeline` (`fetch_articles_dagProject.py`, @daily):**
1. `fetch_articles` — Databricks job'ını çalıştırır (job_id `998396375289778`), `raw_articles` tablosunu doldurur.
2. `run_dbt_models` — `dbt run --select stg_articles daily_article_counts`.
3. `embed_ve_kaydet` — Databricks'ten `full_text` dolu makaleleri çeker, pgvector'da **zaten işlenmiş linkleri atlar**, yeni makaleleri LlamaIndex + Gemini ile embed edip (`gemini-embedding-001`, 3072 boyut) `article_embeddings` tablosuna yazar.

**Haftalık rapor — `weekly_report_pipeline` (@weekly):** `daily_article_counts`'tan son 7 günü çeker, Excel üretir, Gmail SMTP ile gönderir.

Airflow `Variable`'ları kullanılıyor: `gemini_api_key`, `databricks_token`, `gmail_app_password`. Ayrıca `databricks_default` connection'ı gerekli.

### 2. dbt — `dbt_local_project/`

Databricks (`workspace.default`) üzerinde çalışır. **Aktif modeller `models/Articles/` altında:**
- `stg_articles` (view) — `raw_articles`'tan temizlenmiş alanlar.
- `daily_article_counts` (table) — domain/source/gün bazında makale sayısı; Power BI ve haftalık rapor bunu kullanır.

> `models/staging`, `models/marts`, `models/example` klasörleri eski **Olist** örneğinden kalmadır, bu pipeline ile ilgisi yoktur.

### 3. RAG Web Uygulaması — `rag_webapp/`

- **Backend (`main.py`):** FastAPI. `POST /sor` → pgvector'dan `similarity_top_k=5` retrieval, benzerlik skoru `0.5` eşiğinin altındaysa "yeterli bilgi bulunamadı" döner; aksi halde Gemini flash ile **yalnızca bağlamdan** cevap üretir ve kaynak link/başlıklarını döndürür.
- **Frontend (`index.html`):** Bağımsız, tek dosyalık sohbet arayüzü. `http://localhost:8001/sor`'a istek atar, cevabı markdown olarak render eder.

---

## Çalıştırma

```bash
# 1. Airflow + pgvector + rag-backend'i ayağa kaldır
cd airflow-docker
docker compose up -d          # UI: http://localhost:8080 (airflow / airflow)

# 2. Airflow'da Variable'ları ve databricks_default connection'ını tanımla
#    Variables: gemini_api_key, databricks_token, gmail_app_password

# 3. RAG arayüzünü aç
#    rag_webapp/frontend/index.html'i tarayıcıda aç (backend zaten 8001'de)
```

Gerekli ortam dosyaları (git'e girmez):
- `airflow-docker/.env` — `FERNET_KEY` vb.
- `rag_webapp/backend/.env` — `GEMINI_API_KEY`
- `dbt_local_project/dbt_profile/profiles.yml` — Databricks host/token

---

## Nerede Kaldım? (durum notları)

**Çalışan / tamamlanan:**
- ✅ Uçtan uca ana pipeline kurulu: Databricks → dbt → embedding → pgvector.
- ✅ RAG backend + frontend çalışır durumda, kaynak gösterimi ve skor eşiği var.
- ✅ Haftalık e-posta raporu DAG'i hazır.
- ✅ Idempotent embedding (işlenmiş linkler atlanıyor).
- ✅ Power BI panosu (`article_pipeline_dashboard.pbix`) mevcut.

**Açık uçlar / temizlik gerekenler:**
- 🔻 **GÜVENLİK — acil:** `airflow-docker/dags/test_sorgu.py` ve `Yeni Text Document.txt` içinde **açık (hardcoded) Gemini API anahtarı ve Databricks token'ı** var. Bu iki dosya git'e eklenmemiş (untracked) ama commit edilmeden temizlenmeli; token/anahtarlar rotate edilmeli. `daily_article_counts.sql`/profiles.yml token'ı da öyle.
- 🔻 `Yeni Text Document.txt` aslında eski bir embedding DAG'inin (`generate_embeddings_pipeline`, psycopg2 ile ham `article_embeddings`) yedeği — bu yaklaşım artık `fetch_articles_dagProject.py` içindeki LlamaIndex versiyonuyla değiştirilmiş. Silinebilir/arşivlenebilir.
- 🔻 İki farklı `article_embeddings` şeması dolaşımda: eski DAG ham kolonlar (`article_link`, `chunk_text`, `embedding`) kullanıyor; yeni LlamaIndex akışı `data_article_embeddings` / `metadata_` yapısını kullanıyor. Tek şemada birleştirilmeli.
- 🔻 dbt tarafındaki eski **Olist** modelleri (`staging`, `marts`, `example`) bu projeyle ilgisiz — kaldırılabilir.
- 🔻 Deneme DAG'leri (`ilk_dag.py`, `kitap_scraper_dag.py`, `databricks_pipeline_dag.py`) prod akışının parçası değil.
- 🔻 Frontend `API_URL` sabit `localhost:8001` — deploy'da parametrikleştirilmeli; `rag-backend` konteyneri `pgvector`'a bağlanıyor ama compose'da `depends_on` dışında ağ garantisi/health-check yok.

---

## Teknoloji Yığını

Apache Airflow 3.3 · Databricks (SQL Warehouse) · dbt (dbt-databricks) · PostgreSQL + pgvector · LlamaIndex · Google Gemini (`gemini-embedding-001`, `gemini-flash-latest`) · FastAPI · Docker Compose · Power BI
