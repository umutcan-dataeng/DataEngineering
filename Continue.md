# Continue — Nerede Kaldım?

_Son güncelleme: 2026-08-04 · Branch: `umutcanokumus-patch-1`_

## Durum

Uçtan uca akış çalışıyor: Databricks → dbt (+test) → embedding → pgvector → agent tabanlı RAG.
Son commit'ten (`e0b027b`) sonraki iş hâlâ **commit edilmedi**. İki dalga hâlinde ilerledi:

**1. dalga (03.08):** RAG backend basit retrieval'dan LlamaIndex `FunctionAgent` + tool mimarisine geçti.
**2. dalga (03–04.08):** Kalıcı sohbet geçmişi, admin oturumu, kullanıcı talimatı ve yeni frontend.

Commit bekleyen değişiklikler:
- `rag_webapp/backend/tools.py` — **yeni dosya**, 4 agent tool'u + sohbet CRUD + özet cache'i + sadakat kontrolü
- `rag_webapp/backend/main.py` — agent'a geçiş, sohbet/admin endpoint'leri, `doğrula` komutu, tool etiketleri
- `rag_webapp/frontend/index.html` — sidebar'lı sohbet arayüzü (+365 satır)
- `airflow-docker/pgvector-init/init.sql` — **yeni dosya**, `genel_cache` + `conversations` + `messages`
- `airflow-docker/docker-compose.yaml` — init script mount'u
- `rag_webapp/backend/Dockerfile` — `tools.py` kopyalanıyor
- `airflow-docker/dags/fetch_articles_dagProject.py` — `ChunkSirasiEkle` transform'u (`chunk_index`)
- `README.md` — mimari/bileşen güncellemesi
- `BULGULAR.md`, `KONFIGURASYON-ANALIZI.md`, `Continue.md` — **yeni**, analiz notları

## Son turda tamamlananlar

- ✅ **`genel_cache` tablosu oluşturuldu** (eski 1 numaralı madde). `pgvector-init/init.sql`
  `/docker-entrypoint-initdb.d`'ye mount edildi. Aynı script `conversations` + `messages`
  tablolarını da açıyor.
  ⚠️ **Dikkat:** init script'leri Postgres yalnızca **boş data volume**'de çalıştırır.
  `pgvector-data` volume'ü zaten doluysa tablolar oluşmaz — elle çalıştır ya da volume'ü sıfırla.
- ✅ **Kalıcı sohbet geçmişi** — `POST /sohbet`, `GET /sohbetler`, `GET /sohbet/{id}`;
  her soru/cevap `messages` tablosuna yazılıyor, sidebar'da sohbet listesi var.
- ✅ **Admin oturumu** — `POST /admin/giris` (`ADMIN_PASSWORD`), 24 saatlik bearer token,
  `POST /admin/cikis`, `GET /admin/panel` (`Depends(admin_dogrula)`).
- ✅ **Kullanıcı talimatı** — `kullanici_talimati` alanı sistem prompt'una üslup tercihi olarak
  ekleniyor; prompt injection'a karşı çekirdek kuralların üstünü örtemeyeceği açıkça yazılmış.
- ✅ **Tool şeffaflığı** — cevapla birlikte `kullanilan_toollar` dönüyor, frontend rozet gösteriyor.
- ✅ **`chunk_index` / `toplam_chunk`** — DAG'de `ChunkSirasiEkle(TransformComponent)` ile.

## Sıradaki adımlar

1. **Bu işi commit et.** Çalışan büyük bir dalga commit'siz duruyor. Öncesinde:
   - `airflow-docker/istek.json` — curl test artığı, sil ya da `.gitignore`'a ekle.
   - `.gitignore`'a `airflow-docker/config/airflow.cfg` ekle + `git rm --cached` (aşağıya bak).
2. **Sohbet endpoint'lerinde yetkilendirme yok.** `GET /sohbetler` ve `GET /sohbet/{id}`
   herkese açık — API'yi bilen herkes tüm konuşmaları okuyabilir. Kullanıcı kavramı yok,
   tek bir global sohbet havuzu var. En azından admin token'ı istenmeli.
3. **`son_cevap` / `son_baglam_parcalari` global state'i hâlâ duruyor** (`main.py:163-164`).
   Artık `conversation_id` var — `doğrula` bunu kullanmalı, mesajı `messages`'tan okumalı.
4. **`ADMIN_PASSWORD` hiçbir yerde dokümante/tanımlı değil.** `.env`'e ve compose'a eklenmeli;
   tanımsızsa giriş sessizce hep başarısız olur. Token'lar bellekte (`dict`) — restart'ta
   ve çok worker'lı çalışmada kaybolur.
5. **`requirements.txt`'e `psycopg2-binary` ekle** — `tools.py` doğrudan import ediyor, şu an
   yalnızca transitive bağımlılık.
6. **Model adlarını tek noktada topla** — `main.py` `gemini-3.1-flash-lite`, DAG
   `gemini-flash-latest`. Env var'a çıkar.
7. **Frontend `API_URL`'ini parametrikleştir** — sabit `localhost:8001`.
8. **`rag-backend` → `pgvector` bağımlılığını sağlamlaştır** — `condition: service_healthy`
   ve pgvector'da healthcheck yok. `PGVectorStore.from_params` modül seviyesinde çalışıyor.

## Bilinen sorunlar / borç

- `tools.py:153` → `from main import index` (fonksiyon içi). Dairesel import fonksiyon içine
  saklanmış; çalışıyor ama kırılgan. Index'i ayrı bir modüle almak daha temiz.
- `makale_ara`'da `domain`/`source` filtresi retrieval'dan **sonra** uygulanıyor
  (`tools.py:166-169`). `top_k=8` sonuç önce çekilip sonra elendiği için dar bir filtreyle
  sonuç boş dönebilir. LlamaIndex `MetadataFilters` ile retriever'a verilmeli.
- `daily_article_counts` için dbt testi yok; `_articles_schema.yml` sadece `stg_articles`'ı kapsıyor.
- `dbt_project.yml` hâlâ `name: olist_analytics` ve `models:` config'i silinmiş `staging`/`marts`
  klasörlerine bakıyor. `models/Articles` için materialization config'i yok → hepsi view olarak
  oluşuyor (`daily_article_counts` muhtemelen table olmalı).
- `weekly_report_dag.py`'de `on_failure_callback` yok — sessizce başarısız olabilir.
- `Yeni Text Document.txt` eski `generate_embeddings_pipeline` DAG'inin yedeği. Artık
  kullanılmıyor, silinebilir — ama içindeki sırlar sebebiyle önce rotate.
- Proje config-driven değil; detaylı analiz `KONFIGURASYON-ANALIZI.md`'de.

## Güvenlik — önce bunlar

| # | Sorun | Yer |
|---|---|---|
| 1 | **Fernet key ve API secret key git'e commit edilmiş** | `airflow-docker/config/airflow.cfg:202,1395` |
| 2 | Açık Gemini API key + Databricks token (gitignore'da ama diskte) | `Yeni Text Document.txt:35,64` |
| 3 | Açık Databricks token (gitignore'da ama diskte) | `dbt_local_project/dbt_profile/profiles.yml` |
| 4 | pgvector şifresi (`rag_user`/`rag_password`) 4 dosyada hardcoded | `main.py`, `tools.py`, DAG, compose |
| 5 | `CORSMiddleware(allow_origins=["*"])` | `main.py:145-150` |
| 6 | XSS: `marked.parse()` → `innerHTML`, `a.href = k.link` doğrulanmıyor | `index.html` |
| 7 | Sohbet endpoint'leri auth'suz (yukarıda madde 2) | `main.py` `/sohbetler`, `/sohbet/{id}` |
| 8 | Admin şifresi düz metin karşılaştırılıyor, token'lar bellekte | `main.py` `admin_giris` |

**Not:** 2 ve 3'teki dosyalar git geçmişinde **yok** (doğrulandı), ama anahtarlar diskte açık
duruyor ve paylaşıldı — yine de rotate edilmeli. 1 numaralı madde geçmişte var, `git filter-repo`
veya en azından anahtar rotasyonu gerekiyor.

`.gitignore`'a eklenecek: `airflow-docker/config/airflow.cfg`, `airflow-docker/istek.json`

Tüm bulguların uzun hâli: `BULGULAR.md`.
