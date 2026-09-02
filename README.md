# ArticlesPipeline

Makale toplama → dönüştürme → embedding → RAG (soru-cevap) uçtan uca veri mühendisliği projesi.

İçerik iki ayrı kanaldan toplanır — **RSS + scraping** (haber siteleri) ve **arXiv API + PDF parse** (akademik makaleler) — Databricks'te `raw_articles`'a yazılır, dbt ile modellenir, Gemini embedding'leri `pgvector`'a yazılır ve FastAPI tabanlı bir **agent** (tool-calling) üzerinden sorgulanır. Retrieval kalitesi elle etiketlenmiş **golden set**'lerle ölçülür; retrieval eşiği, **hibrit arama** (dense + BM25/RRF) ve **cross-encoder reranking** domain bazında kalibre edilir. Uygulama **çok kullanıcılıdır**: e-posta+şifre ya da Google ile giriş yapılır, oturum httpOnly cookie ile taşınır, her kullanıcı yalnızca kendi sohbetlerini görür ve kendi günlük soru kotasına sahiptir. Kullanıcı arayüzden bir **domain** seçebilir; seçim retrieval'a kod seviyesinde zorlanır, seçilmezse agent domain'i kendisi seçer. Sohbetler kalıcı olarak saklanır, cevaplar token bazında stream edilir, kullanıcı geri bildirimi ve sistem kullanımı ayarlar panelinin admin sekmelerinden izlenir. Airflow akışı orkestre eder, haftalık özet e-postası atar; Power BI panosu raporlar.

**Faz durumu:** A (ölçüm altyapısı) · B (kaynak sözleşmesi + ikinci domain) · C (retrieval kalitesi: hibrit arama, reranking, sorgu ayrıştırma) · D (çok-domain UX + kullanıcı hesapları) · C-revize (eşik kalibrasyonu, eval set genişlemesi, faithfulness ölçümü — C-R1/C-R2/C-R3) · **C-test** (teknik borç temizliği + 7 kategorilik retrieval test kampanyası) **tamamlandı**. Sıradaki faz: **G0–G6 (ürünleşme tasarımı)**. C-revize'den C-R4 (citation-level grounding) ve C-R5 (chunk/embedding re-tuning) açık kalmaya devam ediyor. Özet raporlar: **`FAZ_C_REVIZE_OZET.md`** · **`FAZ_C_TEST_OZET.md`**, sıra notu: `Continue.md`.

---

## Mimari

```
Airflow (docker-compose, CeleryExecutor)
│
├─ fetch_articles_pipeline (@daily)
│    fetch_articles ─┐            (Databricks job — RSS + scrape)
│    fetch_arxiv ──► arxiv_pdf_parse ─┐   (Databricks job'ları — arXiv API, PDF→metin)
│                                     ▼
│                          run_dbt_models     → stg_articles, daily_article_counts
│                          run_dbt_tests      → kalite kapısı (unique/not_null/accepted_values)
│                          embed_ve_kaydet    → LlamaIndex + Gemini → pgvector
│    ↳ on_failure_callback: Gmail ile hata bildirimi
│
└─ weekly_report_pipeline (@weekly)
     daily_article_counts → Excel → Gmail (haftalık + tüm zamanlar toplamı)

Databricks Volume: /Volumes/workspace/default/config_domain/domains.yml
   ▲ ayarlar panelinin "Domains" sekmesinden düzenlenir (admin, Files API) ─── rag-backend
   ▲ hem ingestion notebook'ları hem backend (domain eşikleri) bu tek dosyayı okur

daily_article_counts ──► Power BI (article_pipeline_dashboard.pbix)

pgvector (articles_vectordb) ──► rag_webapp
   ├─ data_article_embeddings   # chunk + vektör (LlamaIndex yönetir)
   │    └─ text_search tsvector (GENERATED ALWAYS ... STORED) + GIN index
   │       ↳ C1 hybrid search: dense (pgvector) + BM25 (tsvector) → RRF (k=60)
   │       ↳ C2 reranking: bge-reranker-v2-m3 (cross-encoder, CPU, imaja gömülü)
   ├─ conversations / messages  # kalıcı sohbet geçmişi, kaynaklar, araçlar, geri bildirim
   │    └─ conversations.user_id → kullanicilar(id)   # D3: sohbetler kullanıcıya ait
   ├─ genel_cache               # özet cache'i
   ├─ gunluk_kullanim           # webapp'in GLOBAL günlük istek + token sayacı
   ├─ gemini_kota_kullanim      # embed DAG'ının günlük RPD sayacı (Pasifik günü)
   ├─ istek_loglari             # anlık RPM hesabı
   ├─ sistem_ayarlari           # isim, tema (eski admin akışının kalıntısı — okuyan kod C-test'te silindi)
   ├─ admin_giris_loglari       # eski Bearer admin akışının giriş geçmişi (tablo duruyor, okuyan kod yok)
   │
   └─ D3 — kullanıcı hesapları
        ├─ kullanicilar               # e-posta, bcrypt hash, google_sub, is_admin, aktif, profil
        ├─ kullanici_oturumlari       # oturum token'ları (RAM değil DB — restart'ta düşmesin)
        ├─ eposta_dogrulama_token     # 24 saatlik doğrulama linki
        ├─ sifre_sifirlama_token      # 1 saatlik sıfırlama linki
        ├─ kullanici_gunluk_kullanim  # KULLANICI BAŞINA günlük soru kotası
        ├─ giris_deneme_loglari       # IP bazlı giriş/kayıt rate limiting
        └─ kullanici_giris_gecmisi    # kullanıcının kendi giriş takibi (IP/cihaz)

Dış servisler (rag-backend → dışarı)
   ├─ Google OAuth 2.0   # "Google ile devam et" (openid email profile)
   └─ Brevo REST API     # e-posta doğrulama + şifre sıfırlama linkleri
```

**Veri sözleşmesi:** `raw_articles` her kaydı `source_type` (`rss_scrape` / `arxiv_api` / `pubmed_api`) ve `doc_type` (`news` / `abstract_only` / `full_paper`) ile etiketler; kaynağa özel alanlar (örn. arXiv `pdf_url`, yazarlar) JSON olarak `extra` sütununda taşınır. Bu iki alan, aşağıdaki her katmanda dallanma noktasıdır — dbt testleri, chunking politikası ve embed gruplama stratejisi bunlara bakar.

---

## Dizin Yapısı

```
ArticlesPipeline/
├── airflow-docker/
│   ├── docker-compose.yaml      # airflow + postgres + redis + pgvector + rag-backend
│   ├── .env.example             # FERNET_KEY vb. için şablon
│   ├── config/airflow.cfg
│   ├── pgvector-init/init.sql   # ilk kurulum şeması (boş volume'de çalışır)
│   └── dags/
│       ├── fetch_articles_dagProject.py   # ANA PIPELINE
│       ├── weekly_report_dag.py           # Haftalık Excel raporu + Gmail
│       └── backfill_metadata_a1_dag.py    # TEK SEFERLİK dolgu scripti (DAG değil)
│
├── databricks_notebooks/        # Databricks job'larının kaynak kodu (referans kopya)
│   ├── 01_fetch_articles.py     # RSS + BeautifulSoup scrape  → raw_articles
│   ├── 02_fetch_arxiv.py        # arXiv Atom API (metadata)   → raw_articles
│   └── 03_arxiv_pdf_parse.py    # pdfplumber ile PDF → full_text (referanslar kesilir)
│
├── dbt_local_project/           # dbt (hedef: Databricks)
│   ├── dbt_project.yml
│   ├── dbt_profile/profiles.yml # Databricks bağlantısı (gitignore)
│   └── models/Articles/
│       ├── stg_articles.sql             # raw_articles staging, link bazında dedup + content_hash
│       ├── daily_article_counts.sql     # domain/source/gün bazında sayım
│       ├── _articles_sources.yml
│       └── _articles_schema.yml         # unique / not_null / accepted_values testleri
│
├── rag_webapp/
│   ├── backend/              # Faz F2 sonrası PAKET yapısı (bkz. "Backend modül yapısı")
│   │   ├── main.py           # SADECE FastAPI app kurulumu + router bağlama (46 satır)
│   │   ├── core/             # ortak altyapı — hiçbir domain'e ait değil
│   │   │   ├── config.py         # TÜM ortam değişkenleri tek noktada
│   │   │   ├── db.py             # pgvector bağlantısı + SEMA_SQL + migrasyonlar
│   │   │   ├── cache.py          # genel_cache okuma/yazma + admin cache işlemleri
│   │   │   ├── llm.py            # Gemini Settings kurulumu + eşzamanlılık semaforu
│   │   │   ├── vector.py         # PGVectorStore + VectorStoreIndex
│   │   │   ├── state.py          # istek başına contextvars (aktif sohbet/domain/kullanıcı)
│   │   │   ├── usage.py          # günlük Gemini kotası + kullanıcı kotası
│   │   │   ├── domains.py        # domains.yml okuma + eşik/hibrit/rerank cache'leri
│   │   │   ├── domain_schema.py  # domains.yml pydantic şeması (kaydetme anında doğrulama)
│   │   │   └── email.py          # Brevo ile e-posta gönderimi
│   │   ├── auth/             # kayıt / giriş / oturum / Google OAuth / şifre sıfırlama
│   │   │   ├── schemas.py · service.py · router.py
│   │   ├── chat/             # sohbet, agent, /sor, /sor-stream
│   │   │   ├── schemas.py · retrieval.py · service.py · tools.py · router.py
│   │   ├── documents/        # PDF yükleme + belge analizi
│   │   │   ├── service.py · router.py
│   │   ├── images/           # makale içi görsel çıkarma/analiz (router'ı yok)
│   │   │   └── service.py
│   │   ├── admin/            # admin paneli endpoint'leri
│   │   │   ├── schemas.py · service.py · router.py
│   │   ├── domain_example.yml# domains.yml referans örneği (production'a bağlı değil)
│   │   ├── golden_eval/      # retrieval kalite ölçümü (golden set, metrikler, eşik sweep)
│   │   │   ├── golden_set.jsonl              # 109 elle etiketli soru, ai_tech (dondurulmuş)
│   │   │   ├── golden_set_engineering.jsonl  # 40 elle etiketli soru, engineering (dondurulmuş)
│   │   │   ├── metrics.py              # MRR / recall / precision / hit / nDCG — saf fonksiyonlar
│   │   │   ├── retriever_runner.py     # golden set'i gerçek pgvector index'inde koşturur
│   │   │   ├── run_eval.py             # CLI: rapor + baseline yaz/karşılaştır/gate
│   │   │   ├── esik_sweep.py           # eşik adaylarını tek retrieval ile karşılaştırır
│   │   │   ├── soru_uret.py            # golden set TASLAĞI üretir (elle gözden geçirilir)
│   │   │   ├── kontaminasyon_analizi.py# domain filtresizken kaç sonuç yanlış domain'den geliyor
│   │   │   └── baselines/              # dondurulmuş metrik anlık görüntüleri
│   │   ├── requirements.txt  # + sentence-transformers (C2 reranker)
│   │   ├── Dockerfile        # CPU-only torch + build-time reranker indirmesi (HF_HOME)
│   │   ├── pytest.ini
│   │   ├── .env.example
│   │   ├── tests/            # pytest (73 test toplanıyor, 72 geçiyor / 1 skip — C-test'te D3'e uyarlandı)
│   │   └── OLU_KOD_ENVANTERI.md  # F2 sonrası ölü kod taraması (analiz; kod değiştirilmedi)
│   ├── frontend/index.html   # tek dosyalık arayüz: auth ekranı + sohbet + ayarlar paneli
│   └── OLU_KOD_ENVANTERI.md  # D3 sonrası tarama — frontend bulguları hâlâ geçerli
│
├── setup.sh / setup.ps1      # .env kopyalama + FERNET_KEY üretimi + compose up
├── article_pipeline_dashboard.pbix
│
└── (not defteri / analiz dosyaları — kod değil)
    ├── Continue.md               # oturumlar arası "nerede kaldım" el notu (karar ve sıra)
    ├── BULGULAR.md               # kod okuma sırasında çıkan bulgular / teknik borç listesi
    ├── KONFIGURASYON-ANALIZI.md  # sistemin config-driven'lık seviyesinin kod referanslı analizi
    ├── GEREKSIZ_DOSYALAR.md      # depoda yeri olmayan/şüpheli dosya envanteri (analiz; silinmedi)
    ├── FAZ_C_REVIZE_OZET.md      # Faz C-revize özet raporu (eşik kalibrasyonu, eval set, faithfulness, HyDE)
    └── FAZ_C_TEST_OZET.md        # Faz C-test özet raporu (teknik borç temizliği + retrieval test kampanyası)
```

### Backend modül yapısı (Faz F2)

Backend, tek dosyalık `main.py` (1227 satır) + `tools.py` (2601 satır) + `config.py` +
`domain_schema.py` yapısından **domain bazlı paketlere** ayrıldı. Kökteki eski
`tools.py`, `config.py` ve `domain_schema.py` **silindi** — artık hiçbir şey onlara
bağımlı değil. Her paketin sorumluluğu:

| Paket | Sorumluluk |
|---|---|
| `main.py` | Yalnızca FastAPI app'ini kurar, CORS middleware'ini ekler, `startup` event'inde migrasyonları ve domain eşiklerini çalıştırır ve dört router'ı bağlar. İş mantığı içermez. |
| `core/` | Hiçbir domain'e ait olmayan ortak altyapı: ortam değişkenleri (`config`), veritabanı bağlantısı ve şema migrasyonları (`db`), `genel_cache` (`cache`), Gemini `Settings` kurulumu (`llm`), pgvector index'i (`vector`), istek başına `contextvars` durumu (`state`), kota sayaçları (`usage`), `domains.yml` okuma/doğrulama (`domains` + `domain_schema`) ve e-posta gönderimi (`email`). |
| `auth/` | Kimlik ve hesap: kayıt, giriş, oturum (cookie), Google OAuth, e-posta doğrulama, şifre sıfırlama. `kullanici_dogrula` / `admin_kullanici_dogrula` bağımlılıkları buradan gelir ve diğer tüm router'lar bunları kullanır. |
| `chat/` | Sohbet ve soru-cevap: retrieval katmanı (`retrieval` — `makale_ara` / `makaleleri_listele` / `makale_sayisi`, hibrit + rerank), sohbet/mesaj kalıcılığı ve agent kurulumu (`service` → `agent_olustur`), agent tool tanımları (`tools`), `/sor` ve `/sor-stream` (`router`). |
| `documents/` | Kullanıcının yüklediği PDF'ler: metin çıkarma, konu analizi, kişisel belgeyi embed etme, belgeyi literatürle karşılaştırma ve belge içinde arama. |
| `images/` | Makale içi görsel çıkarma (arXiv PDF / PubMed PMC) ve görsel analizi. Kendi endpoint'i yoktur; yalnızca `chat/tools.py` üzerinden agent tool'u olarak sunulur. |
| `admin/` | Admin paneli endpoint'leri: cache yönetimi, `domains.yml` düzenleme, geri bildirim listesi, kullanıcı yönetimi, kullanım istatistikleri. |

Bağımlılık yönü tek yönlüdür: `core/` hiçbir domain paketini import etmez; domain
paketleri `core/`'u ve gerektiğinde birbirini (`chat` ↔ `documents`/`images`) kullanır.
`golden_eval/` production kodunu import eder ama tersi geçerli değildir.

> ⚠ Modülerleştirme **davranışı bozmama** kuralıyla yapıldığı için, D3 taramasında
> ölü olduğu tespit edilen kod (eski Bearer admin akışı) silinmedi, olduğu gibi
> `admin/` paketine taşındı. Güncel envanter:
> `rag_webapp/backend/OLU_KOD_ENVANTERI.md`.

---

## Bileşenler

### Airflow

| Servis | Açıklama | Port |
|---|---|---|
| `airflow-*` | apiserver, scheduler, worker, triggerer, dag-processor | 8080 |
| `airflow-init` | ilk açılışta DB migrate + admin kullanıcı oluşturma | — |
| `postgres` / `redis` | metadata DB + Celery broker | — |
| `pgvector` | RAG vektör DB + sohbet geçmişi (`articles_vectordb`) | 5433→5432 |
| `rag-backend` | FastAPI RAG servisi | 8001 |
| `flower` | Celery izleme (`--profile flower` ile) | 5555 |
| `airflow-cli` | tek seferlik CLI komutları (`--profile debug` ile) | — |

Tüm ana servislerde `healthcheck` tanımlı: `pgvector` için `pg_isready`, `rag-backend` için `GET /health`, Airflow servisleri için `airflow jobs check` / apiserver health endpoint'i. `rag-backend`, `pgvector` sağlıklı olmadan başlamaz (`depends_on: condition: service_healthy`).

Ek bağımlılıklar `_PIP_ADDITIONAL_REQUIREMENTS` ile konteyner başlangıcında kurulur; dbt projesi `/opt/airflow/dbt_project`'e mount edilir.

**DAG bağımlılıkları:** `fetch_articles` (RSS) ve `fetch_arxiv` **paralel** başlar. `arxiv_pdf_parse` yalnızca `fetch_arxiv`'e bağlıdır (PDF'i işlemek için önce arXiv metadata'sının `raw_articles`'da olması gerekir). dbt hem RSS hem arXiv verisini beklediği için `run_dbt_models`, `fetch_articles` **ve** `arxiv_pdf_parse`'ın ikisini birden bekler.

### Databricks Job'ları (`databricks_notebooks/`)

| Notebook | Task | İş |
|---|---|---|
| `01_fetch_articles.py` | `fetch_articles` | `domains.yml`'deki `rss_scrape` kaynaklarını feedparser ile okur, gövdeyi BeautifulSoup ile scrape eder → `raw_articles` (`source_type='rss_scrape'`, `doc_type='news'`) |
| `02_fetch_arxiv.py` | `fetch_arxiv` | `arxiv_api` kaynakları için arXiv Atom API'den metadata çeker. arXiv'in nezaket kuralına (istekler arası ≥3sn) uyar, 429'a karşı üstel geri çekilme uygular; `pdf_url` ve yazarlar `extra` JSON'una yazılır (`doc_type='abstract_only'`) |
| `03_arxiv_pdf_parse.py` | `arxiv_pdf_parse` | `extra.pdf_url`'den PDF'i indirip **pdfplumber** ile düz metne çevirir, `full_text`'i doldurur ve `doc_type`'ı `full_paper`'a yükseltir |

**PDF parse kararları:** Docling denendi ve Databricks Serverless'te model indirme aşamasında kernel'i çökertti; PyMuPDF AGPL-3.0 lisans riski taşıdığı için elendi. **pdfplumber** seçildi — MIT lisanslı, saf Python, koordinat bazlı okuma sayesinde çok sütunlu akademik düzeni doğru sırayla okuyor. `x_tolerance=1` kullanılır (varsayılan 3, LaTeX üretimi PDF'lerde kelimeleri birbirine yapıştırıyordu). `References` / `Bibliography` başlığından sonrası **kesilir**: retrieval için bilgi değeri düşük ama chunk sayısını (dolayısıyla embed maliyetini) ciddi şişiriyor. `content_hash` bu kesilmiş metin üzerinden hesaplanır, yani hash gerçekten embed edilen içeriği temsil eder.

**`embed_ve_kaydet`:** Databricks'ten `full_text` dolu makaleleri çeker ve pgvector'a yazar. Sadece bir "yeni makale var mı" döngüsü değil; üç ayrı kısıtı birden yönetir:

- **İçerik farkında idempotency.** "Link zaten var mı" değil, "bu link **şu anki içerikle** ve **tam olarak** mı embed edilmiş" sorusuna bakılır. Karşılaştırma `content_hash` üzerinden yapılır (dbt'deki `sha2(...)` ile aynı mantık, Python'da üretilir). İçerik değiştiyse ya da kayıt **kısmi** kaldıysa (bir 429 yüzünden yarıda kesilmiş: `COUNT(*) != MAX(toplam_chunk)`) eski chunk'lar silinip makale baştan işlenir.
- **`doc_type`'a göre chunking politikası.** `abstract_only` → hiç bölünmez (tek chunk). `news` → `SentenceSplitter(1024, 200)` (A0 baseline'ı bu ayarla ölçüldü). `full_paper` → **`SentenceSplitter(1024, 200)`** — yani artık haberle aynı boyut. Önceden 2048'di (RPD tasarrufu için, retrieval kalitesi ölçülmeden seçilmişti); B4-4 ölçümünde engineering (full_paper) golden set'inde recall@5 = 0.067 çıktı, dönen chunk skorları 0.55–0.68 aralığında sıkışmıştı: 2048 token'lık chunk makalenin yöntem + deney + sonuç bölümlerini tek vektörde seyreltiyordu. 1024 daha keskin/dar bir embedding verdi ama tek başına yetmedi — asıl çözüm C1 hybrid search oldu (aşağıda). chunk_size yarıya inince makale başına chunk sayısı ~2 katına çıktığı için makale başına üst sınır 50'den **120 chunk**'a yükseltildi.
- **Kota koruması.** TPM için **kayan pencere** (son 60sn'de gerçekten gönderilen token; sabit pencere Gemini'nin rolling penceresiyle hizalanmıyordu), güvenli sınır **500.000 token**. Alt gruplar hem token hem chunk sayısıyla sınırlı (**≤20 chunk**, `embed_batch_size=20` ile hizalı). RPD sayacı `gemini_kota_kullanim` tablosunda **kalıcı** tutulur (Pasifik günü); güvenli sınır **50.000 istek/gün**'e ulaşınca iş hata vermeden durur, kalan makaleler idempotency sayesinde ertesi gün kaldığı yerden devam eder. Bu iki sınır, ücretli (paid tier) embedding anahtarına geçtikten sonra yukarı çekildi — gerçek limit artık pratikte darboğaz değil, sabitler kaçak bir döngüye karşı emniyet supabı görevinde. 429'larda Gemini'nin önerdiği `retry in Xs` süresi okunur, günlük kota tükendiyse beklemek yerine iş tamamen durdurulur.
- **Elle üretilen node'da `ref_doc_id`.** `abstract_only` tek chunk olarak elle `TextNode` ile üretiliyor; bu yolda `NodeRelationship.SOURCE` ilişkisi **manuel kurulur** (`document.as_related_node_info()`) ve metadata `dict(document.metadata)` ile **kopyalanır**. İlişki kurulmazsa `node.ref_doc_id` `None` kalıyor, pgvector'a `ref_doc_id` NULL yazılıyor ve dedup haritası (`metadata_->>'ref_doc_id'`) makaleyi hiç göremediği için makale **her DAG çalışmasında yeniden embed ediliyordu** — kalıcı bir RPD sızıntısı. Metadata kopyalanmazsa da `ChunkSirasiEkle`'nin node'a yazdığı `chunk_index`, aynı dict referansı üzerinden `document.metadata`'yı mutate ediyordu. `ChunkSirasiEkle` ayrıca ikinci savunma katmanı olarak `ref_doc_id or node_id` ile gruplar.

`full_paper` makaleler **tek tek**, `news`/`abstract_only` **5'li gruplar** halinde işlenir. Her chunk'a `chunk_index` / `toplam_chunk` / `content_hash` / `embed_model_version` / `source_type` / `doc_type` / `extra` metadata'sı yazılır. Çalışma sonunda Python sayacına değil **pgvector'un gerçek durumuna** bakan bir özet rapor basılır: tam / kısmi / hiç işlenemeyen makale sayıları.

`backfill_metadata_a1_dag.py` bu metadata alanlarını, alanlar eklenmeden önce embed edilmiş eski satırlara geriye dönük dolduran **tek seferlik** bir scripttir — DAG olarak zamanlanmaz, elle çalıştırılır.

Gerekli Airflow **Variable**'ları: `gemini_api_key`, `databricks_token`, `gmail_app_password`. Gerekli **connection**: `databricks_default`. `gemini_api_key`, **yalnızca embedding** için kullanılan ücretli anahtardır — webapp'in LLM anahtarıyla aynı olmak zorunda değildir, ayrıntı için aşağıdaki "İki ayrı Gemini anahtarı" başlığı.

### dbt

Databricks `workspace.default` üzerinde çalışır:
- `stg_articles` — `raw_articles`'tan temizlenmiş, `link` bazında tekilleştirilmiş kayıtlar (`ROW_NUMBER` ile en güncel yayın zamanı seçilir). `source_type` / `doc_type` / `extra` alanlarını taşır ve `content_hash` sütununu (`sha2(COALESCE(full_text, summary_clean, ''), 256)`) burada üretir. Varsayılan materialization (`view`).
- `daily_article_counts` — domain/source/gün bazında sayım; Power BI ve haftalık rapor bunu kullanır. Model içinde `{{ config(materialized='table') }}` ile **tablo** olarak oluşturulur — her sorguda yeniden hesaplanan bir view değil.

Testler pipeline'da ayrı bir task olarak çalışır; başarısız olursa embedding adımı tetiklenmez:

| Sütun | Test |
|---|---|
| `link` | `unique`, `not_null` |
| `title`, `published_at`, `content_hash` | `not_null` |
| `source_type` | `not_null`, `accepted_values`: `rss_scrape` / `arxiv_api` / `pubmed_api` |
| `doc_type` | `not_null`, `accepted_values`: `news` / `abstract_only` / `full_paper` |

`accepted_values` testleri, yeni bir kaynak tipi eklenirken sözleşmenin sessizce bozulmasını engeller — embed adımının chunking politikası bu iki alana göre dallandığı için tanımsız bir değer aşağıda yanlış chunk'lamaya dönüşürdü.

### RAG Web Uygulaması

**Backend (`main.py`)** — LlamaIndex `FunctionAgent` (`gemini-3.1-flash-lite`, `temperature=0`). Model seçimini agent yapar, `tools.py`'daki tool'lardan birini/birkaçını çağırır:

| Tool | İş |
|---|---|
| `makale_ara` | Konu bazlı arama. Domain'e göre **dense-only** ya da **hibrit (dense + BM25/RRF)** çalışır (C1), ardından yine domain'e göre opsiyonel **cross-encoder rerank** uygulanır (C2); her yolda da 20 aday çekilir, eşikten geçen ilk **8**'i döner. Skor eşiği **domain'e göre** okunur (`domains.yml` → `esik`, tanımsızsa 0.5). `domain` / `source` filtreleri LlamaIndex `MetadataFilters` (`AND`, ikisi de `EQ`) ile **retriever'a** verilir — sonuçlar çekildikten sonra Python'da elenmez. (`source` önce `CONTAINS` kullanıyordu; `metadata_` sütunu `json` — `jsonb` değil — olduğu için bu operatör sessizce sıfır sonuç üretiyordu, `EQ`'ya çevrildi.) Kullanıcı arayüzde bir domain seçtiyse o domain agent'ın verdiği parametrenin üstüne yazılır (D1) |
| `makaleleri_listele` | Kronolojik listeleme; `n` / tarih aralığı / domain / source filtreleri (domain seçiliyse yine zorlanır). **`n` üst sınırı 50'dir ve HER ZAMAN uygulanır** — verilmezse 50'ye zorlanır, verilirse `min(n, 50)` alınır. C-test öncesi sınır yalnızca hiçbir parametre yokken devreye giriyordu; `tarih_baslangic` verildiği anda sorgu sınırsız sonuç dönüyordu (canlıda 342 makale / ~225K token gözlemlendi). Bkz. `FAZ_C_TEST_OZET.md` §B.4 |
| `makale_sayisi` | Kriterlere uyan makale sayısı (tarih, domain, source, konu; domain seçiliyse yine zorlanır) |
| `makaleleri_ozetle` | Hiyerarşik özet (chunk → makale); ≤20 makalede tam güç, üstünde hafif mod; sonuçlar `genel_cache`'te saklanır |
| `oncul_kaynagi_ozetle` | Sohbette **en son gösterilen** kaynak listesinden pozisyon numarasıyla özetleme ("ilkini özetle" → `konumlar=[1]`) |

Cevapla birlikte hangi tool'ların çalıştığı da (`kullanilan_toollar`) döner ve arayüzde rozet olarak gösterilir; bu bilgi `messages.araclar` sütununda saklanır ve araç bazlı geri bildirim istatistiğini besler.

**Endpoint'ler**

Yetki sütunu: **—** açık · **🍪** `kullanici_token` cookie'si gerekir (`Depends(kullanici_dogrula)`) · **🛡** ayrıca `is_admin` gerekir (`Depends(admin_kullanici_dogrula)`).

*Kimlik doğrulama ve hesap (Faz D3)*

| Endpoint | Yetki | İş |
|---|---|---|
| `POST /kayit` | — | `{email, sifre, ad, soyad, dogum_tarihi, ulke}` → hesap açar (bcrypt), doğrulama e-postası gönderir, oturum cookie'si set eder. Şifre ≥8 karakter; e-posta kayıtlıysa 409, IP rate limit'inde 429 |
| `POST /giris` | — | E-posta + şifre ile giriş, cookie set eder. Hatada tek tip 401 (enumeration koruması), askıya alınmış hesapta 403 |
| `POST /cikis` | — | Oturum satırını siler, cookie'yi düşürür |
| `GET /google-giris` | — | Google OAuth ekranına yönlendirir (`state` ile CSRF koruması) |
| `GET /google-callback` | — | Code→token→profil; hesabı bulur / oluşturur / aynı e-postalı hesapla **birleştirir**, cookie set edip arayüze döner |
| `GET /eposta-dogrula?token=` | — | Doğrulama linkinin hedefi; arayüze `?dogrulama_basarili=1` ile döner |
| `POST /eposta-dogrulama-gonder` | 🍪 | Doğrulama e-postasını yeniden gönderir |
| `POST /sifre-sifirlama-iste` | — | Sıfırlama linki gönderir; e-posta kayıtlı olmasa da **aynı** başarı yanıtı döner |
| `GET /sifre-sifirlama-dogrula?token=` | — | Token hâlâ geçerli mi (`{gecerli: bool}`) |
| `POST /sifre-sifirlama-onayla` | — | `{token, yeni_sifre}` → şifreyi günceller, token'ı harcar, kullanıcının **tüm oturumlarını** siler |
| `GET /ben` · `PUT /ben` | 🍪 | Profil bilgisi (e-posta, ad, soyad, `eposta_dogrulandi`, `is_admin`) / ad-soyad güncelleme |
| `GET /hesabim/giris-gecmisi` | 🍪 | Kullanıcının son 10 girişi (zaman, IP, cihaz) |
| `GET /hesabim/kullanim` | 🍪 | Kullanıcının kendi günlük kotası + son 30 gün |

*Sohbet ve soru-cevap*

| Endpoint | Yetki | İş |
|---|---|---|
| `POST /sor` | 🍪 | `{soru, gecmis, conversation_id?, kullanici_talimati?, aktif_domain?}` → `{cevap, kaynaklar, kullanilan_toollar}`. `doğrula` komutunu da bu endpoint karşılar. E-posta doğrulanmamışsa 403, günlük kota dolmuşsa 429, yabancı sohbette 403 |
| `POST /sor-stream` | 🍪 | Aynı girdi, SSE ile stream: `user_mesaj_id` → `tool_start` / `tool_end` → `token` → `final` (cevap, kaynaklar, araçlar, token kullanımı, `mesaj_id`). Arayüzün normal akışta kullandığı endpoint budur |
| `POST /sohbet` | 🍪 | Yeni sohbet açar (`user_id` ile), `conversation_id` döner |
| `GET /sohbetler` | 🍪 | **Yalnızca kendi** sohbetleri (başlık verilmemişse ilk kullanıcı mesajının ilk 50 karakteri) |
| `GET /sohbet/{id}` | 🍪 | Bir sohbetin mesajları (kaynaklar, araçlar, geri bildirim dahil) — sahiplik doğrulanır |
| `PUT /sohbet/{id}/baslik` | 🍪 | Sohbetin adını değiştirir (maks. 100 karakter) |
| `DELETE /sohbet/{id}` | 🍪 | Sohbeti ve mesajlarını siler (`ON DELETE CASCADE`) |
| `DELETE /sohbet/{id}/mesaj/{message_id}/sonrasi` | 🍪 | Verilen mesajı ve sonrasını siler — mesaj düzenleyip yeniden gönderme akışının temeli |
| `PUT /mesaj/{message_id}/geri-bildirim` | — | `{tip: "begeni"\|"begenmeme", yorum?}` — geçersiz tipte 400 döner |
| `GET /domainler` | — | Domain seçicinin listesi: `[{name, display_name}]` (kalibrasyon alanları sızdırılmaz) |
| `GET /kullanim-limiti` | — | **Global** günlük kota: `{kullanilan, limit, kalan, sifirlanma_zamani}` |
| `GET /health` | — | Healthcheck (`{"status": "ok"}`) |

*Admin*

| Endpoint | Yetki | İş |
|---|---|---|
| `GET /admin/kullanicilar` | 🛡 | Tüm hesaplar (e-posta, ad, kayıt tarihi, doğrulama/aktiflik/admin durumu) |
| `PUT /admin/kullanicilar/{id}/aktiflik` | 🛡 | Hesabı askıya alır / geri açar; kendi hesabını banlamaya 400 |
| `GET /admin/kullanim-detay` | 🛡 | Kota + son 30 gün istek/token + anlık RPM (son 60 saniye) |
| `GET /admin/cache-listesi` | 🛡 | Son 20 cache kaydı + cache istatistiği |
| `POST /admin/cache/sil` · `POST /admin/cache/tumunu-sil` | 🛡 | Tek anahtar / tüm `genel_cache` silme |
| `GET /admin/domains-config` · `PUT /admin/domains-config` | 🛡 | Databricks Volume'deki `domains.yml`'i okur/yazar; yazmadan önce YAML + pydantic şeması doğrulanır (geçersizse 400, Databricks hatasında 502) |
| `GET /admin/geri-bildirimler` | 🛡 | Son 50 geri bildirim + beğenmeme uyarısı + araç bazlı beğenmeme oranı |

> **Ölü kalan eski admin akışı.** `POST /admin/giris`, `POST /admin/cikis`, `GET /admin/panel`, `GET /admin/ayarlar`, `PUT /admin/ayarlar`, `GET /admin/girisler`, `GET /admin/istatistikler` hâlâ kodda duruyor ve eski `ADMIN_PASSWORD` + Bearer token akışını (`admin_dogrula`) kullanıyor. D3'te yerlerini cookie + `is_admin` akışı aldı; **arayüzde hiçbir çağıranları kalmadı**. Satır satır kanıt ve silme sırası: `rag_webapp/OLU_KOD_ENVANTERI.md`.

**Kalıcılık:** `conversation_id` verilirse her soru ve cevap (kaynaklar ve kullanılan araçlarla birlikte) `messages` tablosuna yazılır; sohbet yeniden açıldığında geçmiş, kaynak linkleri, araç rozetleri ve verilmiş geri bildirim geri yüklenir. Asistan cevabındaki kaynak listesi ayrıca `conversations.son_kaynaklar`'a yazılır — `oncul_kaynagi_ozetle` bunu kullanır.

**Kullanım limiti — iki ayrı sayaç:**

| Sayaç | Tablo | Sınır | Ne için |
|---|---|---|---|
| **Global** | `gunluk_kullanim` | `GEMINI_GUNLUK_LIMIT` (varsayılan 500) | Gemini RPD'sini korur. Her stream isteği sonunda `TokenCountingHandler` ile LLM çağrı sayısı ve toplam token yazılır. Kota günü, Gemini RPD'si gibi **Pasifik saatine** göre hesaplanır |
| **Kullanıcı başına** (D3) | `kullanici_gunluk_kullanim` | `KULLANICI_GUNLUK_SORU_LIMITI` (varsayılan 50) | Tek bir kullanıcının ortak kotayı tüketmesini engeller; aşılırsa 429 |

Sol paneldeki progress bar global kotayı, ayarlar panelinin **Usage** sekmesi kullanıcının kendi kotasını ve son 30 gününü gösterir.

**Geri bildirim:** Her asistan cevabında 👍 / 👎 butonları vardır. 👎 seçilince isteğe bağlı bir yorum modalı açılır (atlanabilir). Admin panelinde son 24 saatteki beğenmeme sayısı eşiği (3) aşarsa uyarı çıkar; ayrıca hangi aracın hangi oranda beğenilmediği tablo halinde listelenir.

**`doğrula`:** Soru olarak `doğrula` gönderilirse (arayüzde "✓ Doğrula" butonu) son cevabın kaynaklara sadakati LLM ile denetlenir.

**`kullanici_talimati`:** Kullanıcının üslup/format tercihi (maks. 300 karakter) sistem prompt'una eklenir; çekirdek grounding kurallarını geçersiz kılamayacağı prompt'ta açıkça belirtilir.

#### Retrieval hattı — katmanlar (Faz C özeti)

Bir soru cevaba dönüşene kadar geçtiği yol, Faz C'den sonra şu katmanlı yapıda:

```
kullanıcı sorusu (+ arayüzdeki domain seçimi)
   │
   ├─ (D1) kullanıcı domain SEÇTİ mi?
   │        evet →  aktif_domaini_ayarla(domain)   # contextvar, request-scoped
   │        hayır →  (D2) domains.yml'den üretilen domain listesi sistem
   │                 prompt'una enjekte edilir, domain'i agent seçer
   │
   ├─ (C4) çok-konulu / karşılaştırmalı soru mu?  ── evet ──┐
   │        agent makale_ara'yı HER KONU İÇİN AYRI çağırır  │  (her konu için
   │                                                        │   aşağıdaki hat
   ▼ hayır (tek konu)                                       │   bir kez işler)
makale_ara(sorgu, domain?, source?)  ◄────────────────────── ┘
   │
   ├─ (D1) contextvar'daki domain, agent'ın verdiği domain parametresinin
   │        ÜSTÜNE yazılır — filtre agent'a bırakılmaz, kodda zorlanır
   │
   ├─ domains.yml → hibrit_kullan ?
   │     false / domain=None →  dense (pgvector cosine, 20 aday)
   │     true              →  dense (20) + BM25/tsvector (20)  →  RRF (k=60)
   │
   ├─ domains.yml → rerank_kullan ?
   │     false / domain=None →  sıralama olduğu gibi kalır
   │     true              →  cross-encoder (bge-reranker-v2-m3) adayları YENİDEN sıralar
   │                          (top_k'ya kırpmadan ÖNCE — rerank'ın işi burada görünür)
   │
   ├─ eşik (domains.yml → esik) YALNIZCA dense skoruna uygulanır
   ▼
top_k = 8 sonuç  →  agent  →  LLM sentezi (grounding kuralları altında)
```

İki karar noktası da (`hibrit_kullan`, `rerank_kullan`) **domain başına** `domains.yml`'den okunur ve `domain` verilmemişse ikisi de **kapalı**/güvenli varsayılana düşer. Faz D'nin pratik etkisi burada görünür: D1/D2'den önce `domain` çoğu çağrıda boş kalıyor ve bu iki katman fiilen hiç devreye girmiyordu; artık ya kullanıcı seçiyor ya da agent enjekte edilen listeden seçiyor. Aynı sıra `golden_eval/retriever_runner.py`'de birebir taklit edilir.

#### Hibrit arama — BM25/tsvector + RRF (Faz C1)

Dense (embedding) arama tek başına yetmiyordu: B4-4 ölçümünde engineering golden set'inde recall@5 = 0.10'da kaldı. Sebep embedding'in doğası — "genel temayı" yakalıyor ama `OpenCodeReview`, `N2NMatcher` gibi **korpusa özgü özel isimleri** ayırt edemiyor; o terimi içeren makale ile aynı temadaki onlarca makale vektör uzayında neredeyse eşit uzaklıkta duruyor. BM25 bunun tam tersi: anlamı bilmez, nadir kelimeyi kesin eşleştirir.

**Şema.** `data_article_embeddings` tablosuna `text_search` adlı bir `tsvector` sütunu eklendi — `GENERATED ALWAYS AS (to_tsvector('english', text)) STORED`, yani `text` her değiştiğinde PostgreSQL tarafından otomatik hesaplanır (trigger/manuel `UPDATE` yok) — üstüne bir **GIN** index kuruldu. Migrasyon `tools.py` → `SEMA_SQL` içinde bir `DO $$` bloğuyla sarılıdır: bu tabloyu `init.sql` değil **LlamaIndex** oluşturur, dolayısıyla migrasyon çalıştığı anda tablo henüz var olmayabilir (ilk kurulumda embed DAG'ı hiç koşmamışsa). Blok tablonun ve sütunun varlığını kontrol eder; yoksa sessizce atlar, tablo oluştuktan sonraki ilk açılışta kendiliğinden tamamlanır. `'english'` konfigürasyonu bilinçli: korpus (haber + arXiv) İngilizce, sorular Türkçe olsa da ayırt edici terimler orijinal halinde geçiyor.

**Fonksiyonlar (`tools.py`)**

| Fonksiyon | İş |
|---|---|
| `_tsquery_or_olustur` | Sorgudaki kelimeleri `\w+` ile ayıklayıp **OR (`\|`)** ile birleştirir. `plainto_tsquery` kullanılmıyor: o tüm kelimeleri AND'liyor ve Türkçe sorgu + İngilizce korpus kombinasyonunda tek bir Türkçe kelime ("davranış") bile tüm sorguyu **sessizce sıfır sonuca** düşürüyordu (canlıda doğrulandı). OR'da yalnızca gerçekten eşleşen terimler katkı verir; `ts_rank_cd` zaten daha çok kelime eşleşeni yukarı taşıdığı için ayrım gücü kaybolmaz. Yalnızca alfanümerik kelime alındığı için tsquery operatörleri (`&`, `\|`, `!`, `:`, `*`) kullanıcı girdisinden sızamaz |
| `_sparse_ara` | `ts_rank_cd` + GIN index üzerinden BM25 tipi arama; `domain` / `source` filtrelerini SQL tarafında uygular, sıralı `node_id` listesi döner |
| `_rrf_birlestir` | Reciprocal Rank Fusion, **k = 60**. Skorları değil **sıraları** toplar (`1/(k+sıra)`) — cosine (0–1) ile `ts_rank_cd` (farklı, sınırsız ölçek) doğrudan toplanamaz |
| `domain_hibrit_ayarini_getir` | `domains.yml` → `hibrit_kullan` bayrağını okur; domain yoksa/bilinmiyorsa `False` |

**Neden domain bazlı?** Hibrit her yerde kazandırmıyor, ölçüldü:

| Golden set | dense-only | hibrit (zorla) |
|---|---|---|
| `golden_set_engineering.jsonl` (40 soru) | recall@5 **0.1000**, MRR 0.1343 | recall@5 **0.5381**, MRR 0.3479 |
| `golden_set.jsonl` (109 soru, ai_tech) | recall@5 **0.9787**, MRR **0.9184** | recall@5 0.9043, MRR 0.7560 |

engineering'de recall@5 ~5 katına çıktı; ai_tech'te MRR **0.16 düştü**. ai_tech korpusu kısa ve yoğun-tekrarlı (aynı olayın onlarca haberi) — RRF'nin beraberlik davranışı dense'in zaten net olan sıralamasını bulandırıyor. Bu yüzden karar tek bir global bayrak değil, **domain başına** `domains.yml`'den okunuyor: engineering `hibrit_kullan: true`, ai_tech `false`. Agent bir domain seçmediyse (`domain=None`, karma/filtresiz arama) her zaman **dense-only** — karma korpusta hangi domain'in fayda göreceği belirsiz olduğu için güvenli varsayılan.

**Eşik nasıl uygulanıyor?** RRF skoru (~0.03) ile cosine skoru (0.5–0.7) tamamen farklı ölçekler; `domains.yml`'deki `esik` değerleri cosine için kalibre edildi. Bu yüzden eşik **yalnızca dense skoruna** uygulanır, RRF sadece **sıralama** için kullanılır — eleme için değil. Sparse-only bulunan bir node'un cosine skoru bilinmediği için elenmez (kesin kelime eşleşmesi zaten güçlü bir sinyaldir); bu node'ların metadata'sı `data_article_embeddings`'ten ayrıca çekilir.

#### Reranking — cross-encoder (Faz C2)

C1 "doğru makaleyi adaylar arasına sokar", C2 "adaylar arasında en iyisini öne çıkarır". Hibrit arama engineering'de recall@5'i 0.10 → 0.54'e taşıdı ama MRR 0.35'te kaldı: doğru makale listedeydi, **yanlış sırada**. Cross-encoder (bi-encoder'ın aksine) soruyu ve chunk metnini **birlikte** bir transformer'dan geçirir, tek bir ilgililik skoru üretir — pahalıdır, o yüzden tüm korpusa değil yalnızca C1'in bulduğu ~20 adaya uygulanır.

**Model:** `BAAI/bge-reranker-v2-m3`, `sentence-transformers` `CrossEncoder` ile (`max_length=512`). Ağırlıklar FP32, imajdaki HF cache'i ölçüldüğünde **~2,2 GB** (`du -sh /app/.hf_cache`). CPU'da `use_fp16` bir avantaj sağlamadığı için kullanılmıyor.

> `Dockerfile`'daki yorum satırında model boyutu "~1.1GB" yazıyor — ölçülen değer (2,2 GB) bunun üstünde; yorum güncellenmemiş.

**Neden yerel model, neden Cohere Rerank değil?** Cohere'in ücretsiz katmanı ayda 1000 çağrı ile sınırlı **ve** resmî olarak production kullanımına kapalı (trial key). Golden set'in tek koşumu bile 40–109 soru × birden çok deneme demek; bu kota ölçüm döngüsünü kaldırmıyor, üretimde ise zaten kullanılamıyor. Yerel CPU modeli tek seferlik imaj maliyetiyle sınırsız çağrı veriyor.

**Fonksiyonlar (`tools.py`)**

| Fonksiyon | İş |
|---|---|
| `_reranker_yukle` | Modeli **ilk kullanımda** yükler (lazy), sonra modül seviyesinde `_reranker`'da tutar. Import anında yüklenmez — `pytest` gibi `tools.py`'yi import eden ama retrieval yapmayan bağlamlarda gigabaytlık model boşuna belleğe alınmasın diye |
| `_rerank_ile_sirala` | `[{node_id, text}, ...]` adaylarını `(soru, metin)` çiftleri hâlinde `predict` eder, skora göre azalan sıralar. Skor **ayrı bir alan** (`rerank_skoru`) — cosine/RRF skorlarıyla karıştırılıp eşik elemesine sokulmaz, yalnızca bu fonksiyonun içinde sıralama için kullanılır. Metin `[:2000]` karakterle kırpılır, model ayrıca 512 token'da kendi kırpmasını yapar |
| `domain_rerank_ayarini_getir` | `domains.yml` → `rerank_kullan` bayrağını okur; domain yoksa/bilinmiyorsa `False` |

**Ölçülen etki** (`golden_set_engineering.jsonl`, 40 soru / 35 pozitif, `esik=0.5`, `top_k=10`; ikisi de hibrit yolda):

| Metrik | C1 (hibrit, rerank yok) | C2 (hibrit + rerank) | Delta |
|---|---|---|---|
| MRR | 0.3479 | **0.5905** | +%70 |
| precision@5 | 0.1900 | **0.3781** | +%99 |
| recall@5 | 0.5381 | 0.5667 | +0.03 |
| nDCG@5 | 0.3763 | **0.5688** | +0.19 |

Recall'un neredeyse sabit kalması **beklenen** davranış: rerank yeni doküman getirmez, mevcut aday havuzunu yeniden sıralar. Recall'ı C1 sağladı, C2 sıralamayı/precision'ı iyileştiriyor.

`ai_tech`'te `rerank_kullan: false` bırakıldı ve **sıfır regresyon** doğrulandı: `--hibrit-mod otomatik --rerank-mod otomatik` ile koşulan `2026-08-17_c2-aitech-oto_baseline.json`, C1 baseline'ı (`2026-08-17_c1-aitech-oto_baseline.json`) ile **bit-bit aynı** (MRR 0.9184, recall@5 0.9787). Yani bayrak kapalıyken kod yolu gerçekten değişmiyor.

#### Contextual Retrieval — değerlendirildi, **ertelendi** (Faz C3)

Anthropic'in "Contextual Retrieval" yaklaşımı (her chunk'a, embed edilmeden önce LLM ile belge bağlamını özetleyen kısa bir önek eklemek) roadmap'te C3 olarak duruyordu; **bilinçli olarak ertelendi** — denenip başarısız olduğu için değil, maliyet/fayda dengesi bu proje için tutmadığı için:

- **Fayda örtüşüyor.** Anthropic'in kendi ölçümünde contextual retrieval'ın tek başına katkısı büyük ölçüde, C1+C2'nin (hibrit + rerank) hâlihazırda kapattığı alanla aynı yere denk geliyor — bizde bu iki katman zaten ölçülmüş bir kazanç verdi.
- **Maliyet ekonomisi taşınmıyor.** Anthropic'in maliyet hesabı **prompt caching**'e dayanıyor (kendi API'sine özgü); bu projenin LLM'i Gemini ve orada aynı ekonomi yok.
- **Kota.** Her chunk için embed öncesi bir LLM çağrısı demek — korpus ölçeği ölçüldüğünde **2827 chunk / 364 makale** (2026-08-17, `SELECT COUNT(*), COUNT(DISTINCT metadata_->>'link') FROM data_article_embeddings`) tek bir yeniden-indeksleme koşumu günlük free-tier kotasını (`GEMINI_GUNLUK_LIMIT = 500` RPD) tek başına aşar.
- **Kalıcı gider.** Tek seferlik değil: her yeni makale eklendiğinde tekrarlayan bir maliyet kalemi olur.

Küçük ve büyük ölçüde örtüşen bir kazanç için kalıcı bir maliyet kabul edilmedi. Karar, kota tablosu ya da fiyatlandırma değişirse yeniden açılabilir.

#### Sorgu ayrıştırma (Faz C4)

Karşılaştırmalı sorularda ("X ile Y'yi karşılaştır") tek bir birleşik embedding sorgusu iki konu arasında bocalıyor ve genelde birini kaçırıyordu. Çözüm **yeni bir tool ya da endpoint değil** — `FunctionAgent` zaten çok adımlı tool çağrısı yapabiliyordu; eksik olan "ne zaman bölmeli" kararıydı. `main.py` → `agent_olustur()` içindeki `cekirdek_kurallar` sistem prompt'una **SORGU AYRIŞTIRMA** talimatı eklendi: agent çok-konulu/karşılaştırmalı sorularda `makale_ara`'yı her konu için **ayrı ayrı** çağırır, sonuçları tek bir karşılaştırmalı cevapta birleştirir. Talimat, tek konulu basit sorularda kuralın geçersiz olduğunu açıkça söyler — gereksiz sorgu parçalanmasını önlemek için.

**Doğrulama — canlı test, golden eval değil.** `golden_eval` `main.py`'yi bilinçli olarak import etmez (retrieval'ı ölçer, agent davranışını değil), dolayısıyla bu değişiklik golden set ile ölçülemez. Bunun yerine canlı sistemde doğrulandı: "OpenCodeReview ile CAPRI sistemini karşılaştır" sorusunda backend log'unda **iki ayrı** `makale_ara` çağrısı göründü —

```
[MAKALE_ARA] sorgu='OpenCodeReview' | filtre_domain=None | hibrit=False rerank=False | dense=20 ... geçen=8
[MAKALE_ARA] sorgu='CAPRI system'   | filtre_domain=None | hibrit=False rerank=False | dense=20 ... geçen=8
```

— ve cevap iki sistemi birbirine karıştırmadan, ayrı ayrı anlattı. (Faz C-test'te aynı davranış ikinci bir domain'de tekrar doğrulandı, bkz. `FAZ_C_TEST_OZET.md` §B.2.) Aynı log'daki `filtre_domain=None` ayrıca bilinen bir boşluğu gösteriyordu: agent kendiliğinden bir domain seçmediği için bu çağrılar hibrit/rerank'tan **yararlanamadan** dense-only yola düşüyordu. Bu boşluk **Faz D1/D2'de kapatıldı** (aşağıda): domain artık ya kullanıcıdan gelip kod seviyesinde zorlanıyor, ya da agent'a runtime'da enjekte edilen domain listesiyle seçtiriliyor.

#### Tarih enjeksiyonu (Faz C-test)

Agent'a **bugünün tarihi hiç verilmiyordu**. "Bu hafta", "son 1 ay", "dün" gibi göreli
zaman ifadelerinde agent kendi eğitim verisindeki belirsiz bir referansa göre tahmin
yapıyordu — canlı testte "bu hafta" sorusu `tarih_baslangic`'i **2025-05-19**'a, yani
bir yıldan fazla geriye götürdü.

Düzeltme `chat/service.py` → `agent_olustur()` içinde: her çağrıda (yani her soruda)
`date.today()` hesaplanıp `cekirdek_kurallar` sistem prompt'unun başına
*"Bugünün tarihi: … göreli zaman ifadelerini buna göre hesapla, kendi tahminine güvenme"*
talimatıyla enjekte ediliyor. Cache'lenmez — uzun ayakta kalan bir konteyner ertesi gün
bayat tarih kullanmasın diye.

Aynı bulgu `makaleleri_listele`'nin delinebilen `n` sınırını da ortaya çıkardı
(yukarıdaki tool tablosu). İkisinin kök nedeni, canlı doğrulaması ve düzeltme sonrası
kanıtı: **`FAZ_C_TEST_OZET.md` §B.4**.

#### Faz D — çok-domain UX ve kullanıcı hesapları

Faz C retrieval'ı iyileştirdi ama kazançlar yalnızca `domain` verildiğinde devreye giriyordu; C4'ün canlı test log'unda `filtre_domain=None` görülmüştü — agent kendiliğinden domain seçmiyordu. Faz D önce bu boşluğu kapattı (D1/D2), sonra uygulamayı tek-global-havuzdan çok kullanıcılı hâle getirdi (D3).

##### D1 — Domain seçici (kullanıcı seçer, kod zorlar)

Arayüzde başlığın yanında bir `<select>` var: **Tüm Alanlar** (varsayılan) + `domains.yml`'deki her domain'in `display_name`'i. Seçim `localStorage`'da (`seciliDomain`) saklanır ve her `/sor` / `/sor-stream` isteğine `aktif_domain` alanıyla gönderilir.

Backend tarafında bu değer `tools.py` → `aktif_domaini_ayarla()` ile bir **`contextvars.ContextVar`**'a (`_aktif_domain`) yazılır — `_aktif_conversation_id` ile birebir aynı desen, yani istek başına izole, eşzamanlı kullanıcılar birbirinin seçimini görmez.

Kritik ayrıntı: bu bir **ipucu değil, zorlamadır**. `makale_ara` / `makaleleri_listele` / `makale_sayisi` context'teki domain'i, agent'ın kendi ürettiği `domain` parametresinin **üstüne yazar**:

```python
_zorlanan_domain = _aktif_domain.get()
if _zorlanan_domain:
    domain = _zorlanan_domain
```

Gerekçe: filtreleme kararı sistem prompt'una / LLM'in iyi niyetine bırakılırsa garanti edilemez. Kullanıcı "Mühendislik" seçtiyse sonuçların o domain'den gelmesi bir kod invariantıdır. "Tüm Alanlar" seçiliyken (`None`) hiçbir zorlama yapılmaz, D2 devreye girer.

Domain listesini arayüze veren endpoint `GET /domainler`'dir ve yalnızca `name` + `display_name` döner — `esik`, `hibrit_kullan`, `rerank_kullan` gibi iç kalibrasyon alanları **sızdırılmaz**.

##### D2 — Domain bağlamının prompt'a enjeksiyonu (agent seçer)

Kullanıcı domain seçmediyse agent'ın hangi domain'lerin var olduğunu bilmesi gerekir. Eskiden tool açıklamalarında `'techcrunch_ai'` / `'arstechnica_ai'` **hardcoded** örnekleri vardı; engineering eklendikten sonra bu örnekler yanıltıcı hale gelmişti.

Artık `domain_baglam_metni_uret()` (`tools.py`) domain adlarını, `display_name`'lerini ve her domain'in kaynak isimlerini bir metin bloğuna dönüştürür; `agent_olustur()` bunu `cekirdek_kurallar` sistem prompt'unun sonuna ekler. Metin, agent'a hangi domain'in ne içerdiğini söyler ve **belirsizlik halinde domain parametresini boş bırakmasını** açıkça ister (yanlış domain'e kilitlenip sonuç bulamamasın diye).

İki tasarım kararı:

- **Kullanıcı domain seçtiyse bu metin üretilmez** (`domain_baglam_metni_uret()` → `None`). D1'in zorlaması zaten devrede; agent'a ne söylenirse söylensin filtre değişmeyecek, prompt'u şişirmenin anlamı yok.
- **Metin açılışta bir kez üretilip cache'lenir** (`domain_esiklerini_yukle()` içinde, `_domain_baglam_cache`). İlk hâli her soruda senkron `requests.get` ile Databricks'e gidiyordu ve async endpoint içinde event loop'u bloke ediyordu; düzeltildi. Bedeli, eşikler/bayraklarla aynı: `domains.yml` panelden değiştirilirse `docker compose restart rag-backend` gerekir.

Böylece yeni bir domain eklemek için koda dokunmak gerekmez — `domains.yml` yeterli.

##### D3 — Kullanıcı hesapları, oturum ve yetki

Faz D3'ten önce `/sohbetler` ve `/sohbet/{id}` auth'suzdu ve tek bir global sohbet havuzu vardı. Artık:

**Kimlik.** İki giriş yolu var: e-posta + şifre (**bcrypt** hash, `kullanicilar.sifre_hash`) ve **Google OAuth 2.0** (`openid email profile`). Aynı e-posta ile önce şifreyle kayıt olup sonra Google'la gelen kullanıcının hesabı **otomatik birleştirilir** — yeni kayıt açılmaz, mevcut satıra `google_sub` eklenir. OAuth akışında `state` parametresi kısa ömürlü (10 dk) bir bellek deposunda tutulur, CSRF koruması olarak doğrulanır.

**Oturum.** Giriş başarılıysa `kullanici_oturumlari` tablosuna bir token yazılır ve **httpOnly cookie** (`kullanici_token`, `SameSite=Lax`, varsayılan 7 gün) olarak set edilir. Token'lar RAM'de değil **veritabanında** tutulur: bu projede `docker compose build/restart` sık yapılıyor ve RAM'deki oturumlar her seferinde düşerdi. Frontend'de `API_BASE`'e giden her `fetch`'e global bir sarmalayıcı `credentials: "include"` ekler; backend'de `CORSMiddleware` bu yüzden `allow_credentials=True` ile çalışır — **`ALLOWED_ORIGINS`'in gerçek origin'i içermesi artık zorunludur** (`*` ya da eksik origin ile cookie taşınmaz).

**Yetki.** Korumalı endpoint'ler `Depends(kullanici_dogrula)` (cookie okur) ile, admin endpoint'leri `Depends(admin_kullanici_dogrula)` ile korunur. Admin artık ayrı bir şifre değil, `kullanicilar.is_admin` **bayrağıdır**; bayrak veritabanından elle verilir (aşağıdaki kurulum adımına bak). Eski `ADMIN_PASSWORD` + Bearer token akışı **Faz C-test'te tamamen kaldırıldı** (`admin/service.py` silindi, 6 ölü endpoint ve frontend'deki iki overlay bloğu çıkarıldı) — bkz. `FAZ_C_TEST_OZET.md` §A.5.

**İzolasyon.** `conversations.user_id` eklendi (D3 öncesi kayıtlar için `NULL` serbest bırakıldı, geriye dönük kırılma olmasın diye). `sohbetleri_listele` / `sohbet_mesajlarini_getir` / `sohbet_adini_guncelle` / `sohbet_sil` fonksiyonları `user_id` alır ve `/sor` · `/sor-stream` ayrıca `sohbet_sahibi_mi()` ile sahiplik kontrolü yapıp yabancı sohbete 403 döner.

**E-posta doğrulama ve şifre sıfırlama.** Her ikisi de **Brevo** REST API'siyle gönderilen tek kullanımlık, süreli token linkleridir (doğrulama 24 saat, sıfırlama 1 saat). Brevo çökerse kayıt akışı bloke olmaz — `brevo_eposta_gonder` `False` döner ve kullanıcı arayüzdeki uyarı şeridinden "Tekrar Gönder" diyebilir. **E-postası doğrulanmamış kullanıcı soru soramaz** (`/sor` ve `/sor-stream` 403). Şifre sıfırlandığında kullanıcının **tüm oturumları** silinir ve yeni şifrenin eskisiyle aynı olmadığı kontrol edilir.

**Kötüye kullanıma karşı.**

| Önlem | Nerede | Ne yapar |
|---|---|---|
| IP bazlı rate limit | `giris_denemesi_asiri_mi` (`giris_deneme_loglari`) | `giris` / `kayit` / `sifre-sifirlama` için son 15 dakikada **5 başarısız** denemeye ulaşan IP'ye 429. Yalnızca başarısızlar sayılır — meşru kullanıcının birden çok cihazdan girmesi limite takılmaz |
| Enumeration koruması | `/giris`, `/sifre-sifirlama-iste` | "e-posta yok" ile "şifre yanlış" için **aynı** mesaj ve aynı HTTP kodu; sıfırlama isteği kayıtlı olmayan adres için de başarı döner. (Kayıtta bilinçli istisna: "bu e-posta zaten kayıtlı" 409 döner — kullanıcı zaten kendi adresini deniyor) |
| Kullanıcı başına kota | `kullanici_gunluk_kullanim` + `KULLANICI_GUNLUK_SORU_LIMITI` (varsayılan 50) | Global Gemini kotasından **ayrı**, kullanıcı başına günlük soru sayacı; aşılırsa 429 |
| Hesap askıya alma | `kullanicilar.aktif` + `PUT /admin/kullanicilar/{id}/aktiflik` | Admin bir hesabı pasifleştirebilir; kendi hesabını banlaması engellenir |

#### Backend altyapı notları

**İki ayrı Gemini anahtarı:** Sistem iki farklı API anahtarı kullanır ve bunlar bilinçli olarak ayrıdır:

| Anahtar | Nerede | Ne için |
|---|---|---|
| `GEMINI_API_KEY` | DAG (`embed_ve_kaydet`, Airflow Variable `gemini_api_key`), backend'de `Settings.embed_model` ve `golden_eval` | **Sadece embedding.** Ücretli (paid tier) — RPD/TPM darboğazı burada yaşandığı için yükseltildi |
| `GEMINI_LLM_API_KEY` | Backend `Settings.llm` (agent, özetleme, `doğrula`) | **Sadece LLM/agent çağrıları.** Ücretsiz (free tier) anahtar; cevap üretimi ücretli embedding kotasını yemesin diye ayrıldı |

`main.py` her ikisini de `config.py`'den okur (`config.GEMINI_API_KEY` / `config.GEMINI_LLM_API_KEY`), doğrudan `os.getenv` çağırmaz. `config.py`'de `GEMINI_LLM_API_KEY = os.getenv("GEMINI_LLM_API_KEY") or GEMINI_API_KEY` — yani `.env`'de ikinci anahtar tanımlanmazsa sistem tek anahtarla eskisi gibi çalışmaya devam eder (geriye uyumlu).

**Şema migrasyonu:** `tools.py` içindeki `SEMA_SQL` tüm tabloları ve sonradan eklenen sütunları `CREATE TABLE IF NOT EXISTS` / `ADD COLUMN IF NOT EXISTS` ile tanımlar. `migrasyonlari_calistir()` uygulama açılışında (`@app.on_event("startup")`) çalışır — yeni bir sütun/tablo için elle `psql` komutu çalıştırmaya gerek yoktur.

**İmaj ve bağımlılıklar (`Dockerfile`, `requirements.txt`):** C2 ile birlikte `requirements.txt`'e `sentence-transformers==3.3.1` eklendi. `Dockerfile`'da üç ayrıntı bilinçli:

1. **CPU-only torch ayrı ve önce kurulur** — `pip install torch --index-url https://download.pytorch.org/whl/cpu`. `sentence-transformers` doğrudan `requirements.txt` üzerinden kurulsaydı pip varsayılan **CUDA** wheel'ini çekerdi (birkaç GB), GPU'suz bir container'da tamamen ölü ağırlık. Torch'un önce kurulması, sonraki adımın zaten kurulu CPU sürümünü bulup üzerine yeniden indirmemesini sağlar.
2. **`ENV HF_HOME=/app/.hf_cache`** — Hugging Face indirmeleri imaj içindeki sabit bir klasöre iner.
3. **Model build-time'da indirilir** — `RUN python -c "... CrossEncoder('BAAI/bge-reranker-v2-m3')"`. Böylece container her başladığında/restart olduğunda ağa çıkmadan, gecikmesiz hazır olur. Bedeli: **imaj ~2,2 GB büyür ve ilk `docker compose build` belirgin şekilde uzar** (model indirmesi build'in parçası). Tek makinelik bir docker-compose kurulumunda bu modeli imaja gömmek doğru takas; volume-mount cache asıl olarak çok daha büyük modellerde (10 GB+ LLM) tercih edilir.

Yeniden build gerektiren durum: `requirements.txt` ya da `Dockerfile` değişince `docker compose build rag-backend` (model katmanı cache'ten gelir, sadece ilk seferde iner).

**Yapılandırma (`config.py`):** Backend'in tüm ortam değişkenleri tek bir modülde toplanır; `main.py` ve `tools.py` doğrudan `os.getenv` çağırmaz, `config`'ten okur. pgvector bağlantısı (`PG_BAGLANTI`), Gemini model/boyut/kota ayarları, admin token süresi, Databricks host/token, `domains.yml` yolu, CORS listesi ve vektör tablosu adı buradan gelir. Varsayılanlar koda gömülüdür, `.env` ile ezilir.

**CORS:** `ALLOWED_ORIGINS` virgülle ayrılmış bir origin listesidir; belirtilmezse yalnızca `file://` ile açılan yerel arayüze izin verilir (tarayıcı bu durumda `Origin: null` gönderir, `config.py` bunu `file://null` anahtar kelimesiyle karşılar). Artık `allow_origins=["*"]` kullanılmıyor.

**Eşzamanlı kullanıcı izolasyonu:** Aktif sohbetin kimliği modül seviyesinde global bir değişkende değil, `contextvars.ContextVar` içinde tutulur (`tools.py` → `_aktif_conversation_id`). Her istek kendi bağlamını gördüğü için, eşzamanlı iki kullanıcının `oncul_kaynagi_ozetle` çağrıları birbirinin kaynak listesini görmez. `doğrula` komutunun kullandığı bağlam ve son cevap depoları da `conversation_id` anahtarlıdır.

**`domains.yml` şeması (`domain_schema.py`):** Admin panelinden kaydedilen YAML, Databricks'e yazılmadan önce pydantic ile doğrulanır — daha önce yalnızca sözdizimi (`yaml.safe_load`) kontrol ediliyordu, yanlış alan adı veya geçersiz `type` sessizce kaydediliyordu. Her kaynak tipinin kendi zorunlu alanı vardır: `rss_scrape` → `content_container_class`, `arxiv_api` → `arxiv_category`. Böylece hatalı bir kaynak, ingestion saatler sonra Databricks'te patladığında değil, kaydedilirken anında reddedilir. Her domain ayrıca **üç** kalibrasyon alanı taşır:

| Alan | Tip / varsayılan | Faz | Ne yapar |
|---|---|---|---|
| `esik` | `float`, 0.0–1.0, **0.5** | A3 | Retrieval skor eşiği; dense (cosine) skoru bunun altında kalan sonuçlar elenir |
| `hibrit_kullan` | `bool`, **false** | C1 | Dense + BM25/RRF hibrit arama açık mı |
| `rerank_kullan` | `bool`, **false** | C2 | Adaylara cross-encoder rerank uygulansın mı |

Üçünün de varsayılanı var: yeni bir domain eklenip alanlar unutulursa şema hata fırlatmaz, güvenli/eski davranışa düşer (`domain_schema.py` → `Domain`).

```yaml
schema_version: 1
domains:
  - name: ai_tech
    display_name: "AI & Teknoloji"
    esik: 0.6
    hibrit_kullan: false      # kısa/tekrarlı haber korpusu — hibrit MRR'yi düşürüyor (C1)
    rerank_kullan: false      # dense zaten MRR 0.92 — rerank'a yer yok, regresyon riski var (C2)
    sources:
      - name: techcrunch_ai
        type: rss_scrape
        url: "https://techcrunch.com/category/artificial-intelligence/feed/"
        content_container_class: "entry-content"
        paragraph_class: "wp-block-paragraph"
      - name: arstechnica_ai
        type: rss_scrape
        url: "https://arstechnica.com/ai/feed"
        content_container_class: "post-content"
        paragraph_class: null

  - name: engineering
    display_name: "Mühendislik"
    esik: 0.5
    hibrit_kullan: true       # yoğun teknik terminoloji — BM25 kesin terim eşleşmesi şart (C1)
    rerank_kullan: true       # MRR 0.35 → 0.59, precision@5 0.19 → 0.38 (C2)
    sources:
      - name: arxiv_cs_se
        type: arxiv_api
        url: "http://export.arxiv.org/api/query"
        arxiv_category: "cs.SE"
        max_sonuc: 30
```

> Gerçek `domains.yml` Databricks Volume'de durur, bu repoda kopyası yoktur (`domain_example.yml` yalnızca referanstır). Yukarıdaki blok, **2026-08-17 tarihinde Databricks Files API'sinden okunan production dosyasının birebir yansımasıdır** (yorum satırları burada açıklama olarak eklendi) — `esik`, `hibrit_kullan` ve `rerank_kullan` değerlerinin üçü de doğrulanmıştır. Yine de canlı dosya admin panelinden değiştirilebildiği için, güncel durumu panelin **Domains** sekmesinden teyit et.

Domain eşikleri, hibrit **ve** rerank bayrakları uygulama açılışında **bir kez** okunur (`domain_esiklerini_yukle()`, üç ayrı cache'i birlikte doldurur: `_domain_esikleri_cache` / `_domain_hibrit_cache` / `_domain_rerank_cache`) — her `makale_ara` çağrısında Databricks'e HTTP isteği atmamak için. Panelden `domains.yml` güncellenirse yeni değerlerin devreye girmesi için `docker compose restart rag-backend` gerekir.

**Testler:** `rag_webapp/backend/tests/` altında 11 dosyada pytest ile **73 test** toplanır — tool'lar (arama, listeleme, sayım, özetleme, cache), sohbet yönetimi, kota, geri bildirim, kanıt sentezi, API endpoint'leri, `domains.yml` şema doğrulaması, domain eşikleri ve retrieval metrikleri. `pytest.ini`'deki `addopts = -m "not eval"` sayesinde gerçek pgvector + Gemini gerektiren `eval` işaretli testler varsayılan koşumda atlanır.

> ✅ **Test paketi Faz C-test'te D3'e uyarlandı.** Son koşum (2026-09-02, host):
> **73 test toplandı — 72 geçti, 1 atlandı, 0 başarısız, 0 hata.**
>
> Ne yapıldı: `conftest.py`'ye `kullanicilar` tablosu + kalıcı test kullanıcısı
> fixture'ı + auth `dependency_override` eklendi (`user_id` imzaları ve cookie'li
> `/sohbet*` çağrıları artık karşılanıyor); `test_sohbet_yonetimi.py` ve
> `test_ozetleme.py` yeni imzalara göre düzeltildi; ölü Bearer admin akışıyla
> birlikte `test_admin_ayarlar.py` silindi ve `test_api_endpoints.py`'deki Bearer
> testleri çıkarıldı; `test_kanit_sentezi.py` (3 test) eklendi. Toplanan sayının
> 79 → 73'e düşmesi bu silmelerden kaynaklanıyor, kayıp değil.
>
> **1 atlanan test:** `test_ozetleme.py:52` — `oncul_kaynagi_ozetle_async` artık
> pozisyon numarası değil başlıktan çıkarılmış bir **ipucu string'i** alıyor; test
> eski imzaya göre yazılmıştı, gerekçesiyle `@pytest.mark.skip` edildi.
> Ayrıntı: **`FAZ_C_TEST_OZET.md` §0**.
>
> Ayrıca `requirements.txt`'e D3 ile `bcrypt` eklendi; host'tan koşuyorsan sanal
> ortamda kurulu olması gerekir.

```bash
cd rag_webapp/backend && pytest
```

`tests/test_metrics.py` **yalnızca host'tan** çalışır: `golden_eval` paketini import eder, `Dockerfile` ise imaja yalnızca `main.py` / `core/` / `auth/` / `chat/` / `documents/` / `images/` / `admin/` / `pytest.ini` / `tests/` kopyalar — `golden_eval/` imaja **girmez** (F2 modülerleştirmesinde `COPY tools.py`/`config.py`/`domain_schema.py` satırlarının yerini paket kopyaları aldı, `golden_eval` yine dışarıda bırakıldı). Yani `docker compose exec rag-backend pytest` bu dosyada import hatası verir — metrik testleri host'taki sanal ortamdan koşulmalıdır.

#### Ayarlar Paneli (D3 sonrası)

Panel artık ayrı bir "admin girişi" değil: sol panelin altındaki **profil menüsünden** `⚙ Settings` ile açılır ve sekme listesi kullanıcının yetkisine göre çizilir (`GET /ben` → `is_admin`).

*Her kullanıcıya açık:*

| Sekme | İçerik |
|---|---|
| **General** | Ad / soyad (`PUT /ben`) ve tema tercihi (Light / Dark / System) |
| **Account** | Kullanıcının kendi son 10 girişi (zaman, IP, cihaz). Admin ise ayrıca **tüm hesapların listesi**: doğrulama/aktiflik durumu ve hesap askıya alma (onay modallı) |
| **Usage** | Kullanıcının kendi günlük kotası ve son 30 günlük kullanımı |

*Yalnızca `is_admin` olan hesapta görünen sekmeler:*

| Sekme | İçerik |
|---|---|
| **Cache** | Cache özeti (toplam kayıt, en eski/en yeni), son kayıtların listesi, tek tek veya toplu silme (onay modallı) |
| **Domains** | Databricks Volume'deki `domains.yml`'i doğrudan düzenleme; kaydetmeden önce hem YAML sözdizimi hem `domain_schema.py` şeması (kaynak tipi, zorunlu alanlar, eşik aralığı) doğrulanır, hata mesajı panelde gösterilir |
| **Feedback** | Son geri bildirimler (soru + cevap + yorum), beğenmeme eşiği uyarısı, araç bazlı beğenmeme oranı |

Sekme listesi frontend'de sadece **görünürlük** kararıdır; asıl yetki kontrolü backend'de `Depends(admin_kullanici_dogrula)` ile yapılır — admin olmayan bir kullanıcı endpoint'i doğrudan çağırsa 403 alır.

#### Klavye Kısayolları

| İşlem | Kısayol |
|---|---|
| Mesaj gönder | `Enter` |
| Yeni satır | `Shift + Enter` |
| Geçmiş mesajlarda gez | `↑` / `↓` |
| Sohbet ara | `Ctrl + K` |
| Yeni sohbet | `Ctrl + Shift + O` |
| Açık pencereyi kapat | `Esc` |
| Kısayol listesini göster | `?` |

**Frontend (`index.html`)** — build adımı olmayan tek dosyalık arayüz (yalnızca iki CDN bağımlılığı: markdown için `marked`, sanitizasyon için `DOMPurify`):

- **Giriş akışı (D3):** uygulama açılırken `GET /ben` ile oturum yoklanır; oturum yoksa sidebar ve sohbet alanı gizlenip **auth ekranı** gösterilir. Ekran tek bileşende üç modda çalışır — giriş, kayıt (ad, soyad, doğum tarihi, ülke, e-posta, şifre) ve şifre sıfırlama — artı "Google ile devam et". Doğrulama/sıfırlama linklerinden dönen `?dogrulama_basarili=1`, `?sifre_sifirla=<token>`, `?google_hata=1` query parametreleri açılışta okunup ilgili ekran/mesaj gösterilir.
- **E-posta doğrulama şeridi:** hesabı doğrulanmamış kullanıcıya sohbetin üstünde sarı bir uyarı şeridi ve "Tekrar Gönder" butonu çıkar (soru sormak backend'de zaten 403).
- **Domain seçici (D1):** başlıkta "Tüm Alanlar" + `GET /domainler`'den gelen domain'ler; seçim `localStorage`'da saklanır ve her soruya `aktif_domain` olarak eklenir.
- **Profil menüsü:** sol panelin altında avatar + ad; menüden `⚙ Settings` ve `↪ Log out`. (`🌐 Language` ve `❓ Get help` butonları şu an yer tutucu — bağlı bir işlevleri yok.)
- **Sohbet yönetimi:** sol panelde sohbet listesi (yalnızca kendi sohbetleri), "+ Yeni Sohbet", sohbet listesinde başlığa göre arama (`Ctrl + K` arama kutusuna odaklanır), sohbet adını değiştirme ve silme (onay modallı).
- **Mesajlaşma:** SSE ile token token akan cevaplar, çalışan araçların canlı rozeti, markdown render, kaynak linkleri, "✓ Doğrula" butonu, 👍/👎 geri bildirim.
- **Mesaj düzenleme:** kullanıcı mesajındaki "✎ Düzenle" ile mesaj ve sonrası silinir, düzenlenen metin yeniden gönderilir.
- **Erişilebilirlik:** `role` / `aria-label` / `aria-modal` işaretlemeleri, modallarda `Tab` ile odak hapsi, `Esc` ile öncelik sırasına göre kapatma, modal kapanınca odağın tetikleyen elemana dönmesi, `role="status"` canlı bölge ile ekran okuyucu duyuruları.
- **XSS koruması:** LLM'den gelen cevap metni doğrudan `innerHTML`'e yazılmaz; `DOMPurify.sanitize(marked.parse(...))` zincirinden geçirilir. Bu hem tamamlanmış cevaplarda hem de token token akan canlı metinde uygulanır.
- **Tema:** Light / Dark / System; `localStorage`'da tutulur ve admin ayarlarıyla senkronize edilir.
- **Kota göstergesi:** sol panelde günlük kalan istek sayısı progress bar'ı (global kota).
- **Cookie tabanlı oturum:** `API_BASE`'e giden her `fetch` global bir sarmalayıcıdan geçer ve `credentials: "include"` alır; `Authorization` header'ı kullanılmaz.
- Talimat metni ve tema gibi tercihler `localStorage`'da saklanır.

### Retrieval Değerlendirmesi (`golden_eval/`)

> Bu bölüm **araç referansıdır**: hangi modül ne yapar, hangi bayrak ne işe yarar. Faz C-revize'de yapılan ölçümlerin sonuçları, sayıları ve verilen kararların gerekçeleri (eşik kalibrasyonu, eval set genişlemesi, faithfulness/relevancy, HyDE A/B) ayrı bir belgede: **`FAZ_C_REVIZE_OZET.md`**.
>
> `golden_eval` **agent davranışını ölçmez** (bilinçli olarak `main.py`'yi import etmez). Agent tarafının PASS/FAIL doğrulaması Faz C-test'te **canlı sistem üzerinde**, 7 kategorilik bir test kampanyasıyla yapıldı (adversarial, karşılaştırmalı, dal-spesifik, zamansal, çelişen kanıt, negatif/sparse-gate, çok-turlu): **`FAZ_C_TEST_OZET.md` Bölüm B**.

Retrieval kalitesi "iyi görünüyor" ile değil, ölçülerek takip edilir. Faz C-revize'den (C-R2) beri git'te dondurulmuş **birleşik** bir golden set var — `golden_set.jsonl`, **296 soru** (271 pozitif):

| Küme | ID öneki | Soru | Ne zaman |
|---|---|---|---|
| `ai_tech` | `at_` | **109** | Faz A0 |
| `engineering` | `eng_` | **40** | Faz B4 |
| `engineering` — dal bazlı (5 daldan 10'ar: yazilim / robotik_mekatronik / malzeme / elektrik_elektronik / bilgisayar_muhendisligi) | `eng_{dal}_` | **50** | Faz C-revize |
| `tip` | `tip_` | **91** | Faz B0 |
| çapraz-domain (`domain = null`, `domain_cifti` ile iki domain birden) | `cross_` | **6** | Faz C-revize |

Tip dağılımı: 120 lexical · 119 semantic · 32 multi_doc · 25 negative. Domain başına ayrı koşum için `golden_set_engineering.jsonl` / `golden_set_tip.jsonl` de duruyor.

> **ID önekleri kozmetik değil.** `retriever_runner.py`'deki eval embed cache soru ID'sini anahtar olarak kullanıyor; setler birleştirilirken üç dosyada da `q001` bulunduğu için önek olmadan `ai_tech`'in `q001`'i `tip`'in `q001`'inin embedding'ini okuyacaktı ve ölçüm sessizce bozulacaktı.

Negatif sorular korpusta karşılığı olmayan sorulardır — doğru davranışın *boş dönmek* olduğu durumları ölçer. Genel ortalamalar negatifler hariç tutularak alınır (negatifler recall/nDCG'yi yapay şişirir, MRR'yi yapay düşürür).

| Modül | İş |
|---|---|
| `metrics.py` | MRR, recall@k, precision@k, hit@k, nDCG@k, boş dönme oranı. Saf fonksiyonlar — DB/LLM/ağ bilmez, mock gerektirmez. Chunk'lar makale seviyesine indirilir (sıra korunarak tekilleştirme), yoksa tek makalenin 4 chunk'ı top-8'in yarısını yer ve metrik anlamını yitirir |
| `retriever_runner.py` | Golden set'i gerçek pgvector index'inde koşturur. `main.py`'yi **import etmez** (FastAPI app + agent'ı ayağa kaldırmaya gerek yok); konteyner içi/host farkını `/.dockerenv` ile ayırıp portu (5433) kendisi seçer. C1/C2'den beri hibrit ve rerank yollarını kopyalamıyor, `tools.py`'deki `_sparse_ara` / `_rrf_birlestir` / `_rerank_ile_sirala` / `domain_hibrit_ayarini_getir` / `domain_rerank_ayarini_getir` fonksiyonlarını **doğrudan import eder** — eval ile production senkron kalsın diye — ve `domain_esiklerini_yukle()`'yi elle bir kez çağırır (startup event'i olmadığı için cache boş kalmasın). Katman sırası da `makale_ara` ile aynıdır: adaylar toplanır (dense ya da dense+RRF) → rerank → **en son** `top_k`'ya kırpılır |
| `run_eval.py` | CLI: rapor üretir, baseline yazar/karşılaştırır, `--gate` ile eşik altına düşerse exit code 1 verir |
| `esik_sweep.py` | Eşik adaylarını karşılaştırır. Her soru için pgvector'a **bir kez** gidilir (`esik=0.0`), adaylar bu ham skorlar üzerinde Python'da filtrelenir — 8×109 retrieval yerine 109 retrieval |
| `soru_uret.py` | Golden set **taslağı** üretir; çıktı doğrudan kullanılmaz, elle gözden geçirilir. `--domain` ile tek bir domain'den örnekler (filtresiz örnekleme ai_tech ağırlığı yüzünden engineering'i neredeyse hiç seçmiyordu), `--metin-uzunluk` ile LLM'e verilen karakter sayısını ayarlar (akademik makalelerde ilk ~2000 karakter yazar/kurum bilgisiyle dolu). İki prompt şablonu var — `PROMPT_HABER` ve `PROMPT_AKADEMIK` — ve `domain == "engineering"` ise akademik şablon **otomatik** seçilir: araştırmacı bir makaleyi yöntem/teknik terimle arar, "olay" ile değil |
| `kontaminasyon_analizi.py` | Domain filtresi **yokken** top-10 sonucun ne kadarının yanlış domain'den geldiğini doğrudan sayar (tip bazında: toplam slot, yabancı slot, oran, en az bir yabancı sonuç alan soru sayısı). recall/precision bunu ancak dolaylı gösteriyordu. Mevcut retrieval koduna dokunmaz, `retriever_runner`'ın index'ini kullanarak kendi retrieval'ını yapar. C-revize'de hardcoded `"engineering"` yerine dinamik domain listesiyle çalışır hâle geldi |
| `capraz_domain_uret.py` | (C-revize) İki domain'i birden gerektiren soru **taslağı** üretir: rastgele domain çiftleri seçip her aday için LLM ile alaka kontrolü yapar. 60 denemeden 6 kabul (%10) — rastgele iki domain'in kesişiminde çoğu zaman anlamlı soru yoktur |
| `faithfulness_eval.py` | (C-revize) Sadakat (halüsinasyon) ve answer relevancy değerlendirme prompt'ları + fonksiyonları. Production'daki `chat/service.py` → `sadakat_kontrolu` **ayrı bırakıldı**: o, kullanıcının "doğrula" komutuyla tetiklediği canlı yol; bu, toplu/otomatik değerlendirme katmanı |
| `faithfulness_run.py` | (C-revize) Toplu koşucu CLI (`--domain`, `--n`, `--top-k`, `--cikti`). Gerçek chunk metnini `retrieve_et(metin_de_dondur=True)` ile alır. **Uyarı:** agent'ın "çok-konulu sorguları ayrı ayrı ara" kuralını uygulamaz, tek birleşik sorgu atar — çapraz-domain sonuçları bu yüzden production'ı temsil etmez |
| `tekil_sorgu_incele.py` | (C-revize) Tek bir sorgunun ya da `--ids` ile verilen soru kümesinin retrieval çıktısını (skorlar, dense/sparse kırılımı) elle incelemek için teşhis aracı |

**`run_eval.py` bayrakları**

| Bayrak | Varsayılan | İş |
|---|---|---|
| `--golden-set` | `golden_set.jsonl` | Koşturulacak JSONL dosyası (engineering seti için yolu ver) |
| `--top-k` | `10` | Retriever'dan kaç aday çekilsin |
| `--esik` | `None` | Cosine skor eşiği; altında kalan sonuçlar elenir. **Verilmezse** her soru kendi domain'inin `domains.yml`'deki `esik` değeriyle koşar (C-revize'de eklenen sentinel — tek bir global eşik artık üç domain için de yanlış olurdu). Sayı verilirse tüm domain'lerde o değer zorlanır |
| `--baseline-kaydet` | kapalı | Özet metrikleri `baselines/<tarih>_<etiket>_baseline.json` olarak dondurur |
| `--karsilastir <yol>` | — | Verilen baseline dosyasıyla metrik metrik delta tablosu basar |
| `--domain-filtresiz` | kapalı | Golden set kayıtlarındaki `domain` etiketini yok sayar, filtresiz/karma korpus retrieval yapar (B4-0, B4-1 ölçümleri için) |
| `--etiket <ad>` | — | Baseline dosya adına eklenir (örn. `c1-engineering-oto`) |
| `--hibrit-mod {dense,hibrit,otomatik}` | `dense` | C1 arama modu. `dense` = dense-only; `hibrit` = tüm sorularda **zorla** dense+BM25/RRF; `otomatik` = `domains.yml`'deki `hibrit_kullan` bayrağına göre domain başına karar |
| `--rerank-mod {kapali,acik,otomatik}` | `kapali` | C2 rerank modu. `kapali` = rerank yok; `acik` = tüm sorularda **zorla** cross-encoder rerank; `otomatik` = `domains.yml`'deki `rerank_kullan` bayrağına göre domain başına karar |
| `--hyde` | kapalı | (C-revize) Soru yerine, sorudan üretilen **hipotetik cevabın** embedding'iyle arar. Ölçüm amaçlı; production'da **yok** — A/B sonucu net kazanç vermediği için entegre edilmedi (bkz. `FAZ_C_REVIZE_OZET.md` §6). Embed cache anahtarı `{soru_id}:hyde` olarak ayrıdır |
| `--gate <deger>` | — | `recall@5` bu değerin altındaysa exit code 1 (regresyon kapısı) |
| `--detay` | kapalı | `recall@5 = 0` olan başarısız soruları beklenen/dönen linkler ve skorlarla listeler |

`otomatik` modlar production'daki davranışın **birebir taklididir**: her soru, kendi domain'inin `domains.yml`'deki bayraklarıyla koşar. Bir katmanın etkisini yalıtarak ölçmek için `hibrit`/`acik` (zorla) modları kullanılır.

```bash
cd rag_webapp/backend
python -m golden_eval.run_eval                                        # rapor (ai_tech, dense)
python -m golden_eval.run_eval --golden-set golden_eval/golden_set_engineering.jsonl \
       --hibrit-mod hibrit --rerank-mod acik \
       --etiket c2-engineering-rerank --baseline-kaydet                # C2 etkisini yalıtarak ölç
python -m golden_eval.run_eval --hibrit-mod otomatik --rerank-mod otomatik \
       --etiket c2-aitech-oto --baseline-kaydet                        # production davranışı
python -m golden_eval.run_eval --gate 0.75                            # regresyon kapısı
python -m golden_eval.esik_sweep --domain engineering                  # tek domain için eşik taraması
python -m golden_eval.kontaminasyon_analizi                           # domain karışması ölçümü
python -m golden_eval.faithfulness_run --domain tip --n 90 \
       --cikti golden_eval/faithfulness_tip.json                      # sadakat + relevancy toplu ölçüm
python -m golden_eval.tekil_sorgu_incele --ids eng_q018,tip_q004      # tek soru teşhisi
```

> `--karsilastir` yolu **`golden_eval/baselines/...`** ile başlar (backend kökünden koşulduğunda). `eval/baselines/...` diye bir dizin yok.

**Güncel baseline** (2026-08-31 itibarıyla referans alınan koşum):

| Baseline dosyası | Set | Mod | recall@5 | MRR | precision@5 | nDCG@5 | boş dönme |
|---|---|---|---|---|---|---|---|
| `2026-08-30_esik-07-296-set` | `golden_set.jsonl` (296 soru, 4 küme) | domain-özel eşik (`--esik` verilmedi) + hibrit/rerank **otomatik** | **0.9440** | **0.9121** | 0.6449 | 0.9093 | **0.88** |

Faz C-revize'de yapılan eşik kalibrasyonu sonrası domain eşikleri: `ai_tech` 0.6 (değişmedi), `engineering` **0.5 → 0.7**, `tip` **0.5 → 0.7**. Takas ölçülerek verildi — recall kaybı ~%4–8'e karşılık boş dönme oranı %80–92; kontaminasyon analizi de negatif sorulardaki yabancı-domain sızıntısını %58.40'tan %0.00'a düşürdü. Gerekçenin tamamı: **`FAZ_C_REVIZE_OZET.md` §2**.

**Faz C baseline'ları** (2026-08-17, `esik=0.5`, `top_k=10` — tarihsel karşılaştırma için duruyor):

| Baseline dosyası | Set | Mod | recall@5 | MRR | precision@5 | nDCG@5 |
|---|---|---|---|---|---|---|
| `2026-08-17_c2-aitech-oto` | `golden_set.jsonl` (ai_tech) | hibrit + rerank **otomatik** → ikisi de kapalı | 0.9787 | 0.9184 | 0.2287 | 0.9284 |
| `2026-08-17_c2-engineering-rerank` | `golden_set_engineering.jsonl` | hibrit + rerank **zorla açık** | 0.5667 | 0.5905 | 0.3781 | 0.5688 |
| `2026-08-17_c1-engineering-oto` | `golden_set_engineering.jsonl` | hibrit otomatik (açık), rerank yok | 0.5381 | 0.3479 | 0.1900 | 0.3763 |
| `2026-08-16_b4-4b-v2` | `golden_set_engineering.jsonl` | dense-only (C öncesi) | 0.1000 | 0.1343 | 0.0948 | — |

engineering hattının özeti: **recall@5 0.10 → 0.54** (C1, doğru makaleyi aday havuzuna sokmak) → **MRR 0.35 → 0.59 ve precision@5 0.19 → 0.38** (C2, aday havuzu içinde doğru sırayı kurmak). ai_tech tarafında her iki bayrak da kapalı olduğu için ölçüm B4'ten beri değişmedi — C fazı bu domain'de sıfır regresyon getirdi.

Faz A0'ın ilk baseline'ı (`baselines/2026-08-11_baseline.json`, dense-only, `SentenceSplitter(1024, 200)`) karşılaştırma için duruyor: recall@5 = 0.9309, MRR = 0.9011.

Eval prod veritabanına (`articles_vectordb`) bağlanır, test şemasına değil — host makineden çalıştırırken bağlantı `EVAL_DB_HOST` / `EVAL_DB_PORT` ile ezilebilir (varsayılan `localhost:5433`).

> **Korpus büyüklüğü zamanla değişir.** Bu belgede korpustaki makale sayısı sabit yazılmaz; ölçümleri yorumlarken güncel dağılımı doğrudan sorgula:
> ```sql
> SELECT metadata_->>'domain' AS domain, COUNT(DISTINCT metadata_->>'link') AS makale
> FROM data_article_embeddings GROUP BY 1 ORDER BY 2 DESC;
> ```
> Faz B4 sırasında (2026-08-16) engineering korpusu ai_tech'in yaklaşık üçte biri kadardı; `soru_uret.py`'nin `--domain` bayrağı da bu dengesizlik yüzünden eklendi.

---

## Çalıştırma

### 1) Repoyu klonla

```bash
git clone <repo-url>
cd ArticlesPipeline
```

### 2) `.env` dosyalarını oluştur

Şablonlar repoda mevcut; kopyalayıp doldur:

```bash
cp airflow-docker/.env.example airflow-docker/.env
cp rag_webapp/backend/.env.example rag_webapp/backend/.env
```

> ⚠ `rag_webapp/backend/.env.example` Faz D3'te güncellenmedi: `GOOGLE_*`, `BREVO_*`, `FRONTEND_BASE_URL`, `KULLANICI_TOKEN_SURESI_SANIYE` ve `KULLANICI_GUNLUK_SORU_LIMITI` şablonda **yok**. Aşağıdaki tablolar gerçek kaynağı — `core/config.py` (F2 öncesi `config.py`) — yansıtır; şablonu kopyaladıktan sonra eksik satırları elle ekle.

`rag_webapp/backend/.env` — tamamı `core/config.py` tarafından okunur:

*Zorunlu*

| Değişken | Açıklama |
|---|---|
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey adresinden alınır. **Sadece embedding** için kullanılır (ücretli/paid tier anahtar) |
| `DATABRICKS_HOST` | Workspace host'u (Domains sekmesi için) |
| `DATABRICKS_TOKEN` | Databricks personal access token (Domains sekmesi için) |
| `ALLOWED_ORIGINS` | Arayüzün servis edildiği origin, örn. `http://localhost:5500`. **D3'ten beri fiilen zorunlu:** oturum cookie'si `credentials: "include"` ile taşındığı için origin listede yoksa giriş çalışmaz |
| `BREVO_API_KEY` · `BREVO_GONDEREN_EPOSTA` | E-posta doğrulama ve şifre sıfırlama linklerini gönderen Brevo hesabı. Tanımsızsa kayıt akışı çalışır ama doğrulama e-postası gitmez — ve **e-postası doğrulanmamış kullanıcı soru soramaz** |

*Google ile giriş için (kullanmayacaksan boş bırakılabilir — "Google ile devam et" butonu çalışmaz, e-posta+şifre akışı etkilenmez)*

| Değişken | Açıklama |
|---|---|
| `GOOGLE_CLIENT_ID` · `GOOGLE_CLIENT_SECRET` | Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client ID (Web application) |
| `GOOGLE_REDIRECT_URI` | Backend'in callback adresi, örn. `http://localhost:8001/google-callback`. Google Console'daki "Authorized redirect URIs" ile **birebir aynı** olmalı |
| `FRONTEND_BASE_URL` | OAuth ve e-posta linklerinin geri döneceği arayüz adresi (varsayılan `http://localhost:5500/index.html`) |

*Opsiyonel — varsayılanı `core/config.py`'de*

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `GEMINI_LLM_API_KEY` | `GEMINI_API_KEY` | **Sadece agent/LLM çağrıları** için kullanılan ayrı anahtar (ücretsiz tier yeterli). Verilmezse `GEMINI_API_KEY`'e düşer — tek anahtarla da çalışır, ama o zaman cevap üretimi ücretli embedding kotasını paylaşır |
| `ADMIN_PASSWORD` | — | **Eski** Bearer admin akışının şifresi. D3'ten beri admin yetkisi `kullanicilar.is_admin` bayrağından geliyor; bu değişkeni yalnızca ölü `/admin/giris` akışı ve testler okuyor |
| `KULLANICI_TOKEN_SURESI_SANIYE` | `604800` (7 gün) | Kullanıcı oturum cookie'sinin ömrü |
| `KULLANICI_GUNLUK_SORU_LIMITI` | `50` | Kullanıcı başına günlük soru kotası |
| `PG_HOST` / `PG_PORT` / `PG_DB` / `PG_USER` / `PG_PASSWORD` | `pgvector` / `5432` / `articles_vectordb` / `rag_user` / `rag_password` | pgvector bağlantısı |
| `VECTOR_TABLE_NAME` | `article_embeddings` | LlamaIndex vektör tablosu (fiziksel tablo adı `data_` ön ekiyle oluşur) |
| `GEMINI_MODEL` | `gemini-3.1-flash-lite` | Agent'ın LLM'i |
| `GEMINI_EMBED_MODEL` / `GEMINI_EMBED_DIM` | `gemini-embedding-001` / `3072` | Embedding modeli ve boyutu (DAG'deki değerle aynı olmalı) |
| `GEMINI_GUNLUK_LIMIT` | `500` | Günlük istek kotası (RPD) |
| `ADMIN_TOKEN_SURESI_SANIYE` | `86400` | Admin oturum ömrü |
| `DOMAINS_YML_YOLU` | `/Volumes/workspace/default/config_domain/domains.yml` | Databricks Volume'deki config dosyası |

`airflow-docker/.env`:

| Değişken | Açıklama |
|---|---|
| `FERNET_KEY` | Airflow connection/variable şifreleme anahtarı (zorunlu) |
| `AIRFLOW_UID` | Linux'ta dosya sahipliği için (`id -u`); Windows/macOS'ta gerekmez |
| `AIRFLOW__API_AUTH__JWT_SECRET` | Belirtilmezse varsayılan kullanılır |
| `_AIRFLOW_WWW_USER_USERNAME` / `_AIRFLOW_WWW_USER_PASSWORD` | Varsayılan: `airflow` / `airflow` |

Ayrıca dbt için `dbt_local_project/dbt_profile/profiles.yml` dosyasını Databricks host/token bilgilerinle oluştur (bu dosya git'e girmez).

### 3) Servisleri başlat

```bash
cd airflow-docker
docker compose up -d
```

Alternatif olarak repo kökündeki kurulum scripti 2. ve 3. adımı birlikte yapar — `.env` dosyalarını şablonlardan kopyalar, boşsa `FERNET_KEY` üretir, `GEMINI_API_KEY` / `ADMIN_PASSWORD` doldurulmamışsa durur, ardından `docker compose up -d` çalıştırıp `rag-backend` sağlıklı olana kadar bekler (script hâlâ `ADMIN_PASSWORD` istiyor; D3'ten sonra bu alan işlevsiz, geçmek için herhangi bir değer yazılabilir):

```bash
./setup.sh            # Linux / macOS
.\setup.ps1           # Windows PowerShell
```

Tüm servisler healthcheck'lerle ayağa kalkar: `airflow-init` şemayı hazırlar ve admin kullanıcıyı oluşturur, diğer Airflow servisleri onun tamamlanmasını bekler; `rag-backend` ise `pgvector` sağlıklı olduktan sonra başlar ve açılışta **şema migrasyonlarını otomatik çalıştırır** — elle `psql` komutu gerekmez.

Durumu izlemek için:

```bash
docker compose ps
```

### 4) Airflow'u yapılandır

Airflow UI: http://localhost:8080 (varsayılan `airflow` / `airflow`)

- **Variable'lar:** `gemini_api_key`, `databricks_token`, `gmail_app_password`
- **Connection:** `databricks_default`
- **Databricks job'ları:** `databricks_notebooks/` altındaki üç notebook Databricks'te ayrı birer job olarak tanımlı olmalıdır. `fetch_articles_dagProject.py` bunları `job_id` ile çağırır — kendi workspace'inde job'ları oluşturduktan sonra DAG'daki `job_id` değerlerini güncelle.
- `fetch_articles_pipeline` ve `weekly_report_pipeline` DAG'ları varsayılan olarak duraklatılmış gelir; UI'dan aktifleştir.
- `domains.yml` dosyası Databricks Volume'de (`/Volumes/workspace/default/config_domain/domains.yml`) bulunmalıdır; yapısı için `rag_webapp/backend/domain_example.yml` referans alınabilir.

### 5) Arayüzü aç

Arayüzü **bir HTTP sunucusu üzerinden** servis et — `index.html`'i doğrudan çift tıklayarak (`file://`) açmak D3'ten beri çalışmaz: oturum httpOnly cookie ile taşınıyor ve `file://` sayfası `Origin: null` gönderdiği için cookie kabul edilmiyor.

```bash
cd rag_webapp/frontend
python -m http.server 5500
# tarayıcıda: http://localhost:5500/index.html
```

`.env`'de `ALLOWED_ORIGINS=http://localhost:5500` (ve `FRONTEND_BASE_URL=http://localhost:5500/index.html`) olduğundan emin ol. Arayüz backend'e `http://localhost:8001` üzerinden bağlanır; backend'in sağlığını `curl http://localhost:8001/health` ile doğrulayabilirsin.

### 6) İlk hesabı aç ve admin yetkisi ver

Arayüzdeki **Kayıt ol** formundan (ya da "Google ile devam et" ile) hesabını aç. Admin yetkisi arayüzden verilemez — `kullanicilar.is_admin` bayrağı ilk kez veritabanından elle set edilir:

```bash
docker compose exec pgvector psql -U rag_user -d articles_vectordb -c "UPDATE kullanicilar SET is_admin = TRUE, eposta_dogrulandi = TRUE WHERE email = 'senin@eposta.com';"
```

Ardından çıkış yapıp tekrar gir: ayarlar panelinde **Cache / Domains / Feedback** sekmeleri ve Account sekmesindeki kullanıcı listesi görünür hale gelir. (`eposta_dogrulandi` satırı yalnızca Brevo yapılandırılmadıysa gerekli — doğrulanmamış hesap soru soramaz.)

---

## Git'e girmeyen dosyalar

| Dosya | İçerik | Şablon |
|---|---|---|
| `airflow-docker/.env` | `FERNET_KEY` vb. | `airflow-docker/.env.example` |
| `rag_webapp/backend/.env` | `GEMINI_API_KEY`, `DATABRICKS_HOST`, `DATABRICKS_TOKEN`, `BREVO_API_KEY`, `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | `rag_webapp/backend/.env.example` (C-test'te tamamlandı: D3 değişkenleri + `BACKEND_BASE_URL`) |
| `dbt_local_project/dbt_profile/` | Databricks host/token | — |

Ayrıca `airflow-docker/logs/`, `dbt_local_project/target/`, `dbt_local_project/logs/`, `venv/`, `*.pyc`, `*.csv` ve `*.xlsx` dosyaları da git'e girmez.

---

## Bilinen açıklar ve teknik borç

Faz D3 hızlı ilerledi ve arkasında bilinen, kayıt altına alınmış bir borç bıraktı.
**Faz C-test bu tablonun 1, 2, 3, 4, 7 numaralı maddelerini ve 5-6'nın büyük kısmını
kapattı** — kanıtlı madde madde döküm: **`FAZ_C_TEST_OZET.md` Bölüm A**.

| # | Açık | Nerede | Etki |
|---|---|---|---|
| 1 | ~~Eski Bearer admin akışı ölü ama duruyor~~ | `admin/`, `index.html`, `js/admin.js`, `js/app.js` | ✅ **Kapandı (C-test)** — `admin/service.py` tamamen silindi, `admin/router.py`'den 6 ölü endpoint, `admin/schemas.py`'den 2 şema, `index.html`'den 154 satır (iki overlay bloğu), `admin.js`'den 12 ölü fonksiyon çıkarıldı. DOM id çakışması da böylece giderildi. Bkz. `FAZ_C_TEST_OZET.md` §A.5 |
| 2 | ~~Test paketi D3'e uyarlanmadı~~ | `tests/` | ✅ **Kapandı (C-test)** — 73 test toplanıyor, **72 geçiyor / 1 atlandı / 0 başarısız / 0 hata** (2026-09-02). Bkz. yukarıdaki "Testler" başlığı ve `FAZ_C_TEST_OZET.md` §A.6 |
| 3 | ~~E-posta doğrulama linki hardcoded~~ | `auth/router.py` | ✅ **Kapandı (C-test)** — iki hardcoded `localhost:8001` linki `config.BACKEND_BASE_URL`'e çevrildi (`auth/router.py:63`, `:275`). Bkz. `FAZ_C_TEST_OZET.md` §A.23 |
| 4 | ~~`.env.example` eksik~~ | `rag_webapp/backend/.env.example` | ✅ **Kapandı (C-test)** — `BREVO_*`, `GOOGLE_*`, `FRONTEND_BASE_URL`, kullanıcı kotası değişkenleri + yeni `BACKEND_BASE_URL` eklendi. Bkz. `FAZ_C_TEST_OZET.md` §A.21–A.22 |
| 5 | **Repoya sızmış geliştirme artıkları** — ✅ kısmen kapandı (C-test) | Silindi: `airflow-docker/cookies.txt`, `cookies2.txt`, `admin_cookie.txt`, `kul1.txt`, `kul2.txt`, `rag_webapp/frontend/python`. **Kalan:** `airflow-docker/cd`, `curl`, `docker`, `image-7/12/14/19.png` | Cookie/oturum dosyalarının beşi de silindi ve `.gitignore`'a alındı (`*cookie*.txt`, `cookies*.txt`); `apikey.txt` untrack edildi; 17 `image-*.png` silindi. **Hâlâ takipli:** üç adet 0 baytlık kabuk-adı artığı (`cd`, `curl`, `docker`) ve 4 ekran görüntüsü. Bkz. `FAZ_C_TEST_OZET.md` §A.1–A.4, §A.24 |
| 6 | **`airflow.cfg` git'te ve içinde gerçek anahtar var** — ✅ untrack edildi (C-test), ⚠ **rotate hâlâ gerekli** | `airflow-docker/config/airflow.cfg` | Dosya `HEAD`'den çıkarıldı ve `.gitignore:5`'e alındı, ama `fernet_key` + `secret_key` **git geçmişinde duruyor** — metadata DB'deki tüm Connection/Variable şifrelerinin anahtarı olduğu için **anahtar rotasyonu ayrı bir iş olarak açık**. `Yeni Text Document.txt` de diskte (takipsiz) açık Databricks token'ı ve Gemini anahtarı taşıyor |
| 7 | ~~Agent prompt'unda var olmayan araç~~ | `chat/tools.py`, `makaleleri_ozetle` açıklaması | ✅ **Kapandı (C-test)** — prompt `belirli_makaleleri_ozetle` yerine `oncul_kaynagi_ozetle`'ye yönlendiriyor. Aynı temizlikte `TOOL_ETIKETLERI` de 4 → 8 anahtara tamamlandı. Ölü `belirli_makaleleri_ozetle_async` **fonksiyonunun kendisi** hâlâ duruyor (`chat/tools.py:123`), ama artık hiçbir yerden referans almıyor |
| 8 | **Airflow DAG'leri `config.py` kapsamı dışında** | `airflow-docker/dags/` | Databricks host/http_path, pgvector şifresi ve Gemini model adı hâlâ DAG içinde hardcoded; backend'deki merkezileştirme oraya uygulanmadı. (C-test'te yalnızca `weekly_report_dag.py`'ye `on_failure_callback` eklendi — hata bildirimi boşluğu kapandı) |

Daha uzun/ham hâli: `BULGULAR.md` (bulgular) ve `Continue.md` (karar ve sıra notu).
Kapatılan maddelerin kanıtlı dökümü ve C-test'te **yeni bulunup düzeltilen** bug'lar
(agent'a tarih enjeksiyonu, `makaleleri_listele` güvenlik sınırı):
**`FAZ_C_TEST_OZET.md`**.

---

## Teknoloji Yığını

Apache Airflow 3.3 · Databricks (Jobs + SQL Warehouse + Volumes/Files API) · dbt-databricks · PostgreSQL + pgvector + full-text search (`tsvector`/GIN, BM25 + RRF hibrit) · LlamaIndex · Google Gemini · sentence-transformers (CPU torch, `bge-reranker-v2-m3` cross-encoder) · FastAPI (SSE streaming, cookie oturumu) · pydantic · bcrypt · Google OAuth 2.0 · Brevo (transactional e-posta) · feedparser + BeautifulSoup · arXiv Atom API · pdfplumber · pandas · pytest · Docker Compose · Power BI
