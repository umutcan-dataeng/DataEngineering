# ArticlesPipeline

Makale toplama → dönüştürme → embedding → RAG (soru-cevap) uçtan uca veri mühendisliği projesi.

İçerik iki ayrı kanaldan toplanır — **RSS + scraping** (haber siteleri) ve **arXiv API + PDF parse** (akademik makaleler) — Databricks'te `raw_articles`'a yazılır, dbt ile modellenir, Gemini embedding'leri `pgvector`'a yazılır ve FastAPI tabanlı bir **agent** (tool-calling) üzerinden sorgulanır. Retrieval kalitesi elle etiketlenmiş bir **golden set** ile ölçülür, retrieval eşiği domain bazında kalibre edilir. Sohbetler kalıcı olarak saklanır, cevaplar token bazında stream edilir, kullanıcı geri bildirimi ve sistem kullanımı bir admin panelinden izlenir. Airflow akışı orkestre eder, haftalık özet e-postası atar; Power BI panosu raporlar.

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
   ▲ admin paneli "Domains" sekmesinden düzenlenir (Files API) ─── rag-backend
   ▲ hem ingestion notebook'ları hem backend (domain eşikleri) bu tek dosyayı okur

daily_article_counts ──► Power BI (article_pipeline_dashboard.pbix)

pgvector (articles_vectordb) ──► rag_webapp
   ├─ data_article_embeddings   # chunk + vektör (LlamaIndex yönetir)
   ├─ conversations / messages  # kalıcı sohbet geçmişi, kaynaklar, araçlar, geri bildirim
   ├─ genel_cache               # özet cache'i
   ├─ gunluk_kullanim           # webapp'in günlük istek + token sayacı
   ├─ gemini_kota_kullanim      # embed DAG'ının günlük RPD sayacı (Pasifik günü)
   ├─ istek_loglari             # anlık RPM hesabı
   ├─ admin_giris_loglari       # admin giriş geçmişi (cihaz/konum)
   └─ sistem_ayarlari           # isim, tema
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
│   ├── backend/
│   │   ├── main.py           # FastAPI + agent + tüm endpoint'ler
│   │   ├── tools.py          # agent tool'ları + veritabanı/şema katmanı + domain eşikleri
│   │   ├── config.py         # TÜM ortam değişkenleri tek noktada
│   │   ├── domain_schema.py  # domains.yml pydantic şeması (kaydetme anında doğrulama)
│   │   ├── domain_example.yml# domains.yml referans örneği (production'a bağlı değil)
│   │   ├── golden_eval/      # retrieval kalite ölçümü (golden set, metrikler, eşik sweep)
│   │   │   ├── golden_set.jsonl        # 109 elle etiketli soru (dondurulmuş)
│   │   │   ├── metrics.py              # MRR / recall / precision / hit / nDCG — saf fonksiyonlar
│   │   │   ├── retriever_runner.py     # golden set'i gerçek pgvector index'inde koşturur
│   │   │   ├── run_eval.py             # CLI: rapor + baseline yaz/karşılaştır/gate
│   │   │   ├── esik_sweep.py           # eşik adaylarını tek retrieval ile karşılaştırır
│   │   │   ├── soru_uret.py            # golden set TASLAĞI üretir (elle gözden geçirilir)
│   │   │   └── baselines/              # dondurulmuş metrik anlık görüntüleri
│   │   ├── requirements.txt
│   │   ├── Dockerfile
│   │   ├── pytest.ini
│   │   ├── .env.example
│   │   └── tests/            # pytest (79 test)
│   └── frontend/index.html   # tek dosyalık sohbet arayüzü + admin paneli
│
├── setup.sh / setup.ps1      # .env kopyalama + FERNET_KEY üretimi + compose up
└── article_pipeline_dashboard.pbix
```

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
- **`doc_type`'a göre chunking politikası.** `abstract_only` → hiç bölünmez (tek chunk). `news` → `SentenceSplitter(1024, 200)` (A0 baseline'ı bu ayarla ölçüldü). `full_paper` → `SentenceSplitter(2048, 200)`; RPD darboğazı yüzünden (her chunk bir istek) makale başına chunk sayısını yarıya indirir. Makale başına üst sınır **50 chunk**.
- **Kota koruması.** TPM için **kayan pencere** (son 60sn'de gerçekten gönderilen token; sabit pencere Gemini'nin rolling penceresiyle hizalanmıyordu), güvenli sınır 15.000 token. Alt gruplar hem token hem chunk sayısıyla sınırlı (≤6 chunk). RPD sayacı `gemini_kota_kullanim` tablosunda **kalıcı** tutulur (Pasifik günü); 800/1000'e ulaşınca iş hata vermeden durur, kalan makaleler idempotency sayesinde ertesi gün kaldığı yerden devam eder. 429'larda Gemini'nin önerdiği `retry in Xs` süresi okunur, günlük kota tükendiyse beklemek yerine iş tamamen durdurulur.

`full_paper` makaleler **tek tek**, `news`/`abstract_only` **5'li gruplar** halinde işlenir. Her chunk'a `chunk_index` / `toplam_chunk` / `content_hash` / `embed_model_version` / `source_type` / `doc_type` / `extra` metadata'sı yazılır. Çalışma sonunda Python sayacına değil **pgvector'un gerçek durumuna** bakan bir özet rapor basılır: tam / kısmi / hiç işlenemeyen makale sayıları.

`backfill_metadata_a1_dag.py` bu metadata alanlarını, alanlar eklenmeden önce embed edilmiş eski satırlara geriye dönük dolduran **tek seferlik** bir scripttir — DAG olarak zamanlanmaz, elle çalıştırılır.

Gerekli Airflow **Variable**'ları: `gemini_api_key`, `databricks_token`, `gmail_app_password`. Gerekli **connection**: `databricks_default`.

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
| `makale_ara` | Anlam bazlı arama (`similarity_top_k=8`). Skor eşiği **domain'e göre** okunur (`domains.yml` → `esik`, tanımsızsa 0.5). `domain` / `source` filtreleri LlamaIndex `MetadataFilters` (`CONTAINS`, `AND`) ile **retriever'a** verilir — sonuçlar çekildikten sonra Python'da elenmez |
| `makaleleri_listele` | Kronolojik listeleme; `n` / tarih aralığı / domain / source filtreleri |
| `makale_sayisi` | Kriterlere uyan makale sayısı (tarih, domain, source, konu) |
| `makaleleri_ozetle` | Hiyerarşik özet (chunk → makale); ≤20 makalede tam güç, üstünde hafif mod; sonuçlar `genel_cache`'te saklanır |
| `oncul_kaynagi_ozetle` | Sohbette **en son gösterilen** kaynak listesinden pozisyon numarasıyla özetleme ("ilkini özetle" → `konumlar=[1]`) |

Cevapla birlikte hangi tool'ların çalıştığı da (`kullanilan_toollar`) döner ve arayüzde rozet olarak gösterilir; bu bilgi `messages.araclar` sütununda saklanır ve araç bazlı geri bildirim istatistiğini besler.

**Endpoint'ler**

*Sohbet ve soru-cevap*

| Endpoint | İş |
|---|---|
| `POST /sor` | `{soru, gecmis, conversation_id?, kullanici_talimati?}` → `{cevap, kaynaklar, kullanilan_toollar}`. `doğrula` komutunu da bu endpoint karşılar |
| `POST /sor-stream` | Aynı girdi, SSE ile stream: `user_mesaj_id` → `tool_start` / `tool_end` → `token` → `final` (cevap, kaynaklar, araçlar, token kullanımı, `mesaj_id`). Arayüzün normal akışta kullandığı endpoint budur |
| `POST /sohbet` | Yeni sohbet açar, `conversation_id` döner |
| `GET /sohbetler` | Sohbet listesi (başlık verilmemişse ilk kullanıcı mesajının ilk 50 karakteri) |
| `GET /sohbet/{id}` | Bir sohbetin mesajları (kaynaklar, araçlar, geri bildirim dahil) |
| `PUT /sohbet/{id}/baslik` | Sohbetin adını değiştirir (maks. 100 karakter) |
| `DELETE /sohbet/{id}` | Sohbeti ve mesajlarını siler (`ON DELETE CASCADE`) |
| `DELETE /sohbet/{id}/mesaj/{message_id}/sonrasi` | Verilen mesajı ve sonrasını siler — mesaj düzenleyip yeniden gönderme akışının temeli |
| `PUT /mesaj/{message_id}/geri-bildirim` | `{tip: "begeni"\|"begenmeme", yorum?}` — geçersiz tipte 400 döner |
| `GET /kullanim-limiti` | Günlük kota: `{kullanilan, limit, kalan, sifirlanma_zamani}` |
| `GET /health` | Healthcheck (`{"status": "ok"}`) |

*Admin (bearer token gerekir, `POST /admin/giris` hariç)*

| Endpoint | İş |
|---|---|
| `POST /admin/giris` | `ADMIN_PASSWORD` ile token üretir (24 saat geçerli), girişi cihaz/konum ile loglar |
| `POST /admin/cikis` | Token'ı geçersiz kılar |
| `GET /admin/panel` | Token doğrulama probu |
| `GET /admin/ayarlar` · `PUT /admin/ayarlar` | `isim` ve `tema` sistem ayarları |
| `GET /admin/girisler` | Son 5 admin girişi (zaman, cihaz, konum) |
| `GET /admin/kullanim-detay` | Kota + son 30 gün istek/token + anlık RPM (son 60 saniye) |
| `GET /admin/istatistikler` | Kota + son 7 gün + cache özeti |
| `GET /admin/cache-listesi` | Son 20 cache kaydı + cache istatistiği |
| `POST /admin/cache/sil` | Tek bir cache anahtarını siler |
| `POST /admin/cache/tumunu-sil` | `genel_cache` tablosunu boşaltır |
| `GET /admin/domains-config` · `PUT /admin/domains-config` | Databricks Volume'deki `domains.yml`'i okur/yazar; yazmadan önce YAML doğrulanır (geçersizse 400, Databricks hatasında 502) |
| `GET /admin/geri-bildirimler` | Son 50 geri bildirim + beğenmeme uyarısı + araç bazlı beğenmeme oranı |

**Kalıcılık:** `conversation_id` verilirse her soru ve cevap (kaynaklar ve kullanılan araçlarla birlikte) `messages` tablosuna yazılır; sohbet yeniden açıldığında geçmiş, kaynak linkleri, araç rozetleri ve verilmiş geri bildirim geri yüklenir. Asistan cevabındaki kaynak listesi ayrıca `conversations.son_kaynaklar`'a yazılır — `oncul_kaynagi_ozetle` bunu kullanır.

**Kullanım limiti:** Her stream isteği sonunda `TokenCountingHandler` ile LLM çağrı sayısı ve toplam token `gunluk_kullanim` tablosuna eklenir. Kota günü, Gemini RPD'si gibi Pasifik saatine göre hesaplanır (`GEMINI_GUNLUK_LIMIT = 500`); sol panelde kalan kota bir progress bar ile gösterilir.

**Geri bildirim:** Her asistan cevabında 👍 / 👎 butonları vardır. 👎 seçilince isteğe bağlı bir yorum modalı açılır (atlanabilir). Admin panelinde son 24 saatteki beğenmeme sayısı eşiği (3) aşarsa uyarı çıkar; ayrıca hangi aracın hangi oranda beğenilmediği tablo halinde listelenir.

**`doğrula`:** Soru olarak `doğrula` gönderilirse (arayüzde "✓ Doğrula" butonu) son cevabın kaynaklara sadakati LLM ile denetlenir.

**`kullanici_talimati`:** Kullanıcının üslup/format tercihi (maks. 300 karakter) sistem prompt'una eklenir; çekirdek grounding kurallarını geçersiz kılamayacağı prompt'ta açıkça belirtilir.

**Şema migrasyonu:** `tools.py` içindeki `SEMA_SQL` tüm tabloları ve sonradan eklenen sütunları `CREATE TABLE IF NOT EXISTS` / `ADD COLUMN IF NOT EXISTS` ile tanımlar. `migrasyonlari_calistir()` uygulama açılışında (`@app.on_event("startup")`) çalışır — yeni bir sütun/tablo için elle `psql` komutu çalıştırmaya gerek yoktur.

**Yapılandırma (`config.py`):** Backend'in tüm ortam değişkenleri tek bir modülde toplanır; `main.py` ve `tools.py` doğrudan `os.getenv` çağırmaz, `config`'ten okur. pgvector bağlantısı (`PG_BAGLANTI`), Gemini model/boyut/kota ayarları, admin token süresi, Databricks host/token, `domains.yml` yolu, CORS listesi ve vektör tablosu adı buradan gelir. Varsayılanlar koda gömülüdür, `.env` ile ezilir.

**CORS:** `ALLOWED_ORIGINS` virgülle ayrılmış bir origin listesidir; belirtilmezse yalnızca `file://` ile açılan yerel arayüze izin verilir (tarayıcı bu durumda `Origin: null` gönderir, `config.py` bunu `file://null` anahtar kelimesiyle karşılar). Artık `allow_origins=["*"]` kullanılmıyor.

**Eşzamanlı kullanıcı izolasyonu:** Aktif sohbetin kimliği modül seviyesinde global bir değişkende değil, `contextvars.ContextVar` içinde tutulur (`tools.py` → `_aktif_conversation_id`). Her istek kendi bağlamını gördüğü için, eşzamanlı iki kullanıcının `oncul_kaynagi_ozetle` çağrıları birbirinin kaynak listesini görmez. `doğrula` komutunun kullandığı bağlam ve son cevap depoları da `conversation_id` anahtarlıdır.

**`domains.yml` şeması (`domain_schema.py`):** Admin panelinden kaydedilen YAML, Databricks'e yazılmadan önce pydantic ile doğrulanır — daha önce yalnızca sözdizimi (`yaml.safe_load`) kontrol ediliyordu, yanlış alan adı veya geçersiz `type` sessizce kaydediliyordu. Her kaynak tipinin kendi zorunlu alanı vardır: `rss_scrape` → `content_container_class`, `arxiv_api` → `arxiv_category`. Böylece hatalı bir kaynak, ingestion saatler sonra Databricks'te patladığında değil, kaydedilirken anında reddedilir. Her domain ayrıca kalibre edilmiş bir `esik` (0.0–1.0, varsayılan 0.5) taşır.

```yaml
schema_version: 1
domains:
  - name: ai_tech
    display_name: "AI & Teknoloji"
    esik: 0.5
    sources:
      - name: techcrunch_ai
        type: rss_scrape
        url: "https://techcrunch.com/category/artificial-intelligence/feed/"
        content_container_class: "entry-content"
        paragraph_class: "wp-block-paragraph"
      - name: arxiv_cs_se
        type: arxiv_api
        url: "http://export.arxiv.org/api/query"
        arxiv_category: "cs.SE"
        max_sonuc: 50
```

Domain eşikleri uygulama açılışında **bir kez** okunur (`domain_esiklerini_yukle()`) — her `makale_ara` çağrısında Databricks'e HTTP isteği atmamak için. Panelden `domains.yml` güncellenirse yeni eşiğin devreye girmesi için `docker compose restart rag-backend` gerekir.

**Testler:** `rag_webapp/backend/tests/` altında pytest ile 79 test — tool'lar (arama, listeleme, sayım, özetleme, cache), sohbet yönetimi, kota, geri bildirim, admin ayarları, API endpoint'leri, `domains.yml` şema doğrulaması, domain eşikleri ve retrieval metrikleri kapsanır.

```bash
cd rag_webapp/backend && pytest
```

#### Admin Paneli

`⚙ Admin` ile şifre girildikten sonra `🛠 Admin Paneli` açılır. Sol menüde 6 sekme vardır:

| Sekme | İçerik |
|---|---|
| **General** | İsim soyisim ve tema tercihi (Light / Dark / System); `sistem_ayarlari` tablosuna kaydedilir |
| **Account** | Son 5 admin girişi — zaman, cihaz ve konum bilgisiyle |
| **Usage** | Günlük kota durumu, son 30 günün istek/token grafiği, anlık RPM |
| **Cache** | Cache özeti (toplam kayıt, en eski/en yeni), son kayıtların listesi, tek tek veya toplu silme (onay modallı) |
| **Domains** | Databricks Volume'deki `domains.yml`'i doğrudan düzenleme; kaydetmeden önce hem YAML sözdizimi hem `domain_schema.py` şeması (kaynak tipi, zorunlu alanlar, eşik aralığı) doğrulanır, hata mesajı panelde gösterilir |
| **Feedback** | Son geri bildirimler (soru + cevap + yorum), beğenmeme eşiği uyarısı, araç bazlı beğenmeme oranı |

Token 24 saat geçerlidir; süresi dolduğunda arayüz "oturum sona erdi" modalı gösterir.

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

- **Sohbet yönetimi:** sol panelde sohbet listesi, "+ Yeni Sohbet", sohbet listesinde başlığa göre arama (`Ctrl + K` arama kutusuna odaklanır), sohbet adını değiştirme ve silme (onay modallı).
- **Mesajlaşma:** SSE ile token token akan cevaplar, çalışan araçların canlı rozeti, markdown render, kaynak linkleri, "✓ Doğrula" butonu, 👍/👎 geri bildirim.
- **Mesaj düzenleme:** kullanıcı mesajındaki "✎ Düzenle" ile mesaj ve sonrası silinir, düzenlenen metin yeniden gönderilir.
- **Erişilebilirlik:** `role` / `aria-label` / `aria-modal` işaretlemeleri, modallarda `Tab` ile odak hapsi, `Esc` ile öncelik sırasına göre kapatma, modal kapanınca odağın tetikleyen elemana dönmesi, `role="status"` canlı bölge ile ekran okuyucu duyuruları.
- **XSS koruması:** LLM'den gelen cevap metni doğrudan `innerHTML`'e yazılmaz; `DOMPurify.sanitize(marked.parse(...))` zincirinden geçirilir. Bu hem tamamlanmış cevaplarda hem de token token akan canlı metinde uygulanır.
- **Tema:** Light / Dark / System; `localStorage`'da tutulur ve admin ayarlarıyla senkronize edilir.
- **Kota göstergesi:** sol panelde günlük kalan istek sayısı progress bar'ı.
- Talimat metni ve tema gibi tercihler `localStorage`'da saklanır.

### Retrieval Değerlendirmesi (`golden_eval/`)

Retrieval kalitesi "iyi görünüyor" ile değil, ölçülerek takip edilir. `golden_set.jsonl` — elle etiketlenmiş, git'te dondurulmuş **109 soru** (94'ü pozitif, kalanı korpusta karşılığı olmayan negatif sorular; negatifler doğru davranışın *boş dönmek* olduğu durumları ölçer).

| Modül | İş |
|---|---|
| `metrics.py` | MRR, recall@k, precision@k, hit@k, nDCG@k, boş dönme oranı. Saf fonksiyonlar — DB/LLM/ağ bilmez, mock gerektirmez. Chunk'lar makale seviyesine indirilir (sıra korunarak tekilleştirme), yoksa tek makalenin 4 chunk'ı top-8'in yarısını yer ve metrik anlamını yitirir |
| `retriever_runner.py` | Golden set'i gerçek pgvector index'inde koşturur. `main.py`'yi **import etmez** (FastAPI app + agent'ı ayağa kaldırmaya gerek yok); konteyner içi/host farkını `/.dockerenv` ile ayırıp portu (5433) kendisi seçer |
| `run_eval.py` | CLI: rapor üretir, baseline yazar/karşılaştırır, `--gate` ile eşik altına düşerse başarısız olur |
| `esik_sweep.py` | Eşik adaylarını karşılaştırır. Her soru için pgvector'a **bir kez** gidilir (`esik=0.0`), adaylar bu ham skorlar üzerinde Python'da filtrelenir — 8×109 retrieval yerine 109 retrieval |
| `soru_uret.py` | Golden set **taslağı** üretir; çıktı doğrudan kullanılmaz, elle gözden geçirilir |

```bash
cd rag_webapp/backend
python -m golden_eval.run_eval                       # rapor
python -m golden_eval.run_eval --baseline-kaydet     # anlık görüntüyü dondur
python -m golden_eval.run_eval --gate 0.75           # regresyon kapısı
python -m golden_eval.esik_sweep                     # eşik adaylarını karşılaştır
```

Mevcut baseline (`baselines/2026-08-11_baseline.json`, `esik=0.5`, `top_k=10`, dense-only, `SentenceSplitter(1024, 200)`): **recall@5 = 0.9309**, MRR = 0.9011, nDCG@5 = 0.9066, boş dönme oranı = 0.0.

Eval prod veritabanına (`articles_vectordb`) bağlanır, test şemasına değil — host makineden çalıştırırken bağlantı `EVAL_DB_HOST` / `EVAL_DB_PORT` ile ezilebilir (varsayılan `localhost:5433`).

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

`rag_webapp/backend/.env` — tamamı `config.py` tarafından okunur:

*Zorunlu*

| Değişken | Açıklama |
|---|---|
| `GEMINI_API_KEY` | https://aistudio.google.com/apikey adresinden alınır |
| `ADMIN_PASSWORD` | Admin paneli giriş şifresi (tanımsızsa giriş her zaman başarısız olur) |
| `DATABRICKS_HOST` | Workspace host'u (Domains sekmesi için) |
| `DATABRICKS_TOKEN` | Databricks personal access token (Domains sekmesi için) |

*Opsiyonel — varsayılanı `config.py`'de*

| Değişken | Varsayılan | Açıklama |
|---|---|---|
| `ALLOWED_ORIGINS` | `file://null` | Virgülle ayrılmış CORS origin listesi; VPS'te örn. `https://articlespipeline.com` |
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

Alternatif olarak repo kökündeki kurulum scripti 2. ve 3. adımı birlikte yapar — `.env` dosyalarını şablonlardan kopyalar, boşsa `FERNET_KEY` üretir, `GEMINI_API_KEY` / `ADMIN_PASSWORD` doldurulmamışsa durur, ardından `docker compose up -d` çalıştırıp `rag-backend` sağlıklı olana kadar bekler:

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

`rag_webapp/frontend/index.html` dosyasını tarayıcıda aç. Arayüz backend'e `http://localhost:8001` üzerinden bağlanır; backend'in sağlığını `curl http://localhost:8001/health` ile doğrulayabilirsin.

---

## Git'e girmeyen dosyalar

| Dosya | İçerik | Şablon |
|---|---|---|
| `airflow-docker/.env` | `FERNET_KEY` vb. | `airflow-docker/.env.example` |
| `rag_webapp/backend/.env` | `GEMINI_API_KEY`, `ADMIN_PASSWORD`, `DATABRICKS_HOST`, `DATABRICKS_TOKEN` | `rag_webapp/backend/.env.example` |
| `dbt_local_project/dbt_profile/` | Databricks host/token | — |

Ayrıca `airflow-docker/logs/`, `dbt_local_project/target/`, `dbt_local_project/logs/`, `venv/`, `*.pyc`, `*.csv` ve `*.xlsx` dosyaları da git'e girmez.

---

## Teknoloji Yığını

Apache Airflow 3.3 · Databricks (Jobs + SQL Warehouse + Volumes/Files API) · dbt-databricks · PostgreSQL + pgvector · LlamaIndex · Google Gemini · FastAPI (SSE streaming) · pydantic · feedparser + BeautifulSoup · arXiv Atom API · pdfplumber · pandas · pytest · Docker Compose · Power BI
