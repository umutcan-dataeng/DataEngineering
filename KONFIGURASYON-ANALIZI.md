# Config-Driven mi? — Yeniden Kullanılabilirlik Analizi

_Tarih: 2026-08-03 · Soru: "Yeni bir verisetinde büyük değişiklikler yapmak zorunda kalır mıyım?"_

## Kısa cevap

**Hayır, proje config-driven değil.** Tek bir veri seti (RSS/haber makaleleri) için yazılmış,
hardcoded bir pipeline. Ama cevap "yeni veriseti"nin ne demek olduğuna göre ikiye ayrılıyor:

| Senaryo | Değişiklik yükü |
|---|---|
| **A. Aynı şekilli yeni kaynak** (yeni bir haber sitesi / RSS feed eklemek) | ✅ Neredeyse sıfır — repo'da 1 satır bile değişmeyebilir |
| **B. Farklı şekilli veri** (ürün yorumları, PDF, YouTube transkript, log) | ❌ Ağır — 8-10 dosya, her katman |

Senaryo A iyi çalışıyor çünkü `domain` / `source` alanları generic tutulmuş. Senaryo B'de ise
şema adları, kolon isimleri ve iş mantığı 4 katmanda kopyalanmış durumda.

---

## Neden config-driven değil: kanıtlar

### 1. Hiçbir yerde config katmanı yok
Projede tek bir `config.py`, `settings.yaml`, `.env.example` veya dbt `vars:` bloğu yok.
Dışarıdan parametre alan tek şey **sırlar**:

```
Variable.get("gemini_api_key" | "databricks_token" | "gmail_app_password")   # Airflow, 5 yer
os.getenv("GEMINI_API_KEY")                                                  # main.py, 1 yer
```

Yani env/Variable kullanımı yalnızca güvenlik için var, **davranışı parametrize etmek için değil.**

### 2. Aynı sabitler birden çok dosyada tekrarlanıyor

| Sabit | Kaç yerde | Nerede |
|---|---|---|
| Databricks host + http_path | 3 | `fetch_articles_dagProject.py:83-84`, `weekly_report_dag.py:22-23`, `profiles.yml:8-9` |
| pgvector bağlantısı (host/db/user/pass) | 4 | `main.py:41-45`, `tools.py:7-13`, DAG `:100-106` ve `:124-128`, compose `:97-99` |
| `workspace.default.*` | 4 | DAG `:90`, `weekly_report_dag.py:31,40`, `_articles_sources.yml` |
| `data_article_embeddings` tablosu | 4 | `tools.py:129,177,210`, DAG `:108` |
| Gemini model adı | 4 | DAG `:58,63`, `main.py:32,36` (**ve ikisi farklı model!**) |
| `embed_dim=3072` | 2 | DAG `:130`, `main.py:47` |

Databricks workspace'i değiştirmek = 3 dosyada elle düzeltme. Şifre değiştirmek = 5 dosya.

### 3. Veri ingestion'ı repo'da bile değil
Ana pipeline'ın ilk adımı:
```python
DatabricksRunNowOperator(task_id="fetch_articles", job_id=998396375289778)
```
Scraping/toplama mantığının tamamı Databricks tarafında, **version control dışında**, sabit bir
job id ile çağrılıyor. Yeni bir veri seti demek, öncelikle repo'da görünmeyen bir işi baştan
yazmak demek. Bu, projenin yeniden kullanılabilirliğindeki en büyük boşluk.

### 4. Şema, 4 katmanda zincirleme sabitlenmiş
`raw_articles` kolon adları tüm sisteme yayılmış:

```
raw_articles (link, title, domain, source, published_ts, summary_clean, full_text)
   ├─► stg_articles.sql            → published_ts, summary_clean adlarını bilir
   │      └─► daily_article_counts.sql → domain, source, published_at
   │             └─► weekly_report_dag.py → domain, source, publish_date, article_count
   │                    └─► Power BI (.pbix)
   └─► embed_ve_kaydet DAG          → 6 kolonu isim isim SELECT eder, metadata'ya map'ler
          └─► metadata_ JSON (link, title, domain, source, published_at, chunk_index)
                 ├─► tools.py → 3 ayrı SQL'de metadata_->>'link' vb.
                 ├─► main.py:168-176 → item["link"], item.get("title")
                 └─► index.html:213-215 → k.link, k.title
```

Kolon adı değişimi bu zincirin tamamına yayılır. Hiçbir yerde bir mapping/şema tanımı yok.

### 5. RAG katmanı "makale" domain'ine gömülü
- Tool adları ve açıklamaları Türkçe ve makaleye özel: `makale_ara`, `makale_sayisi`,
  `makaleleri_ozetle` (`main.py:53-91`).
- Tool description'larında **veri örnekleri hardcoded**: `'techcrunch_ai'`, `'arstechnica_ai'`
  (3 yerde). Yeni kaynak eklendiğinde bu prompt'lar güncellenmezse agent yanlış filtre üretir —
  bu, sessizce yanlış cevap veren bir bağımlılık.
- System prompt "Sen bir makale araştırma asistanısın" (`main.py:96`).
- `_chunk_ozetle` "giriş / gelişme / sonuç" varsayıyor (`tools.py:226`) — makale formatına özel.
- Frontend başlık ve badge sabit: "Makale Araştırma Asistanı", "AI & Teknoloji".

### 6. Tuning parametreleri koda gömülü
`chunk_size=1024`, `chunk_overlap=200`, `similarity_top_k=8`, `EŞİK_DEĞERİ=0.5`,
`grup_boyutu=5`, `time.sleep(20)`, `GEMINI_ESZAMANLI_LIMIT=4`, `asyncio.sleep(1.5)`,
özet modu eşiği `<= 20 makale`. Hepsi deneyle ayarlanacak değerler ama denemek için kod
değiştirip konteyner yeniden başlatmak gerekiyor.

### 7. dbt tarafı da tek ortama sabitlenmiş
- `profiles.yml`'de tek target: `prod`. Dev/staging ayrımı yok, hepsi canlıya yazıyor.
- `env_var()` hiç kullanılmamış, token düz metin.
- `_articles_sources.yml`'de `database: workspace`, `schema: default` sabit — `target.database`
  kullanılsa ortam bazlı çalışırdı.
- `dbt_project.yml` hâlâ eski projeden kalma (`name: olist_analytics`, silinmiş klasörlere config).

---

## Senaryo A: Yeni bir haber kaynağı eklemek

Bu **kolay** ve tasarım burada doğru: `domain` ve `source` generic kolonlar, dbt modelleri bunlara
göre gruplayıp sayıyor, RAG tarafı da metadata'dan okuyor. Kaynak listesi Databricks job'ında
olduğu için repo'da değişiklik gerekmez.

Tek istisna: `main.py`'daki tool description'larındaki örnek `source` değerleri (3 yer) — bunlar
güncellenmezse agent yeni kaynağı filtreleyemez.

## Senaryo B: Farklı şekilli bir veri seti

Örnek: e-ticaret ürün yorumları. Dokunulması gereken yerler:

| # | Dosya | Ne değişir |
|---|---|---|
| 1 | Databricks job (repo dışı) | Ingestion baştan yazılır |
| 2 | `_articles_sources.yml` | Kaynak tablo tanımı |
| 3 | `stg_articles.sql` | Kolon adları, dedup anahtarı (`link` → `review_id`) |
| 4 | `daily_article_counts.sql` | Agregasyon boyutları |
| 5 | `_articles_schema.yml` | Testler |
| 6 | `fetch_articles_dagProject.py` | SELECT kolonları, metadata map'i, idempotency anahtarı |
| 7 | `tools.py` | 3 SQL'deki `metadata_->>` alanları, tool imzaları, özet mantığı |
| 8 | `main.py` | Tool adları/açıklamaları, system prompt, kaynak çıkarma (`item["link"]`) |
| 9 | `index.html` | Başlık, kaynak gösterimi |
| 10 | `.pbix` | Rapor baştan |

Yani **pipeline'ı kopyalayıp içini yeniden yazmak** gerekir. Yeniden kullanılan tek şey altyapı
(compose, Airflow kurulumu, agent iskeleti).

---

## Katman katman puan

| Katman | Config-driven mi? | Not |
|---|---|---|
| Docker / altyapı | 🟡 Orta | `${VAR:-default}` yapısı var ama pgvector şifresi sabit |
| Airflow DAG'ler | 🔴 Zayıf | host, job_id, tablo adı, model, chunk ayarları hepsi kodda |
| dbt | 🟡 Orta | Modeller `ref`/`source` ile temiz yazılmış; ama tek target, `vars` yok, katalog sabit |
| Embedding | 🔴 Zayıf | Model, boyut, chunk, batch, sleep — hepsi hardcoded |
| RAG backend | 🔴 Zayıf | Domain terminolojisi ve veri örnekleri prompt'lara gömülü |
| Frontend | 🔴 Zayıf | API_URL ve tüm metinler sabit |

---

## Config-driven'a taşımak için minimum yol

Büyük bir refactor gerekmiyor; asıl kazanç ilk iki maddede:

1. **Tek bir `config.py` / `settings.yaml`** — Databricks host+http_path, pgvector DSN, tablo
   adları, model adları, embed_dim, chunk ayarları, top_k, eşik. DAG'ler ve backend aynı yerden
   okusun. Bu tek adım yukarıdaki tekrarların çoğunu bitirir.
2. **Databricks bağlantısını `databricks_default` connection'ından türet** — host/http_path zaten
   Airflow connection'ında var, DAG'lerde ikinci kez yazmaya gerek yok.
3. **dbt `vars:` + `env_var()`** — `source_database`, `source_schema`, `source_table` değişken
   olsun; `profiles.yml` token'ı env'den gelsin; `dev` target eklensin.
4. **Şema map'ini tek yerde tanımla** — DAG'in metadata map'i ile `tools.py`'ın okuduğu alanlar
   ortak bir sözlükten gelsin.
5. **Tool description'larındaki örnek `source` değerlerini runtime'da DB'den üret** — sabit
   `'techcrunch_ai'` listesi yerine `SELECT DISTINCT metadata_->>'source'`.
6. **Frontend'e `API_URL`'i build/env üzerinden ver.**

1 ve 2 yapılırsa Senaryo B'deki 10 maddelik listeyi ~5'e indirir; asıl kaçınılmaz olan kısım
ingestion + dbt modelleri + domain'e özel prompt'lar olarak kalır (ki bu normaldir).
