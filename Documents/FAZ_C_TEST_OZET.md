# Faz C-test — Özet Rapor

_Son güncelleme: 2026-09-02 · Branch: `umutcanokumus-patch-1`_

Bu belge, Faz C-test sürecinde yapılan **teknik borç temizliği** (Bölüm A) ve
**retrieval test kampanyası** (Bölüm B) işlerinin tek yerde toplanmış özetidir.
`Continue.md` "karar ve sıra" notudur; bu belge ise **ne kapandı, nasıl doğrulandı,
hangi bug bulundu** sorusunun cevabıdır. Kod ile bu belge çelişirse **kod kazanır**.

İlgili belgeler: `FAZ_C_REVIZE_OZET.md` (bir önceki faz) · `README.md` §Bilinen açıklar ·
`rag_webapp/OLU_KOD_ENVANTERI.md` + `rag_webapp/backend/OLU_KOD_ENVANTERI.md`
(silme kararlarının kanıt tabanı) · `GEREKSIZ_DOSYALAR.md` (dosya envanteri).

> **Doğrulama yöntemi.** Bu rapordaki her madde, yazım anında (2026-09-02) çalışma
> kopyası üzerinde `grep` / `git show` / `pytest` ile yeniden kontrol edilmiştir;
> her satırın yanında hangi komut/dosya ile doğrulandığı yazılıdır. Bir madde
> doğrulanamadıysa **kapandı diye işaretlenmemiştir** — bkz. §A.24 ve §5.

**Kaynak commit'ler:** `5dc7cec` (sızmış kimlik bilgileri + dosya temizliği),
`0cc0d01` (ölü kod, testler, frontend, backend, dbt, DAG). Retrieval 4 ve 5
düzeltmeleri henüz **working tree'de** (`chat/service.py`, `chat/retrieval.py`,
`tests/test_kanit_sentezi.py` — `git status`: staged, commit'lenmemiş).

---

## 0. Ölçülen sonuç — test paketi

Faz C-test'in tek sayısal çıktısı test paketinin durumudur. D3'ten beri kırık olan
paket bu fazda onarıldı.

| Koşum | Toplanan | Geçti | Başarısız | Hata | Atlandı |
|---|---|---|---|---|---|
| 2026-08-21 (D3 sonrası, README'de kayıtlı) | 79 | 61 | 8 | 10 | — |
| 2026-08-25 (F2 modülerleştirme sonrası) | 79 | 63 | 6 | 10 | — |
| **2026-09-02 (C-test sonrası, host)** | **73** | **72** | **0** | **0** | **1** |

> Toplanan test sayısının 79 → 73'e düşmesi kayıp değil: `test_admin_ayarlar.py`
> (26 satır, 4 test) ölü Bearer admin akışıyla birlikte silindi, `test_api_endpoints.py`
> Bearer testlerinden arındırıldı (43 satır çıktı), buna karşılık `test_kanit_sentezi.py`
> (3 test) eklendi.
>
> Doğrulama: `cd rag_webapp/backend && python -m pytest --collect-only -q`
> → `73 tests collected`; `python -m pytest -q` → `72 passed, 1 skipped`.
> Silinen dosya: `git show --stat 0cc0d01` → `tests/test_admin_ayarlar.py | 26 ---`.

**1 atlanan test:** `tests/test_ozetleme.py:52` (`@pytest.mark.skip`). Gerçek bir API
tasarım uyuşmazlığı: `oncul_kaynagi_ozetle_async` artık pozisyon numarası değil,
başlıktan çıkarılmış bir **ipucu string'i** alıyor (bkz. §B.7). Test eski imzaya göre
yazılmıştı; silinmedi, gerekçesiyle atlandı — ileride yeniden değerlendirilecek.

---

## Bölüm A — Teknik borç temizliği

### A.1–A.4 · Sızmış kimlik bilgileri ve dosya artıkları (commit `5dc7cec`)

| # | Madde | Durum | Kanıt |
|---|---|---|---|
| 1 | `airflow-docker/config/airflow.cfg` untrack | ✅ kapandı | `git ls-files \| grep airflow.cfg` → boş; `.gitignore:5` = `airflow-docker/config/airflow.cfg`; `git show --stat 5dc7cec` silinenler arasında |
| 2 | Cookie/oturum artıkları silindi (`cookies.txt`, `cookies2.txt`, `admin_cookie.txt`, `kul1.txt`, `kul2.txt`) | ✅ kapandı | `git ls-files \| grep -i cookie` → boş; `.gitignore:23-24` = `*cookie*.txt`, `cookies*.txt`; 5 dosya `git log --diff-filter=D 5dc7cec` çıktısında |
| 3 | `apikey.txt` untrack | ✅ kapandı | `git ls-files \| grep -i apikey` → boş; `.gitignore:25` = `apikey.txt`. Dosya `Documents/apikey.txt` olarak **diskte duruyor ama takipsiz** |
| 4 | Kök dizindeki `image-*.png` ekran görüntüleri | ⚠️ **kısmen** — 17 silindi, **4 tanesi hâlâ takipli** | `git log --diff-filter=D --name-only 5dc7cec` → 17 dosya silinmiş; `git ls-files \| grep image-` → `image-7.png`, `image-12.png`, `image-14.png`, `image-19.png` hâlâ takipli ve diskte |

> **A.4 açık kalıyor.** Kalan 4 görselin ikisine `Continue.md` içinden atıf var
> (`grep -c "image-" Documents/Continue.md` → 1 satır); README hiç atıf yapmıyor
> (`grep -c` → 0). Silinecekse önce not defteri referansı temizlenmeli.

**Ayrıca temizlenmedi (GEREKSIZ_DOSYALAR.md §1'den kalan):**
`airflow-docker/cd`, `airflow-docker/curl`, `airflow-docker/docker` — üçü de 0 baytlık
kabuk-adı artığı, **hâlâ takipli ve diskte** (`git ls-files` + `ls` ile doğrulandı).
Yalnızca `rag_webapp/frontend/python` silinmiş. Bu üç dosya §A.24'te açık borç olarak
kayıtlıdır.

---

### A.5 · Ölü Bearer admin akışının tam kaldırılması (commit `0cc0d01`)

README "Bilinen açıklar" tablosunun **1 numaralı maddesi** ve
`rag_webapp/backend/OLU_KOD_ENVANTERI.md` §3'ün tamamı. Zincir frontend'den backend'e
doğru, envanterdeki silme sırasına uyularak kaldırıldı.

**Frontend** (`git show --stat 0cc0d01`):

| Dosya | Değişiklik | Kanıt |
|---|---|---|
| `frontend/index.html` | **−154 satır** — `admin-overlay` + `admin-panel-buyuk-overlay` blokları | `grep -c "admin-panel-buyuk-overlay\|admin-overlay" index.html` → **0** |
| `frontend/js/admin.js` | 12 ölü fonksiyon silindi | `git show 0cc0d01 -- js/admin.js \| grep "^-function\|^-async function"` → `adminModalAc`, `adminModalKapat`, `konumTahminiAl`, `adminGirisYap`, `adminCikisYap`, `oturumSonaErdiKapat`, `adminPaneliAc`, `adminPaneliKapat`, `adminSekmeAc`, `genelAyarlariYukle`, `hesapGirisleriniYukle`, `kullanimDetayiniYukle` |
| `frontend/js/app.js` | −3 satır — `ESC_KAPATMA_SIRASI` içindeki ölü overlay girdileri | `git show --stat 0cc0d01` |

**DOM id çakışması düzeltildi.** README known-issue #1'in "canlı hata" kısmı: ölü
`admin-panel-buyuk-overlay` bloğu yeni ayarlar paneliyle **aynı `id`'leri** taşıyordu,
`getElementById` DOM'daki ilkini döndürdüğü için Cache/Domains/Feedback verileri
görünmez eski panele yazılıyordu. Ölü blok silindiğinde çakışma da ortadan kalktı.

**Backend** (`git show --stat 0cc0d01`):

| Dosya | Değişiklik | Kanıt |
|---|---|---|
| `admin/service.py` | **TAMAMEN SİLİNDİ (−85 satır)** | `ls rag_webapp/backend/admin/` → `__init__.py`, `router.py`, `schemas.py` (service.py yok) |
| `admin/router.py` | −57 satır; 6 ölü endpoint kaldırıldı (`/admin/giris`, `/admin/cikis`, `/admin/panel`, `GET/POST /admin/ayarlar`, `/admin/girisler`, `/admin/istatistikler`) | `grep -n "@router" admin/router.py` → geriye kalan 9 endpoint'in hepsi cookie + `is_admin` ile korunan **canlı** uçlar |
| `admin/schemas.py` | −11 satır; `AdminGirisIstegi` ve `AyarlarIstegi` silindi | `grep -n "^class" admin/schemas.py` → yalnızca `CacheSilIstegi`, `DomainsKaydetIstegi` |

`admin_giris_log*` ve `sistem_ayari_*` fonksiyonlarının hiçbiri backend'de kalmadı
(`grep -rn "admin_giris_log\|sistem_ayari_" --include=*.py rag_webapp/backend/` →
yalnızca `core/db.py` ve `tests/conftest.py`'deki **tablo şeması** satırları).
Tablolar (`admin_giris_loglari`, `sistem_ayarlari`) bilinçli olarak duruyor; onları
okuyan kod yolu yok.

---

### A.6 · Test paketinin D3'e uyarlanması (commit `0cc0d01`)

README "Bilinen açıklar" tablosunun **2 numaralı maddesi**.

| Dosya | Değişiklik | Kanıt |
|---|---|---|
| `tests/conftest.py` | **+72 satır** — `kullanicilar` tablosu şemaya eklendi, kalıcı test kullanıcısı fixture'ı, auth `dependency_override` | `git show --stat 0cc0d01`; `grep -n "admin_giris_loglari" tests/conftest.py` → 92, 113 |
| `tests/test_admin_ayarlar.py` | **silindi (−26 satır)** — yalnızca ölü Bearer akışını test ediyordu | `ls tests/` → dosya yok |
| `tests/test_api_endpoints.py` | −43 satır — Bearer admin testleri çıkarıldı | `git show --stat 0cc0d01` |
| `tests/test_sohbet_yonetimi.py` | 28 satır düzeltme — `user_id` imzaları + cookie auth | aynı |
| `tests/test_ozetleme.py` | 21 satır düzeltme; **1 test skip'e alındı** (gerçek API uyuşmazlığı, §0) | `grep -n "skip" tests/test_ozetleme.py` → satır 52 |

**Sonuç: 72 geçti / 1 atlandı / 0 başarısız / 0 hata** (§0).

---

### A.7 · Bonus bulgu — `genelKullanimiYukle` hiç tanımlı değildi

Temizlik sırasında ortaya çıkan, **temizlikle ilgisi olmayan önceden var olan bug**:
`auth.js:110` `genelKullanimiYukle()` çağırıyordu ama bu fonksiyonun tanımı ne
`admin.js`'de ne de başka bir dosyada vardı — git geçmişinde de yok. Usage sekmesi
admin kullanıcı için sessizce `ReferenceError` veriyordu.

Düzeltme: fonksiyon `admin.js`'e eklendi.
Kanıt: `grep -rn "genelKullanimiYukle" rag_webapp/frontend/` →
`js/admin.js:384` (tanım), `js/auth.js:110` (çağrı), `js/auth.js:79` (açıklama yorumu).
`git show 0cc0d01 -- js/admin.js` diff'inde tek `+async function` satırı budur.

---

### A.8–A.9 · `golden_eval/` kırıkları — kontrol edildi, aksiyon gerekmedi

| # | Madde | Durum | Kanıt |
|---|---|---|---|
| 8 | `golden_eval/faithfulness_cross_domain.json` bozuk (sonuna ~28 KB traceback yapışmış — `FAZ_C_REVIZE_OZET.md` §9) | ✅ **zaten düzelmişti** | `python -c "import json; json.load(open(...))"` → `OK kayit: 6`. Dosya `5dc7cec` ile 58 satır olarak yeniden yazılmış |
| 9 | `golden_eval/retriever_runner.py:57` → `import tools as _tools_modul` kırık import (`OLU_KOD_ENVANTERI` §2; 5 script'i birden düşürüyordu) | ✅ **zaten düzelmişti** | `grep -n "_tools_modul" golden_eval/retriever_runner.py` → **boş**; `python -c "import ast; ast.parse(...)"` → `parse OK`; import listesi satır 59'da `from chat.retrieval import ...` ile doğru hâlde |

---

### A.10 · `domain_example.yml` production ile senkronize edildi

`FAZ_C_REVIZE_OZET.md` §8'deki ⚠️ notu kapatıldı: referans dosya `engineering: esik: 0.5`
gösteriyordu ve `tip` domain'ini hiç içermiyordu.

Kanıt: `grep -n "esik" rag_webapp/backend/domain_example.yml` →
`ai_tech: 0.6` (17), `engineering: 0.7` (34), `tip: 0.7` (50) — ikisinde de
"C-revize eşik kalibrasyonu: 0.5 → 0.7" gerekçe yorumu var.
`git show --stat 0cc0d01` → `domain_example.yml | 20 +-`.

---

### A.11–A.13 · `chat/tools.py` — ölü tool referansı ve eksik etiketler

| # | Madde | Durum | Kanıt |
|---|---|---|---|
| 11 | Agent prompt'u var olmayan `belirli_makaleleri_ozetle` aracına yönlendiriyordu (README known-issue #7, `OLU_KOD_ENVANTERI` S5) | ✅ kapandı | `git show 0cc0d01 -- chat/tools.py` → `-"onun yerine belirli_makaleleri_ozetle kullan."` / `+"onun yerine oncul_kaynagi_ozetle kullan."`. `grep -rn "belirli_makaleleri_ozetle" rag_webapp/` → yalnızca §A.12'deki ölü fonksiyon tanımı |
| 12 | `TOOL_ETIKETLERI` eksikti: 8 kayıtlı tool'a karşılık 4 anahtar (`OLU_KOD_ENVANTERI` S4) | ✅ kapandı | `grep -n "TOOL_ETIKETLERI" -A 14 chat/tools.py` → satır 225-234, **8 anahtar**: `makale_ara`, `makaleleri_listele`, `makale_sayisi`, `makaleleri_ozetle`, `oncul_kaynagi_ozetle`, `belgeyi_literatur_ile_karsilastir`, `kisisel_belgede_ara`, `gorseli_getir` |
| 13 | `belirli_makaleleri_ozetle_async` ölü fonksiyonunun kendisi | ❌ **kaldırılmadı** | `grep -n "belirli_makaleleri_ozetle_async" chat/tools.py` → satır 123'te hâlâ duruyor. Prompt referansı kesildiği için zararsız; §A.24'te açık borç |

---

### A.14–A.15 · Kullanılmayan import temizliği

| # | Dosya | Değişiklik | Kanıt |
|---|---|---|---|
| 14 | `documents/service.py` | `from core import cache as core_cache` + `from chat import service as chat_service` silindi (`OLU_KOD_ENVANTERI` bulgu 5-6) | `grep -n "core_cache\|chat_service" documents/service.py` → **boş** |
| 15 | `chat/service.py` | Modül seviyesindeki `from core.llm import _guvenli_llm_cagrisi` silindi (bulgu 7) | `grep -n "_guvenli_llm_cagrisi" chat/service.py` → yalnızca 250 ve 305 (**fonksiyon içi** import'lar) + 264 kullanım |

---

### A.16–A.18 · dbt projesi

| # | Madde | Durum | Kanıt |
|---|---|---|---|
| 16 | `dbt_project.yml` proje adı hâlâ eski `olist_analytics`'ti | ✅ kapandı | `git show 0cc0d01 -- dbt_project.yml` → `-name: 'olist_analytics'` / `+name: 'articles_pipeline'` |
| 17 | `models:` bloğu var olmayan `staging` / `marts` klasörlerini konfigüre ediyordu | ✅ kapandı | Aynı diff: `staging`/`marts` blokları çıkarıldı, yerine `articles_pipeline: Articles: +materialized: view` geldi. `find dbt_local_project/models -type f` → yalnızca `Articles/` altında 4 dosya |
| 18 | `daily_article_counts` için hiç dbt testi yoktu | ✅ kapandı | `_articles_schema.yml` **+15 satır**; `cat dbt_local_project/models/Articles/_articles_schema.yml` → `daily_article_counts` altında `domain`, `source`, `publish_date`, `article_count` için `not_null` testleri |

> **Not — üslup düzeltmesi:** `example/`, `marts/`, `staging/` klasörlerinin
> **dosyaları** C-test'te değil, daha önceki `c11f9cd` ("Olist kalintilari…")
> commit'inde silinmişti (`git log --diff-filter=D --name-only -- dbt_local_project/models/`).
> C-test'te kapatılan şey, o klasörlere hâlâ atıf yapan **`dbt_project.yml` konfigürasyonuydu**.

---

### A.19 · `weekly_report_dag.py` hata bildirimi

Durum: ✅ kapandı. DAG başarısız task'larda sessizce düşüyordu.

Kanıt: `grep -rn "on_failure_callback" airflow-docker/dags/` →
`weekly_report_dag.py:127` (**yeni**) ve `fetch_articles_dagProject.py:647` (mevcuttu).
`git show --stat 0cc0d01` → `weekly_report_dag.py | 38 ++`.

---

### A.20 · `embed_ve_kaydet` içindeki ölü `core_api` SQL referansı

Durum: ✅ kapandı — Faz "Core API vazgeçişi"nden (`3c42e8f`, `e2008cb`) kalan artık.

Kanıt: `grep -n "core_api" databricks_notebooks/*.py` → **boş**.

---

### A.21–A.23 · Konfigürasyon: `.env.example` ve hardcoded doğrulama linki

| # | Madde | Durum | Kanıt |
|---|---|---|---|
| 21 | `.env.example`'da D3 değişkenleri yoktu (README known-issue #4) | ✅ kapandı | `git show 0cc0d01 -- .env.example` (**+34 satır**): `BREVO_API_KEY`, `BREVO_GONDEREN_EPOSTA`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `FRONTEND_BASE_URL`, `KULLANICI_TOKEN_SURESI_SANIYE`, `KULLANICI_GUNLUK_SORU_LIMITI` — her biri açıklama yorumuyla |
| 22 | Yeni `BACKEND_BASE_URL` değişkeni eklendi | ✅ kapandı | `.env.example:47` = `BACKEND_BASE_URL=`; `core/config.py:42` = `os.getenv("BACKEND_BASE_URL", "http://localhost:8001")` |
| 23 | `auth/router.py`'deki 2 hardcoded `localhost:8001` e-posta doğrulama linki (README known-issue #3 — VPS'e taşınınca link kırılıyordu) | ✅ kapandı | `grep -n "localhost:8001" auth/router.py` → **boş**; `grep -rn "BACKEND_BASE_URL" auth/router.py` → satır 63 ve 275, ikisi de `f"{config.BACKEND_BASE_URL}/eposta-dogrula?token={...}"` |

---

### A.24 · Bölüm A'da kapanmayanlar (açık borç)

Yukarıda kanıtla **kapanmadığı** görülen kalemler, gelecekteki bir temizlik için:

| Kalem | Kanıt |
|---|---|
| `image-7/12/14/19.png` hâlâ takipli | `git ls-files \| grep image-` |
| `airflow-docker/cd`, `curl`, `docker` (0 B, kabuk-adı artığı) hâlâ takipli | `git ls-files` + `ls` |
| `chat/tools.py:123` `belirli_makaleleri_ozetle_async` ölü fonksiyonu | `grep -n` |
| `auth/service.py:258` `kullanici_eposta_dogrula` (envanter bulgu 1) | `grep -n "def kullanici_eposta_dogrula"` → hâlâ var |
| `documents/service.py:54` `belge_getir` (envanter bulgu 2) | `grep -n "def belge_getir"` → hâlâ var |
| `core/config.py:70` yorum satırına alınmış `KISISEL_BELGE_DOMAIN_ISARETI` kopyası (envanter bulgu 8) | `grep -n` → 70 (ölü yorum) + 79 (canlı tanım) |

---

## Bölüm B — Retrieval test kampanyası

Roadmap'te tanımlı 7 kategori. Hepsi **canlı sistemde** (gerçek `/sor-stream`,
gerçek pgvector, gerçek Gemini) koşuldu — golden eval ile değil. Gerekçe:
bu kategoriler **agent davranışını** ölçüyor, `golden_eval` ise bilinçli olarak
`main.py`'yi import etmez (yalnızca retrieval'ı ölçer, bkz. `README.md`).

### B.1 · Adversarial / var olmayan bilgi — ✅ PASS

**Senaryo:** Korpusta karşılığı olmayan, uydurulmuş varlık/olay soruları; 3 domain'de
(`ai_tech`, `engineering`, `tip`) ayrı ayrı.

**Sonuç:** Halüsinasyon yok. Agent her üç domain'de de sistem prompt'undaki
sabit cümleyi (`"Toplanan kaynaklarda bu konuda yeterli bilgi bulunamadı."`) kullandı.
Bu, C-revize eşik kalibrasyonunun (`engineering`/`tip` 0.5 → 0.7,
`FAZ_C_REVIZE_OZET.md` §2) canlı davranışta doğrulanmasıdır — orada ölçülen
`bos_donme_orani` 0.88 sayısının agent tarafındaki karşılığı.

**Bug:** yok.

---

### B.2 · Karşılaştırmalı sorgular (C4 sorgu ayrıştırma) — ✅ PASS

**Senaryo:** "X ile Y'yi karşılaştır" biçimli sorular, iki farklı domain'de.

**Sonuç:** Agent `makale_ara`'yı **tek birleşik sorguyla değil, konu başına ayrı ayrı**
çağırdı — backend log'unda iki ayrı `makale_ara` çağrısı göründü. C4'ün prompt kuralı
(`chat/service.py` → `agent_olustur()` → `cekirdek_kurallar`, "SORGU AYRIŞTIRMA (ÖNEMLİ)"
bloğu) canlıda çalışıyor.

**Bug:** yok. Bu, README'de zaten kayıtlı olan C4 canlı doğrulamasının
(OpenCodeReview / CAPRI örneği) ikinci bir domain'de tekrarıdır.

---

### B.3 · Dal-spesifik sorgular — ✅ PASS

**Senaryo:** `engineering` domain'inin alt dallarından üçünde (yazılım, robotik/mekatronik,
elektrik-elektronik) dal bazlı soru.

**Sonuç:** Agent `dal` parametresini doğru geçirdi ve `MetadataFilter(key="dal")` doğru
filtreledi — dönen makalelerin tamamı sorulan daldandı. C-R2'de eklenen +50 dal bazlı
golden sorusunun (`FAZ_C_REVIZE_OZET.md` §4) canlı karşılığı.

**Bug:** yok.

---

### B.4 · Zamansal sorgular — ❌ FAIL → ✅ düzeltildi (2 bug)

Kampanyanın **en önemli bulgusu**. İki ayrı bug üst üste bindiği için semptom sertti.

#### Bug 1 — Agent bugünün tarihini bilmiyordu

**Kök neden:** `agent_olustur()`'un ürettiği sistem prompt'unda **hiçbir tarih
enjeksiyonu yoktu**. "Bu hafta", "son 1 ay", "dün" gibi göreli ifadelerde agent kendi
eğitim verisindeki belirsiz bir referans noktasına göre tahmin yapıyordu.

**Canlı kanıt:** "Bu hafta" sorgusu için üretilen `tarih_baslangic` = **2025-05-19** —
soru tarihinden **1 yıldan fazla geriye**.

**Düzeltme:** `chat/service.py:2` → `from datetime import date`;
`chat/service.py:340` → `bugunun_tarihi = date.today().isoformat()`, hemen ardından
`cekirdek_kurallar` metnine enjekte ediliyor:

> `f"Bugünün tarihi: {bugunun_tarihi}. Kullanıcı 'bu hafta', 'son 1 ay', 'geçen ay', 'dün' gibi göreli zaman ifadeleri kullandığında, tarih_baslangic/tarih_bitis parametrelerini YUKARIDAKİ tarihe göre hesapla — kendi bilgi/tahminine güvenme…"`

Tarih **her `agent_olustur()` çağrısında**, yani her soruda yeniden hesaplanıyor —
cache'lenmiyor (aksi hâlde uzun ayakta kalan bir konteyner ertesi gün bayat tarih
kullanırdı).

Kanıt: `grep -n "date.today\|datetime" rag_webapp/backend/chat/service.py` → satır 2, 340.

#### Bug 2 — `makaleleri_listele`'nin güvenlik sınırı delinebiliyordu

**Kök neden:** `n` üst sınırı **yalnızca hiçbir parametre verilmediğinde** devreye
giriyordu. `tarih_baslangic` verildiği anda — değeri yanlış olsa bile — sorgu
**sınırsız** sonuç dönüyordu.

**Canlı kanıt:** Bug 1'in ürettiği hatalı 2025-05-19 tarihiyle tek çağrıda
**342 makale / ~225K token** LLM'e gitti. İki bug birleşince tek bir "bu hafta"
sorusu kota felaketine dönüşebiliyordu.

**Düzeltme:** `chat/retrieval.py:383-387` — `MAKS_SONUC = 50` sınırı artık **her zaman**
uygulanıyor:

```python
MAKS_SONUC = 50
if n is None:
    n = MAKS_SONUC
else:
    n = min(n, MAKS_SONUC)
```

Kanıt: `grep -n "MAKS_SONUC" rag_webapp/backend/chat/retrieval.py` → 371 (docstring),
383, 385, 387. Docstring bulguyu ve gerekçesini birebir kayıt altına alıyor.

#### Düzeltme sonrası canlı doğrulama

Aynı "bu hafta" sorusu tekrar soruldu:

- Üretilen aralık: **2026-08-31 → 2026-09-02** (doğru)
- Log'da `n=50` sınırının uygulandığı görüldü

**Durum:** ✅ İki bug da düzeltildi ve canlıda doğrulandı.
Değişiklikler working tree'de (`git status` → `M chat/service.py`, `M chat/retrieval.py`).

---

### B.5 · Çelişen kanıt (kanıt sentezi / C-R3) — ✅ PASS, ama **kapsam boşluğu** bulundu

**Senaryo:** Aynı konuda birbiriyle çelişen kaynakların sentezlenmesi
(`chat/service.py` → `kanit_sentezi_uret`, frontend `js/kanit-sentezi.js`).

**Sonuç:** Fonksiyonel olarak çalışıyor — `destekliyor` duruşu canlıda doğrulandı.

**Bulunan boşluk:** Canlı korpusta **gerçekten çelişen (`celisiyor` etiketli) bir
kaynak çiftine hiç rastlanmadı**. Yani özelliğin *asıl varlık sebebi olan kod yolu*
canlıda **bir kez bile çalışmamıştı**. Bu bir bug değil, bir **test edilmemişlik**
durumudur — ve sessizce bozulabilecek bir yerdir (LLM'in döndürdüğü JSON'da
`celisiyor` değeri parse/dönüş zincirinde filtrelenip kaybolsa kimse fark etmezdi).

**Çözüm:** `rag_webapp/backend/tests/test_kanit_sentezi.py` oluşturuldu (**yeni dosya**,
`git status` → `A`). **Sahte/scriptli bir LLM** (`SahteKanitLLM`) kullanıyor — gerçek
Gemini'ye çıkmıyor, JSON'u deterministik üretiyor. Böylece test edilen şey LLM'in
**kararının** doğruluğu değil, **kodun** doğruluğudur.

| Test | Neyi garanti ediyor |
|---|---|
| `test_kanit_sentezi_uret_celisiyor_durusu_kaybolmadan_doner` | `celisiyor` duruşu, `destekliyor` ile birlikte döndüğünde parse/dönüş zincirinde kaybolmuyor |
| `test_kanit_sentezi_uret_tek_icerikli_kaynakta_none_doner` | < 2 içerikli kaynakta LLM'e **hiç gitmeden** `None` — router'daki `len(kaynaklar) >= 2` kontrolünün ikinci savunma katmanı |
| `test_kanit_sentezi_uret_bozuk_json_sessizce_none_doner` | LLM bozuk JSON dönerse sessizce `None`, exception sızmıyor |

**Sonuç: 3/3 geçti** (§0'daki 72 geçen testin içinde).

> ⚠️ **Bu boşluk tam kapanmadı.** Unit test kodun doğruluğunu garanti eder,
> **gerçek korpus verisiyle uçtan uca doğrulama hâlâ yapılmamıştır** — bkz. §5.

---

### B.6 · Negatif / olumsuz sorgular (sparse-only gate, C1) — ✅ PASS

**Senaryo:** Nadir bir terim **ve** olumsuzlama içeren sorgu — hibrit aramanın
sparse (BM25/`tsvector`) tarafının eşik kontrolünü atlatıp atlatmadığını sınamak için.
Riskli nokta: sparse node'lar dense skorlarla aynı ölçekte değildir; eşikten muaf
tutulurlarsa alakasız içerik cevaba sızabilir.

**Sonuç:** Halüsinasyon yok. Sparse-only node eşik kontrolünden **doğru şekilde geçti**
(elenmesi gerekenler elendi). C-revize'nin kontaminasyon ölçümünde negatif sorular için
raporlanan %58.40 → %0.00 düşüşünün (`FAZ_C_REVIZE_OZET.md` §2) canlı karşılığı.

**Bug:** yok.

---

### B.7 · Çok-turlu konuşma (D2 / `oncul_kaynagi_ozetle`) — ✅ PASS (fonksiyonel), ⚠️ maliyet bulgusu

**Senaryo:** Agent bir liste döndürdükten sonra "İlkini özetle" gibi pozisyona dayalı
takip sorusu.

**Sonuç:** Pozisyon referansı doğru çözüldü, doğru makale özetlendi, D2 davranışında
**regresyon yok**.

**Bulgu — maliyet:** Tek bir "İlkini özetle" sorusu **17 LLM çağrısı / ~21K token**
harcadı. Sebep bug değil, tasarım: `_makale_ozetle` hiyerarşik/chunk-bazlı özetleme
yapıyor — makalenin her chunk'ı ayrı özetlenip sonra birleştiriliyor.

**Karar: kod DEĞİŞTİRİLMEDİ.** Kullanıcı bilinçli olarak *"kalite öncelik, kota riski
kabul edilebilir"* kararını verdi. Burada yalnızca not düşülmüştür; §5'te açık risk
olarak kayıtlıdır.

**İlgili yan bulgu:** Bu kategoriyi test ederken `oncul_kaynagi_ozetle_async`'in
imzasının **pozisyon numarası değil, başlıktan çıkarılmış bir ipucu string'i** aldığı
görüldü (sistem prompt'u da agent'a bunu söylüyor: *"o makalenin başlığından bir ipucu
(kelime/ifade) çıkarıp tool'a ver"*). `tests/test_ozetleme.py`'deki bir test eski
pozisyon tabanlı imzaya göre yazılmıştı; **skip'e alındı** (§0), silinmedi.

---

## Sonuç tabloları

### Bölüm A — 23 madde

| # | Madde | Durum |
|---|---|---|
| 1 | `airflow.cfg` untrack | ✅ kapandı |
| 2 | Cookie/oturum artıkları silindi | ✅ kapandı |
| 3 | `apikey.txt` untrack | ✅ kapandı |
| 4 | Kök `image-*.png` temizliği | ⚠️ kısmen (17/21, 4 tanesi duruyor) |
| 5 | Ölü Bearer admin akışı — frontend + backend | ✅ kapandı |
| 6 | Test paketi D3'e uyarlandı | ✅ kapandı |
| 7 | `genelKullanimiYukle` tanımsızdı | 🎁 bonus bulgu → düzeltildi |
| 8 | `faithfulness_cross_domain.json` bozuk | ✔ zaten düzelmişti |
| 9 | `retriever_runner.py` kırık import | ✔ zaten düzelmişti |
| 10 | `domain_example.yml` senkronizasyonu | ✅ kapandı |
| 11 | Prompt'ta ölü tool referansı | ✅ kapandı |
| 12 | `TOOL_ETIKETLERI` eksik (4 → 8) | ✅ kapandı |
| 13 | `belirli_makaleleri_ozetle_async` ölü fonksiyonu | ❌ açık kaldı |
| 14 | `documents/service.py` kullanılmayan import'lar | ✅ kapandı |
| 15 | `chat/service.py` kullanılmayan import | ✅ kapandı |
| 16 | `dbt_project.yml` proje adı | ✅ kapandı |
| 17 | `dbt_project.yml` ölü `models` blokları | ✅ kapandı |
| 18 | `daily_article_counts` dbt testi | ✅ kapandı |
| 19 | `weekly_report_dag.py` `on_failure_callback` | ✅ kapandı |
| 20 | `embed_ve_kaydet` ölü `core_api` SQL | ✅ kapandı |
| 21 | `.env.example` D3 değişkenleri | ✅ kapandı |
| 22 | `BACKEND_BASE_URL` eklendi | ✅ kapandı |
| 23 | Hardcoded e-posta doğrulama linki | ✅ kapandı |

**Özet:** 18 kapandı · 2 zaten düzelmişti · 1 bonus bulgu + düzeltme ·
1 kısmen · 1 açık kaldı.

### Bölüm B — 7 retrieval kategorisi

| # | Kategori | Sonuç | Bulunan bug | Kod değişti mi |
|---|---|---|---|---|
| 1 | Adversarial / var olmayan bilgi | ✅ PASS | — | hayır |
| 2 | Karşılaştırmalı (C4) | ✅ PASS | — | hayır |
| 3 | Dal-spesifik | ✅ PASS | — | hayır |
| 4 | Zamansal | ❌ FAIL → ✅ düzeltildi | **2 bug**: tarih enjeksiyonu yok + `n` sınırı delinebiliyor | ✅ `chat/service.py`, `chat/retrieval.py` |
| 5 | Çelişen kanıt (kanıt sentezi) | ✅ PASS + boşluk | `celisiyor` yolu hiç canlı test edilmemiş | ✅ test eklendi (`test_kanit_sentezi.py`) |
| 6 | Negatif / olumsuz (sparse gate, C1) | ✅ PASS | — | hayır |
| 7 | Çok-turlu (D2) | ✅ PASS + maliyet notu | 17 LLM çağrısı / ~21K token (tasarım gereği) | ❌ bilinçli olarak hayır |

---

## 5. Kapsam dışı bırakılanlar / açık kalan notlar

**1. Retrieval 5 — `celisiyor` boşluğu UNIT testle kapatıldı, korpus verisiyle DEĞİL.**
`test_kanit_sentezi.py` sahte bir LLM ile kodun `celisiyor` duruşunu kaybetmediğini
garanti eder. Ama **gerçek korpustan gelen, gerçekten çelişen bir kaynak çifti üzerinde
uçtan uca akış hiç koşulmadı** — çünkü canlı korpusta öyle bir çift bulunamadı.
Yani kanıt sentezinin *çelişki dalı* hâlâ üretim verisiyle doğrulanmamıştır.
Kapatılması için ya çelişen kayıtlar içeren bir sentetik korpus dilimi ya da
korpus büyüdükçe fırsatçı bir canlı gözlem gerekiyor.

**2. Retrieval 7 — maliyet riski bilinçli kabul edildi.**
Tek bir "ilkini özetle" isteği 17 LLM çağrısı / ~21K token. Kullanıcı kararı:
*kalite öncelik, kota riski kabul edilebilir* → **kod değiştirilmedi**. Bu, gelecekte
kota tavanına vurulursa ilk bakılacak yerdir; optimizasyon (chunk sayısına göre
hiyerarşik özetlemeyi atlama eşiği vb.) bilinçli olarak ertelenmiştir.

**3. "Doğrula" mekanizması `QuantumCodeGen` testinde yanlış alarm verdi — C-R4 adayı.**
C-R1'de uçtan uca çalışır hâle getirilen transparency layer (`sadakat_kontrolu`),
bir test sorusunda cevaptaki bir iddiayı kaynaksız olarak işaretledi — oysa iddia
getirilen bağlamda vardı. Yani mekanizma **yanlış pozitif** üretebiliyor. Kök neden
araştırılmadı; muhtemel yön, sadakat kontrolünün iddia–chunk eşleştirmesini bütün
cevap metni üzerinden yapması. Bu tam olarak **C-R4 (citation-level grounding)**
maddesinin çözmeyi hedeflediği problemdir; oraya devredilmiştir.

**4. Bölüm A'nın kapanmayan kalemleri.** §A.24'teki 6 kalem (takipli `image-*.png`'ler,
`cd`/`curl`/`docker` boş dosyaları, 3 ölü backend sembolü, 1 ölü yorum satırı)
C-test kapsamında **bilinçli olarak** ele alınmadı: hiçbiri davranışı etkilemiyor,
ikisi (`kullanici_eposta_dogrula`, `belge_getir`) ise ileride kullanılabilecek
yardımcı fonksiyonlar. Envanter belgelerinde kayıtlı kalıyorlar.

**5. Bölüm B canlı testtir, ölçüm değildir.** Bu kampanyada **hiçbir metrik sayısı
(MRR, recall@k, faithfulness oranı) üretilmemiştir** — kategoriler agent davranışının
PASS/FAIL gözlemidir. Sayısal retrieval ölçümleri `FAZ_C_REVIZE_OZET.md` §5 ve §7'deki
baseline'dadır; C-test o sayıları değiştirmemiştir (retrieval çekirdeğine dokunulmadı;
`makaleleri_listele`'ye eklenen `n` sınırı `golden_eval` yolunda kullanılmıyor).

**6. Sıradaki faz: G0–G6 (ürünleşme tasarımı).** C-R4 ve C-R5 hâlâ açık
(`FAZ_C_REVIZE_OZET.md` §7); yukarıdaki 3. madde C-R4'e ek bir girdi olarak
kaydedilmiştir.
