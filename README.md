# ArticlesPipeline

Makale toplama → dönüştürme → embedding → RAG (soru-cevap) uçtan uca veri mühendisliği projesi.

Makaleler Databricks'te toplanır, dbt ile modellenir, Gemini embedding'leri `pgvector`'a yazılır ve FastAPI tabanlı bir **agent** (tool-calling) üzerinden sorgulanır. Sohbetler kalıcı olarak saklanır. Airflow akışı orkestre eder, haftalık özet e-postası atar; Power BI panosu raporlar.

---

## Mimari

```
Airflow (docker-compose, CeleryExecutor)
│
├─ fetch_articles_pipeline (@daily)
│    1) fetch_articles       → Databricks job → workspace.default.raw_articles
│    2) run_dbt_models       → stg_articles, daily_article_counts
│    3) run_dbt_tests        → kalite kapısı (unique/not_null)
│    4) embed_ve_kaydet      → LlamaIndex + Gemini → pgvector
│    ↳ on_failure_callback: Gmail ile hata bildirimi
│
└─ weekly_report_pipeline (@weekly)
     daily_article_counts → Excel → Gmail

daily_article_counts ──► Power BI (article_pipeline_dashboard.pbix)
pgvector (articles_vectordb) ──► rag_webapp
   ├─ data_article_embeddings   # chunk + vektör (LlamaIndex yönetir)
   ├─ conversations / messages  # kalıcı sohbet geçmişi
   └─ genel_cache               # özet cache'i
```

---

## Dizin Yapısı

```
ArticlesPipeline/
├── airflow-docker/
│   ├── docker-compose.yaml      # airflow + postgres + redis + pgvector + rag-backend
│   ├── config/airflow.cfg
│   ├── pgvector-init/init.sql   # genel_cache, conversations, messages tabloları
│   └── dags/
│       ├── fetch_articles_dagProject.py   # ANA PIPELINE
│       └── weekly_report_dag.py           # Haftalık Excel raporu + Gmail
│
├── dbt_local_project/           # dbt (hedef: Databricks)
│   ├── dbt_project.yml
│   ├── dbt_profile/profiles.yml # Databricks bağlantısı (gitignore)
│   └── models/Articles/
│       ├── stg_articles.sql             # raw_articles staging, link bazında dedup
│       ├── daily_article_counts.sql     # domain/source/gün bazında sayım
│       ├── _articles_sources.yml
│       └── _articles_schema.yml         # unique / not_null testleri
│
├── rag_webapp/
│   ├── backend/  main.py (FastAPI + agent), tools.py (tool'lar), Dockerfile
│   └── frontend/ index.html (sohbet arayüzü)
│
└── article_pipeline_dashboard.pbix
```

---

## Bileşenler

### Airflow

| Servis | Açıklama | Port |
|---|---|---|
| `airflow-*` | apiserver, scheduler, worker, triggerer, dag-processor | 8080 |
| `postgres` / `redis` | metadata DB + Celery broker | — |
| `pgvector` | RAG vektör DB + sohbet geçmişi (`articles_vectordb`) | 5433→5432 |
| `rag-backend` | FastAPI RAG servisi | 8001 |

Ek bağımlılıklar `_PIP_ADDITIONAL_REQUIREMENTS` ile konteyner başlangıcında kurulur; dbt projesi `/opt/airflow/dbt_project`'e mount edilir.

**`embed_ve_kaydet`:** Databricks'ten `full_text` dolu makaleleri çeker, pgvector'da işlenmiş linkleri atlar (idempotent), kalanları `SentenceSplitter` (1024/200) ile chunk'layıp `gemini-embedding-001` (3072 boyut) ile embed eder. Her chunk'a `chunk_index` / `toplam_chunk` metadata'sı eklenir.

Gerekli Airflow **Variable**'ları: `gemini_api_key`, `databricks_token`, `gmail_app_password`. Gerekli **connection**: `databricks_default`.

### dbt

Databricks `workspace.default` üzerinde çalışır:
- `stg_articles` — `raw_articles`'tan temizlenmiş, `link` bazında tekilleştirilmiş kayıtlar.
- `daily_article_counts` — domain/source/gün bazında sayım; Power BI ve haftalık rapor bunu kullanır.

Testler pipeline'da ayrı bir task olarak çalışır; başarısız olursa embedding adımı tetiklenmez.

### RAG Web Uygulaması

**Backend (`main.py`)** — LlamaIndex `FunctionAgent`. Model seçimini agent yapar, `tools.py`'daki tool'lardan birini/birkaçını çağırır:

| Tool | İş |
|---|---|
| `makale_ara` | Anlam bazlı arama (`similarity_top_k=8`, skor eşiği 0.5) |
| `makaleleri_listele` | Kronolojik listeleme; tarih / domain / source filtreleri |
| `makale_sayisi` | Kriterlere uyan makale sayısı |
| `makaleleri_ozetle` | Hiyerarşik özet (chunk → makale); sonuçlar `genel_cache`'te saklanır |

Cevapla birlikte hangi tool'ların çalıştığı da (`kullanilan_toollar`) döner ve arayüzde rozet olarak gösterilir.

**Endpoint'ler**

| Endpoint | İş |
|---|---|
| `POST /sor` | `{soru, gecmis, conversation_id?, kullanici_talimati?}` → `{cevap, kaynaklar, kullanilan_toollar}` |
| `POST /sohbet` | Yeni sohbet açar, `conversation_id` döner |
| `GET /sohbetler` | Sohbet listesi (başlık = ilk kullanıcı mesajı) |
| `GET /sohbet/{id}` | Bir sohbetin mesajları |
| `POST /admin/giris` · `/admin/cikis` · `GET /admin/panel` | `ADMIN_PASSWORD` ile bearer token (24 saat) |

**Kalıcılık:** `conversation_id` verilirse her soru ve cevap (kaynaklarıyla birlikte) `messages` tablosuna yazılır; sohbet arayüzü yeniden açıldığında geçmiş geri yüklenir.

**`doğrula`:** Soru olarak `doğrula` gönderilirse son cevabın kaynaklara sadakati LLM ile denetlenir.

**`kullanici_talimati`:** Kullanıcının üslup/format tercihi sistem prompt'una eklenir; çekirdek grounding kurallarını geçersiz kılamayacağı prompt'ta açıkça belirtilir.

**Frontend (`index.html`)** — tek dosyalık sohbet arayüzü: sol tarafta sohbet listesi ve "+ Yeni Sohbet", markdown render, kaynak linkleri, doğrula butonu, admin girişi ve talimat modal'ı. Tercihler `localStorage`'da tutulur.

---

## Çalıştırma

```bash
cd airflow-docker
docker compose up -d          # Airflow UI: http://localhost:8080 (airflow / airflow)

# Airflow'da Variable'ları ve databricks_default connection'ını tanımla
# Ardından rag_webapp/frontend/index.html'i tarayıcıda aç (backend 8001'de)
```

`pgvector-init/init.sql` yalnızca **boş** bir `pgvector-data` volume'ünde çalışır (Postgres'in
`docker-entrypoint-initdb.d` davranışı). Volume zaten doluysa tabloları elle oluştur:

```bash
docker compose exec -T pgvector psql -U rag_user -d articles_vectordb < pgvector-init/init.sql
```

Git'e girmeyen dosyalar:
- `airflow-docker/.env` — `FERNET_KEY`
- `rag_webapp/backend/.env` — `GEMINI_API_KEY`, `ADMIN_PASSWORD`
- `dbt_local_project/dbt_profile/profiles.yml` — Databricks host/token

---

## Teknoloji Yığını

Apache Airflow 3.3 · Databricks (SQL Warehouse) · dbt-databricks · PostgreSQL + pgvector · LlamaIndex · Google Gemini · FastAPI · Docker Compose · Power BI
