1. Üç kavram — sırayla, örneklerle
Cosine similarity / dense embedding (şu anki sistemin tamamı bu)

Her metin (soru ya da chunk), gemini-embedding-001 tarafından 3072 boyutlu bir sayı listesine çevriliyor — buna vektör deniyor. Bunu şöyle düşün: her metin, 3072 boyutlu bir uzayda tek bir nokta. İki metin anlamca yakınsa, bu iki nokta uzayda birbirine yakın duruyor.

Cosine similarity, iki vektör arasındaki açıyı ölçüyor (mesafeyi değil, açıyı — bu önemli, çünkü metnin uzunluğundan etkilenmiyor). Açı küçükse (vektörler aynı yöne bakıyorsa) skor 1'e yakın, açı büyükse (dik ya da ters yöne bakıyorsa) skor 0'a ya da negatife yakın.

"AI agent güvenliği" sorusu     → vektör A
"agentic coding güvenlik açığı" chunk'ı → vektör B (anlamca yakın → yüksek skor, örn. 0.75)
"kuantum bilgisayar hata düzeltme" chunk'ı → vektör C (anlamca uzak → düşük skor, örn. 0.15)

Güçlü yanı: eş anlamlı kelimeleri, parafrazları yakalar — "araba" ile "otomobil" arasında kelime ortaklığı yok ama embedding ikisini yakın koyar.

Zayıf yanı — B4-4'te bizzat gördüğün şey: embedding "genel konuyu" anlar ama özel isimleri, tam terimleri ayırt etmekte zayıf. "OpenCodeReview sisteminde kullanılan üç yöntem" sorusu, embedding uzayında "LLM tabanlı kod inceleme" temalı her chunk'a benzer mesafede duruyor — çünkü embedding "OpenCodeReview" kelimesinin tam olarak o makaleye özgü olduğunu, genel temadan ayrı bir sinyal olduğunu yeterince güçlü yakalayamıyor.

BM25 / tsvector (sparse arama) — eklemek istediğimiz şey

Bu, embedding'in tam tersi bir mantık: anlamı anlamaz, kelimeleri sayar. PostgreSQL'in kendi özelliği (tsvector), bir metni "hangi kelimeler geçiyor, kaç kere geçiyor" diye bir indekse çeviriyor — tıpkı bir kitabın sonundaki dizin gibi.

BM25 (bu indeksin üstünde çalışan sıralama formülü) şu mantıkla puan veriyor:

Sorgudaki kelime, chunk'ta kaç kere geçiyor (çok geçmesi iyi, ama aşırı tekrar da "spam" sayılıp cezalandırılır).
O kelime ne kadar nadir? "sistemin" gibi her yerde geçen bir kelime az puan verir, "OpenCodeReview" gibi nadir bir kelime (sadece bir makalede geçiyor) çok puan verir.

Somut örnek — senin verinle:

Sorgu: "OpenCodeReview sisteminde deterministik davranış"

BM25 puanlaması:
  chunk_A (gerçekten OpenCodeReview makalesi, "OpenCodeReview" kelimesi 4 kere geçiyor)
    → ÇOK YÜKSEK puan (nadir kelime + yüksek tekrar)
  chunk_B (başka bir LLM code review makalesi, "OpenCodeReview" hiç geçmiyor)
    → SIFIRA yakın puan (kelime hiç yok)

BM25, embedding'in kaçırdığı tam bu ayrımı kesin olarak yapıyor — "OpenCodeReview" kelimesi geçiyorsa buluyor, geçmiyorsa bulmuyor, arada kalmıyor.

Zayıf yanı: eş anlamlıyı, parafrazı yakalayamaz. "Araba" ile "otomobil" arasında BM25 için hiçbir ortaklık yok, ikisi tamamen farklı kelime.

RRF (Reciprocal Rank Fusion) — ikisini birleştiren yöntem

Dense (embedding) skoru 0-1 arası bir cosine değeri, BM25 skoru ise 0'dan onlarca sayıya kadar gidebilen farklı bir ölçek. Bu ikisini doğrudan toplayamazsın — elmayla armut toplamak gibi.

RRF'nin çözümü zekice basit: skorları değil, sıraları kullanıyor. "Bu chunk dense aramada kaçıncı sıradaydı, BM25 aramasında kaçıncı sıradaydı" diye bakıp, sıraya göre puan veriyor:

RRF_puanı(chunk) = 1 / (60 + dense_sırası) + 1 / (60 + bm25_sırası)

60 sabit bir düzeltme sayısı (araştırmalarda standartlaşmış, roadmap'in de zaten yazdığı k=60).

Somut hesap — "OpenCodeReview" sorusu için:

chunk_A (doğru makale):
  dense'te 7. sırada (embedding kısmen buluyor ama emin değil)
  BM25'te 1. sırada (kelime tam eşleşiyor)
  RRF = 1/(60+7) + 1/(60+1) = 0.0149 + 0.0164 = 0.0313

chunk_B (yanlış ama tematik benzer makale):
  dense'te 1. sırada (embedding "genel tema" olarak en yakın sanıyor)
  BM25'te hiç yok (kelime hiç geçmiyor → listede yok sayılır)
  RRF = 1/(60+1) + 0 = 0.0164

Sonuç: chunk_A (doğru) 0.0313 > chunk_B (yanlış) 0.0164 — RRF doğru makaleyi öne çıkarıyor, oysa dense-only arama chunk_B'yi 1. sıraya koyuyordu. Bu tam olar











# Bulgular ve Düzeltilecekler

_Tarih: 2026-08-03 · Branch: `umutcanokumus-patch-1` · **Hiçbiri uygulanmadı, sadece kayıt.**_

> **GÜNCELLEME — 2026-09-02 (Faz C-test).** Aşağıdaki madde numaraları ve metinleri
> **olduğu gibi bırakılmıştır** (bu dosya bir kayıt defteridir). Bu tarihe kadar
> kapanan maddeler:
>
> | Madde | Durum | Nerede yapıldı |
> |---|---|---|
> | **A1** — `airflow.cfg` git'te | ⚠️ **kısmen kapandı** — dosya `git rm --cached` ile takipten çıkarıldı ve `.gitignore:5`'e alındı (adım 1 ✅). **Fernet key rotasyonu (adım 2) YAPILMADI** — anahtarlar git geçmişinde duruyor, madde bu yönüyle **hâlâ açık** | C-test, commit `5dc7cec` |
> | **A2** — diskte açık kimlik bilgileri | ⚠️ **kısmen** — `apikey.txt` takipten çıkarıldı (`.gitignore:25`), `Yeni Text Document.txt` takipsiz. **Token rotasyonu YAPILMADI** | C-test, commit `5dc7cec` |
> | **A4** — CORS tamamen açık | ✅ kapandı (Faz 7 "Reliability") — `ALLOWED_ORIGINS` env değişkeniyle kısıtlandı | Faz 7 |
> | **A5** — Frontend XSS | ✅ kapandı (Faz 7) — DOMPurify | Faz 7 |
> | **B1** — `genel_cache` tablosu yok | ✅ kapandı — `core/db.py` şema migrasyonu | Faz 6 |
> | **B2** — global state sızıntısı | ✅ kapandı — `contextvars` (`core/state.py`) | Faz 7 |
> | **B5** — filtre retrieval'dan sonra | ✅ kapandı — `MetadataFilters` retriever'a itiliyor | Faz 7 |
> | **B6** — `daily_article_counts` dbt testi yok | ✅ **kapandı (C-test)** — `_articles_schema.yml`'e `domain`/`source`/`publish_date`/`article_count` için `not_null` testleri eklendi | C-test, commit `0cc0d01` |
> | **B7** — dbt proje config'i eski projeden kalma | ✅ **kapandı (C-test)** — `name: 'olist_analytics'` → `'articles_pipeline'`, ölü `staging`/`marts` blokları çıkarıldı, `Articles` için config eklendi | C-test, commit `0cc0d01` |
> | **B3** — `psycopg2` requirements.txt'te yok | ✅ kapandı — `requirements.txt:13` = `psycopg2-binary==2.9.12` | daha önceki bir faz |
> | **B9** — `weekly_report_dag` `on_failure_callback` yok | ✅ **kapandı (C-test)** — `weekly_report_dag.py:127` | C-test, commit `0cc0d01` |
>
> **Ek olarak C-test'te kapatılan, bu dosyada listelenmeyen bir güvenlik kalemi:**
> `airflow-docker/` altındaki 5 cookie/oturum dosyası (`cookies.txt`, `cookies2.txt`,
> `admin_cookie.txt`, `kul1.txt`, `kul2.txt`) — içlerinde gerçek `kullanici_token`
> oturum UUID'leri vardı — silindi ve `.gitignore`'a alındı (`*cookie*.txt`,
> `cookies*.txt`). Bkz. `GEREKSIZ_DOSYALAR.md` §2 ve `FAZ_C_TEST_OZET.md` §A.1–A.4.
>
> **Hâlâ açık:** A1/A2'nin rotasyon adımları, A3 (pgvector şifresi hardcoded),
> B4, B8. (Bu güncelleme yalnızca **doğrulanabilen** maddeleri işaretler; kontrol
> edilmemiş maddelere dokunulmadı.)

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
