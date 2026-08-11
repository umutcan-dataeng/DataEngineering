# ArticlesPipeline

Makale toplama → dönüştürme → embedding → RAG (soru-cevap) uçtan uca veri mühendisliği projesi.

Makaleler Databricks'te toplanır, dbt ile modellenir, Gemini embedding'leri `pgvector`'a yazılır ve FastAPI tabanlı bir **agent** (tool-calling) üzerinden sorgulanır. Sohbetler kalıcı olarak saklanır, cevaplar token bazında stream edilir, kullanıcı geri bildirimi ve sistem kullanımı bir admin panelinden izlenir. Airflow akışı orkestre eder, haftalık özet e-postası atar; Power BI panosu raporlar.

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
     daily_article_counts → Excel → Gmail (haftalık + tüm zamanlar toplamı)

Databricks Volume: /Volumes/workspace/default/config_domain/domains.yml
   ▲ admin paneli "Domains" sekmesinden düzenlenir (Files API) ─── rag-backend

daily_article_counts ──► Power BI (article_pipeline_dashboard.pbix)

pgvector (articles_vectordb) ──► rag_webapp
   ├─ data_article_embeddings   # chunk + vektör (LlamaIndex yönetir)
   ├─ conversations / messages  # kalıcı sohbet geçmişi, kaynaklar, araçlar, geri bildirim
   ├─ genel_cache               # özet cache'i
   ├─ gunluk_kullanim           # günlük istek + token sayacı
   ├─ istek_loglari             # anlık RPM hesabı
   ├─ admin_giris_loglari       # admin giriş geçmişi (cihaz/konum)
   └─ sistem_ayarlari           # isim, tema
```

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
│   ├── backend/
│   │   ├── main.py           # FastAPI + agent + tüm endpoint'ler
│   │   ├── tools.py          # agent tool'ları + veritabanı/şema katmanı
│   │   ├── config.py         # TÜM ortam değişkenleri tek noktada
│   │   ├── requirements.txt
│   │   ├── Dockerfile
│   │   ├── pytest.ini
│   │   ├── .env.example
│   │   └── tests/            # pytest (47 test)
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

**`embed_ve_kaydet`:** Databricks'ten `full_text` dolu makaleleri çeker, pgvector'da işlenmiş linkleri atlar (idempotent), kalanları `SentenceSplitter` (1024/200) ile chunk'layıp `gemini-embedding-001` (3072 boyut) ile embed eder. Her chunk'a `chunk_index` / `toplam_chunk` metadata'sı eklenir; kota için 5'erli gruplar halinde ve aralarda beklemeli işlenir.

Gerekli Airflow **Variable**'ları: `gemini_api_key`, `databricks_token`, `gmail_app_password`. Gerekli **connection**: `databricks_default`.

### dbt

Databricks `workspace.default` üzerinde çalışır:
- `stg_articles` — `raw_articles`'tan temizlenmiş, `link` bazında tekilleştirilmiş kayıtlar (`ROW_NUMBER` ile en güncel yayın zamanı seçilir). Varsayılan materialization (`view`).
- `daily_article_counts` — domain/source/gün bazında sayım; Power BI ve haftalık rapor bunu kullanır. Model içinde `{{ config(materialized='table') }}` ile **tablo** olarak oluşturulur — her sorguda yeniden hesaplanan bir view değil.

Testler (`link` unique + not_null, `title` / `published_at` not_null) pipeline'da ayrı bir task olarak çalışır; başarısız olursa embedding adımı tetiklenmez.

### RAG Web Uygulaması

**Backend (`main.py`)** — LlamaIndex `FunctionAgent` (`gemini-3.1-flash-lite`, `temperature=0`). Model seçimini agent yapar, `tools.py`'daki tool'lardan birini/birkaçını çağırır:

| Tool | İş |
|---|---|
| `makale_ara` | Anlam bazlı arama (`similarity_top_k=8`, skor eşiği 0.5). `domain` / `source` filtreleri LlamaIndex `MetadataFilters` (`CONTAINS`, `AND`) ile **retriever'a** verilir — sonuçlar çekildikten sonra Python'da elenmez |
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

**Testler:** `rag_webapp/backend/tests/` altında pytest ile 47 test — tool'lar (arama, listeleme, sayım, özetleme, cache), sohbet yönetimi, kota, geri bildirim, admin ayarları ve API endpoint'leri kapsanır.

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
| **Domains** | Databricks Volume'deki `domains.yml`'i doğrudan düzenleme; kaydetmeden önce YAML sözdizimi doğrulanır, hata mesajı panelde gösterilir |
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
- `fetch_articles_pipeline` ve `weekly_report_pipeline` DAG'ları varsayılan olarak duraklatılmış gelir; UI'dan aktifleştir.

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

Apache Airflow 3.3 · Databricks (SQL Warehouse + Volumes/Files API) · dbt-databricks · PostgreSQL + pgvector · LlamaIndex · Google Gemini · FastAPI (SSE streaming) · pytest · Docker Compose · Power BI
