# Bulgular ve Düzeltilecekler

_Tarih: 2026-08-03 · Branch: `umutcanokumus-patch-1` · **Hiçbiri uygulanmadı, sadece kayıt.**_

---

## A. Güvenlik

### A1. Fernet key ve API secret key git'e commit edilmiş — KRİTİK
`airflow-docker/config/airflow.cfg` takip edilen bir dosya ve içinde gerçek anahtarlar var:

| Satır | İçerik |
|---|---|
| 202 | `fernet_key = pyRNZUKIdbWSwelaJeZLepu4FImqzsLjEPGJZu8mW4A=` |
| 1395 | `secret_key = afJNJBNLwSq37RDnehFxqg==` |

Fernet key, Airflow metadata DB'sindeki **tüm Connection ve Variable şifrelerini** çözer —
yani `databricks_token`, `gemini_api_key`, `gmail_app_password` bu anahtarla açılabilir.
`HEAD` commit'inde mevcut (doğrulandı).

Yapılacak:
1. `.gitignore`'a `airflow-docker/config/airflow.cfg` ekle, `git rm --cached` ile takipten çıkar.
2. Fernet key'i rotate et (yeni key üret, eskisini `AIRFLOW__CORE__FERNET_KEY` rotasyonuyla değiştir).
3. Geçmişi temizlemek istersen `git filter-repo`; repo private ve tek kişilikse rotasyon yeterli olabilir.

### A2. Diskte açık kimlik bilgileri (git geçmişinde YOK — doğrulandı)
| Dosya | İçerik |
|---|---|
| `Yeni Text Document.txt:35` | Databricks token `dapid21a6659221e99bd401cb2e3ec52b8ff` |
| `Yeni Text Document.txt:64` | Gemini API key `AQ.Ab8RN6KOiuJw2twM0kNUicz7tKZgQhouCzAJHrwTDJWNfawACw` |
| `dbt_local_project/dbt_profile/profiles.yml:10` | Databricks token `dapi1e3b24e79469568a91f354bf42ea63c0` |

Her ikisi de `.gitignore`'da, sızma olmamış. Yine de anahtarlar açıkta duruyor ve paylaşıldı →
**rotate edilmeli**. `Yeni Text Document.txt` zaten ölü kod (eski `generate_embeddings_pipeline`
DAG'inin yedeği), rotasyondan sonra silinebilir.

`profiles.yml` token'ı `env_var('DBT_DATABRICKS_TOKEN')` ile okunmalı.

### A3. pgvector şifresi 4 yerde hardcoded
`rag_user` / `rag_password`:
- `rag_webapp/backend/main.py:43-45`
- `rag_webapp/backend/tools.py:10-12`
- `airflow-docker/dags/fetch_articles_dagProject.py:103-105, 126-128`
- `airflow-docker/docker-compose.yaml:97-98`

Env var'a taşınmalı (compose'da `POSTGRES_PASSWORD: ${PGVECTOR_PASSWORD}`).

### A4. CORS tamamen açık
`rag_webapp/backend/main.py:113-118` → `allow_origins=["*"]`, `allow_methods=["*"]`.
Herhangi bir web sitesi kullanıcının tarayıcısı üzerinden bu API'ye istek atabilir.
Frontend'in origin'i ile sınırlandırılmalı.

### A5. Frontend XSS yüzeyi
`rag_webapp/frontend/index.html`:
- Satır 198: `bubble.innerHTML = marked.parse(icerik)` — içerik LLM'den ve LLM de scrape edilmiş
  makale metninden besleniyor. `marked` varsayılan ayarlarla HTML'i temizlemez.
- Satır 213: `a.href = k.link` — link doğrulanmadan atanıyor, `javascript:` URI mümkün.

Çözüm: DOMPurify ile sanitize, `href` için `https?:` protokol kontrolü.

---

## B. Bug / eksik

### B1. `genel_cache` tablosu hiçbir yerde oluşturulmuyor — CRASH
`tools.py:45-61` bu tabloya SELECT ve INSERT yapıyor ama projede `CREATE TABLE` yok.
`makaleleri_ozetle` ilk çağrıldığında `psycopg2.errors.UndefinedTable` ile patlar.

```sql
CREATE TABLE IF NOT EXISTS genel_cache (
    anahtar     TEXT PRIMARY KEY,
    deger       TEXT NOT NULL,
    olusturulma TIMESTAMPTZ DEFAULT now()
);
```
pgvector servisine `/docker-entrypoint-initdb.d/init.sql` olarak mount edilmesi en temizi.

### B2. Global state — kullanıcılar arası sızıntı
`main.py:131-132` `son_baglam_parcalari` ve `son_cevap` modül seviyesinde global.
Tüm istekler aynı değişkeni paylaşıyor; `doğrula` komutu başka bir kullanıcının cevabını
doğrulayabilir. Konuşma/session id bazlı bir dict'e taşınmalı.

### B3. `psycopg2` requirements.txt'te yok
`tools.py:2` doğrudan `import psycopg2` yapıyor ama `rag_webapp/backend/requirements.txt`'te yok.
Şu an `llama-index-vector-stores-postgres`'in transitive bağımlılığı olarak geliyor — kırılgan.
`psycopg2-binary` açıkça eklenmeli.

### B4. Model adları tutarsız
| Yer | Model |
|---|---|
| `main.py:36` | `gemini-3.1-flash-lite` |
| `fetch_articles_dagProject.py:63` | `gemini-flash-latest` |

Tek bir env var'dan okunmalı.

### B5. `makale_ara`'da filtre retrieval'dan sonra uygulanıyor
`tools.py:88-102`: önce `similarity_top_k=8` sonuç çekiliyor, sonra `domain`/`source` filtresi
Python'da uygulanıyor. Dar bir filtrede (örn. tek bir kaynak) 8 sonucun hepsi elenip boş
dönebilir. LlamaIndex `MetadataFilters` ile retriever'a verilmeli.

### B6. `daily_article_counts` için dbt testi yok
`_articles_schema.yml` sadece `stg_articles`'ı kapsıyor. Kalite kapısı yarım.
En az `not_null` (publish_date, article_count) ve `article_count > 0` testi eklenmeli.

### B7. dbt proje config'i eski projeden kalma
`dbt_project.yml`:
- `name: 'olist_analytics'` — proje ArticlesPipeline.
- `models:` bloğu artık var olmayan `staging` / `marts` klasörlerine materialization veriyor.
- `models/Articles` için hiç config yok → **hepsi varsayılan `view` olarak oluşuyor.**
  `daily_article_counts` bir agregasyon, `table` olmalı (Power BI ve haftalık rapor bunu okuyor).

### B8. `rag-backend` → `pgvector` bağımlılığı zayıf
`docker-compose.yaml:111-112`: `depends_on: [pgvector]` var ama `condition: service_healthy` yok
ve `pgvector` servisinde healthcheck tanımlı değil. pgvector hazır olmadan backend başlarsa
`PGVectorStore.from_params` import anında patlar (modül seviyesinde çalışıyor, `main.py:40`).

### B9. Küçük şeyler
- `weekly_report_dag.py:75` — `f"attachment; filename=haftalik_rapor.xlsx"`, gereksiz f-string
  (placeholder yok). Zararsız ama yanlış.
- `weekly_report_dag.py` için `on_failure_callback` tanımlı değil; ana pipeline'da var.
  Haftalık rapor sessizce başarısız olabilir.
- `weekly_report_dag.py:57` — `sifre = GMAIL_SIFRE` gereksiz ara değişken.
- `dbt_local_project/dbt_profile/` gitignore'da ama `.user.yml` de orada — sorun değil, not.
- `dbt_local_project/logs/` diskte duruyor (gitignore'da), temizlenebilir.
- `airflow-docker/dags/__pycache__/` diskte, gitignore kapsıyor.

---

## Öncelik sırası

1. **A1** — commit edilmiş fernet key (her şeyin anahtarı)
2. **B1** — `genel_cache` yok, özet tool'u çalışmıyor
3. **A2** — token rotasyonu
4. **B2** — global state
5. **B7 / B3 / B4** — config ve bağımlılık temizliği
6. **A3, A4, A5, B5, B6, B8** — sertleştirme
