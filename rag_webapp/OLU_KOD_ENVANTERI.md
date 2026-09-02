# Ölü Kod Envanteri

> Tarama tarihi: 2026-08-20
> Kapsam: `rag_webapp/backend/main.py`, `rag_webapp/backend/tools.py`, `rag_webapp/frontend/index.html`
> Not: Bu rapor **sadece analizdir**. Hiçbir kod dosyası değiştirilmemiştir.

> **GÜNCELLEME — 2026-09-02 (Faz C-test).** Bu envanterin **A, B, C bölümlerindeki
> ölü Bearer admin zincirinin tamamı SİLİNDİ ✅** (commit `0cc0d01`), aşağıda önerilen
> silme sırasına uyularak. Aşağıdaki tespit metinleri ve satır numaraları **tarihsel
> kanıt olarak olduğu gibi bırakılmıştır** — modülerleştirme (Faz F2) sonrası dosya
> yapısı zaten değişmişti, güncel karşılıkları
> `rag_webapp/backend/OLU_KOD_ENVANTERI.md` §3'tedir.
>
> | Bölüm | Ne oldu |
> |---|---|
> | **A** (`index.html`, A1–A17) | ✅ Silindi — `index.html`'den 154 satır (iki overlay bloğu), `admin.js`'den 12 ölü fonksiyon, `app.js`'den ESC listesi girdileri. **A3'ün duplike-id hatası** (Cache/Domains/Feedback verilerinin görünmez eski panele yazılması) böylece giderildi |
> | **B** (`main.py` → `admin/router.py`) | ✅ Silindi — 6 ölü endpoint (`/admin/giris`, `/admin/cikis`, `/admin/panel`, `GET/POST /admin/ayarlar`, `/admin/girisler`, `/admin/istatistikler`) |
> | **C** (`tools.py` → `admin/service.py`) | ✅ Silindi — C1–C4 (`admin_giris_logla`, `admin_giris_loglarini_getir`, `sistem_ayari_getir`, `sistem_ayari_kaydet`) `admin/service.py` dosyasının tamamıyla birlikte gitti. **C5 (`kullanici_eposta_dogrula`) DURUYOR** (`auth/service.py:258`) |
> | **D1–D3** (test bağımlılıkları) | ✅ Karar verildi: `test_admin_ayarlar.py` silindi, `test_api_endpoints.py`'deki Bearer testleri çıkarıldı, kalan paket cookie + `is_admin` akışına taşındı |
> | **D7** (prompt'ta olmayan araç) | ✅ Kapandı — prompt `oncul_kaynagi_ozetle`'ye yönlendiriyor |
> | **B13** (`belirli_makaleleri_ozetle_async`) | ⚠ İmport/referans kesildi ama **fonksiyonun kendisi duruyor** (`chat/tools.py:123`) |
>
> **Tablolar (`admin_giris_loglari`, `sistem_ayarlari`) bilinçli olarak duruyor** —
> yalnızca onları okuyan kod yolu silindi; `core/db.py` şemasında hâlâ oluşturuluyorlar.
> Kanıtlı döküm: `Documents/FAZ_C_TEST_OZET.md` §A.5.
> Satır numaraları tarama anındaki çalışma kopyasına (commit `df1d92b` + working tree) aittir.

## Yöntem

Her aday için üç dosyanın tamamında (`grep -n`) sembol araması yapıldı; ayrıca
`rag_webapp/backend/tests/` klasörü ve proje kökü de tarandı (test bağımlılıkları
"silinirse etkilenen bağımlılık" sütununda ayrıca belirtildi). Bir sembol yalnızca
(a) tanımlandığı satırda, (b) yorum/docstring içinde ve (c) yine ölü olduğu kanıtlanmış
başka bir bloktan çağrıldığında **ölü** kabul edildi.

**Ana bulgu:** D3 fazında `admin-panel-buyuk-overlay` tabanlı eski admin paneli,
profil menüsünden açılan yeni `ayarlar-overlay` paneliyle değiştirilmiş; eski panelin
HTML'i, JS fonksiyonları ve onu besleyen backend endpoint'leri dosyalarda kalmış ama
hiçbir giriş noktasından erişilemiyor. Zincirin kökü şu: **`adminPaneliAc()` ve
`adminModalAc()` fonksiyonlarını çağıran canlı hiçbir kod yok.**

---

## Kesin Ölü - Güvenle Silinebilir

### A. frontend/index.html - Eski admin giriş modalı zinciri

**Zincirin kökü (kanıt):**
- `adminModalAc` → tanım satır 2107; tek çağıran satır 2465, o da `oturumSonaErdiKapat()` içinde.
- `oturumSonaErdiKapat` → tanım satır 2463; çağıranlar: satır 1181 (`onclick`, ölü HTML bloğu içinde) ve satır 2630 (`ESC_KAPATMA_SIRASI` girdisi).
- `oturum-sona-erdi-overlay` → **hiçbir yerde görünür yapılmıyor**: `modalAc(` çağrılarının tam listesi (satır 1505, 1535, 1770, 1796, 2115, 2181, 2273, 2570, 2594, 2618, 2831, 3137) arasında yok; `.style.display` ile de set edilmiyor (tek referanslar: 1174 tanım, 2464 `modalKapat`, 2630 ESC listesi). ESC işleyicisi yalnızca `el.style.display === "flex"` ise tetiklendiği için bu girdi hiç ateşlenemez.
- Dolayısıyla `adminModalAc` → `admin-overlay` zincirinin tamamı erişilemez.

| # | Satır aralığı | Ne | Ölü olma kanıtı |
|---|---|---|---|
| A1 | 1016–1049 | `<div id="admin-overlay">` bloğu (içindeki `admin-modal`, `admin-giris-form`, `admin-sifre-input`, `admin-hata`, `admin-panel-icerik` dahil) | `modalAc("admin-overlay")` yalnızca satır 2115'te, `adminModalAc()` içinde. `adminModalAc` sadece ölü `oturumSonaErdiKapat`'tan çağrılıyor. Başka hiçbir `getElementById("admin-overlay")` / `.style.display` erişimi yok. |
| A2 | 1174–1184 | `<div id="oturum-sona-erdi-overlay">` bloğu | Yukarıdaki kanıt: hiçbir yerden görünür yapılmıyor. |
| A3 | 1253–1361 | `<div id="admin-panel-buyuk-overlay">` bloğu (eski 6 sekmeli admin paneli: `admin-sekme-general/account/usage/cache/domains/feedback`) | `modalAc("admin-panel-buyuk-overlay")` yalnızca satır 2273, `adminPaneliAc()` içinde. `adminPaneliAc` tanımı satır 2272 — **tüm dosyada başka referansı yok** (`grep adminPaneliAc` → sadece 2272). Yerini satır 2826 `ayarlarModaliAc()` / `ayarlar-overlay` aldı (satır 963 `onclick="ayarlarModaliAc()"`). |
| A4 | 2101–2105 | `let adminToken = localStorage.getItem("adminToken")` + `_adminPanelBtn` başlangıç bloğu | `adminToken` okunan/yazılan tüm satırlar: 2101, 2104, 2108, 2146, 2147, 2163, 2168, 2169, 2398, 2472, 2494 — **hepsi bu listedeki ölü fonksiyonların içinde**. `_adminPanelBtn` = `getElementById("admin-panel-btn")`; `id="admin-panel-btn"` attribute'u HTML'de **hiç yok** (grep `id="admin-panel-btn"` → 0 sonuç), yani her zaman `null`. |
| A5 | 2107–2122 | `adminModalAc()`, `adminModalKapat()` | Yukarıdaki A zinciri. `adminModalKapat` çağrıları: 1031/1043 (ölü A1 bloğu), 2172 (ölü `adminCikisYap`), 2637 (ölü ESC girdisi). |
| A6 | 2124–2132 | `konumTahminiAl()` (ipapi.co çağrısı) | Tek çağıran satır 2137, `adminGirisYap()` içinde (ölü). |
| A7 | 2134–2157 | `adminGirisYap()` → `POST /admin/giris` | Tek çağıran satır 1029 `onclick`, ölü A1 bloğunun içinde. |
| A8 | 2159–2173 | `adminCikisYap()` → `POST /admin/cikis` | Tek çağıran satır 1040 `onclick`, ölü A1 bloğunun içinde. |
| A9 | 2272–2280 | `adminPaneliAc()`, `adminPaneliKapat()` | `adminPaneliAc`: hiç çağrılmıyor. `adminPaneliKapat` çağrıları: 1274 (ölü A3 bloğu), 2171 (ölü `adminCikisYap`), 2636 (ölü ESC girdisi). |
| A10 | 2282–2296 | `adminSekmeAc(sekme)` | Çağıranlar: 2274 (ölü `adminPaneliAc`) ve 1261–1271 `onclick`'leri (hepsi ölü A3 bloğunda). Ayrıca `admin-sekme-${s}` id'leri sadece A3 içinde tanımlı. |
| A11 | 2396–2405 | `genelAyarlariYukle()` → `GET /admin/ayarlar` | Tek çağıran satır 2275, ölü `adminPaneliAc` içinde. Yazdığı `ayar-isim-input` (satır 1284) sadece ölü A3 bloğunda var. Yeni panelin General sekmesi bunun yerine `genel-ad-input`/`genel-soyad-input` (satır 2923+) ve `GET /ben` kullanıyor. |
| A12 | 2463–2466 | `oturumSonaErdiKapat()` | A2 kanıtı. |
| A13 | 2468–2488 | `hesapGirisleriniYukle()` → `GET /admin/girisler` | Tek çağıran satır 2291, ölü `adminSekmeAc` içinde. Yazdığı `admin-giris-listesi` (satır 1312) sadece ölü A3 bloğunda. Yeni Account sekmesi satır 3064'te `GET /hesabim/giris-gecmisi` kullanıyor. |
| A14 | 2490–2533 | `kullanimDetayiniYukle()` → `GET /admin/kullanim-detay` (Bearer header'lı) | Tek çağıran satır 2292, ölü `adminSekmeAc` içinde. Yazdığı `admin-usage-icerik` (satır 1317) sadece ölü A3 bloğunda. **Endpoint'in kendisi ölü değil** — yeni Usage sekmesi satır 3029'da aynı endpoint'i cookie ile çağırıyor. |
| A15 | 2630, 2636, 2637 | `ESC_KAPATMA_SIRASI` içindeki `oturum-sona-erdi-overlay`, `admin-panel-buyuk-overlay`, `admin-overlay` girdileri | Üç overlay de hiçbir zaman `display:flex` olamadığı için (A1/A2/A3) bu girdiler asla eşleşmez. |
| A16 | 166–179 ve 422 (`body.dark #admin-btn` seçicisi) | `#admin-btn` CSS kuralları | `id="admin-btn"` attribute'u HTML'de **hiç yok** (grep → 0 sonuç). Sadece CSS'te 3 yerde geçiyor. |
| A17 | 424 (`body.dark #admin-panel-btn` seçicisi) | `#admin-panel-btn` CSS kuralı | `id="admin-panel-btn"` attribute'u HTML'de yok (A4). |

> ⚠ **A3 silinmeden ÖNCE okunması gereken not — bu bir canlı hatadır:**
> Ölü A3 bloğu, yeni panelin JS template'lerinde **birebir aynı id'leri** taşıyor:
> `admin-cache-ozet` (1323 vs 2883), `admin-cache-listesi` (1328 vs 2886),
> `domains-yaml-textarea` (1337 vs 2898), `domains-yaml-mesaj` (1345 vs 2903),
> `admin-feedback-uyari` (1352 vs 2911), `admin-feedback-istatistik` (1355 vs 2912),
> `admin-feedback-listesi` (1356 vs 2913).
> Duplike id durumunda `getElementById` **DOM'da ilk geleni** döndürür — yani ölü A3
> bloğundaki gizli elemanları. Bu yüzden `cacheListesiniYukle`, `domainsYamlYenile`,
> `feedbackListesiniYukle` verilerini görünmez eski panele yazıyor olmalı; yeni panelin
> Cache/Domains/Feedback sekmeleri boş görünüyor olabilir. **A3'ün silinmesi bu hatayı
> düzeltir.** Aynı çakışma `.tema-btn` sınıfı için de var (1290–1296 vs 2934–2936):
> `querySelectorAll(".tema-btn")` ölü butonları da geziyor (zararsız ama gereksiz).

### B. backend/main.py - Eski Bearer token auth sistemi

Frontend'de bu endpoint'lere giden **tek** çağrılar A bölümündeki ölü fonksiyonlardaydı.
`grep "API_BASE}/"` ile frontend'deki tüm fetch çağrıları listelendi; aşağıdaki
endpoint'lerin canlı çağıranı yok.

| # | Satır aralığı | Ne | Ölü olma kanıtı |
|---|---|---|---|
| B1 | 105–106 | `ADMIN_PASSWORD`, `ADMIN_TOKEN_SURESI` sabitleri | Kullanıldıkları tek yerler: 669 (`admin_giris`), 683 (`admin_dogrula`) — ikisi de ölü. |
| B2 | 109 | `gecerli_admin_tokenlari = {}` | Kullanıldığı satırlar: 672, 680, 684, 784 — hepsi ölü B4/B5/B12 içinde. |
| B3 | 290–293 | `class AdminGirisIstegi(BaseModel)` | Tek kullanım satır 668, ölü `/admin/giris` imzasında. |
| B4 | 667–674 | `@app.post("/admin/giris")` | Frontend'deki tek çağıran satır 2139 = ölü `adminGirisYap()`. |
| B5 | 676–686 | `def admin_dogrula(...)` (Bearer header doğrulaması) | `Depends(admin_dogrula)` kullanan endpoint'ler: 691, 704, 712, 721, 750 — **beşi de bu tabloda ölü**. Diğer tüm admin endpoint'leri `admin_kullanici_dogrula` (satır 601, cookie + `is_admin`) kullanıyor. 511 ve 604'teki geçişler sadece yorum/docstring. |
| B6 | 690–692 | `@app.get("/admin/panel")` | Frontend'de `/admin/panel` string'i **hiç geçmiyor** (grep → 0 sonuç). |
| B7 | 694–696 | `class AyarlarIstegi(BaseModel)` | Tek kullanım satır 712, ölü `PUT /admin/ayarlar` imzasında. |
| B8 | 703–708 | `@app.get("/admin/ayarlar")` | Frontend'deki tek çağıran satır 2398 = ölü `genelAyarlariYukle()`. |
| B9 | 711–717 | `@app.put("/admin/ayarlar")` | Frontend'de `PUT /admin/ayarlar` çağrısı **hiç yok** (yeni General sekmesi `PUT /ben` kullanıyor, satır 2429). Sadece testte çağrılıyor. |
| B10 | 720–722 | `@app.get("/admin/girisler")` | Frontend'deki tek çağıran satır 2472 = ölü `hesapGirisleriniYukle()`. |
| B11 | 749–755 | `@app.get("/admin/istatistikler")` | Frontend'de `/admin/istatistikler` string'i **hiç geçmiyor** (grep → 0 sonuç). |
| B12 | 780–785 | `@app.post("/admin/cikis")` | Frontend'deki tek çağıran satır 2161 = ölü `adminCikisYap()`. Kullanıcı çıkışı ayrı endpoint: `POST /cikis` (satır 620, satır 3263'ten çağrılıyor). |
| B13 | 33 | `belirli_makaleleri_ozetle_async` import'u | Import bloğundan sonraki gövdede **0 kullanım**. `FunctionTool.from_defaults` çağrılarının tamamı (147, 158, 168, 177, 188) kontrol edildi — bu fonksiyon araç olarak kayıtlı değil. Satır 184'teki geçiş sadece başka bir aracın açıklama metni (bkz. D7). |
| B14 | 46–49 | `admin_giris_logla`, `admin_giris_loglarini_getir`, `sistem_ayari_getir`, `sistem_ayari_kaydet` import'ları | Tek kullanım yerleri sırasıyla 673, 722, 706–707, 714–716 — hepsi B4/B8/B9/B10 içinde ölü. |

### C. backend/tools.py

| # | Satır aralığı | Ne | Ölü olma kanıtı |
|---|---|---|---|
| C1 | 439–448 | `def admin_giris_logla(cihaz, konum)` | `tools.py` içinde başka çağıran yok; `main.py`'deki tek çağıran satır 673 (ölü `/admin/giris`). **Test bağımlılığı var** — bkz. özet tablo. |
| C2 | 788–792 | `def admin_giris_loglarini_getir(n)` | `tools.py` içinde başka çağıran yok; `main.py`'deki tek çağıran satır 722 (ölü `/admin/girisler`). Test bağımlılığı var. |
| C3 | 795–797 | `def sistem_ayari_getir(anahtar, varsayilan)` | Tüm proje taraması: `main.py:706-707` (ölü `GET /admin/ayarlar`) + `tests/test_admin_ayarlar.py`. Başka çağıran **yok**. |
| C4 | 800–810 | `def sistem_ayari_kaydet(anahtar, deger)` | Tüm proje taraması: `main.py:714-716` (ölü `PUT /admin/ayarlar`) + `tests/test_admin_ayarlar.py`. Başka çağıran **yok**. |
| C5 | 607–616 | `def kullanici_eposta_dogrula(kullanici_id)` | `tools.py`, `main.py`, `tests/` ve tüm proje genelinde **sıfır referans**. (Yerini `eposta_dogrulama_tokenini_kullan` almış görünüyor.) İstenen listede yoktu, genel tarama sırasında bulundu. |

> **`admin_giris_loglari` tablosu (tools.py:126–131) ve `sistem_ayarlari` tablosu:**
> Görev tanımı gereği tablo/veri tarafı için silme önerisi yapılmıyor. Yalnızca yukarıdaki
> Python fonksiyonlarının ölü olduğu raporlanmıştır. Tablolar `tests/conftest.py:88,109`'da
> da kuruluyor.

---

## Belirsiz - Elle Kontrol Gerekiyor

| # | Yer | Konu | Neden belirsiz |
|---|---|---|---|
| D1 | `tests/test_api_endpoints.py:33–70` | Eski Bearer auth'un **tek gerçek tüketicisi artık test paketi** | `/admin/giris`, `/admin/panel`, `/admin/girisler`, `/admin/ayarlar` (GET+PUT) sadece burada çağrılıyor; `monkeypatch.setattr(main, "ADMIN_PASSWORD", ...)` (satır 48, 63) da öyle. Yani B1–B12'yi silmek bu testleri **kıracak**. Karar gerekiyor: testler de silinsin mi, yoksa cookie+`is_admin` akışına mı taşınsın? |
| D2 | `tests/test_api_endpoints.py:56–58` | Testler Bearer header ile `/admin/kullanim-detay`, `/admin/cache-listesi`, `/admin/geri-bildirimler` çağırıyor | Bu üç endpoint artık `Depends(admin_kullanici_dogrula)` (cookie) kullanıyor. Testler muhtemelen **şu an zaten kırık** (401 dönmeli, `assert ... == 200`). Bu görevde pytest çalıştırılmadı; elle doğrulanmalı. |
| D3 | `tests/test_admin_ayarlar.py` (tüm dosya) | C1–C4 fonksiyonlarını doğrudan test ediyor | Fonksiyonlar silinirse bu dosyanın tamamı silinmeli/güncellenmeli. |
| D4 | `main.py:44` `gunluk_kullanim_son_7_gun` import'u | Şu an ölü **değil** ama B11 silinirse ölü olur | Tek kullanımı satır 753 (`/admin/istatistikler`). B11 silinirse hem import (44) hem `tools.py`'deki fonksiyon çağrısız kalır. |
| D5 | `main.py:2` `Header` import'u | Şu an ölü **değil** ama B5+B12 silinirse ölü olur | `Header` gövdede yalnızca 676 ve 781'de kullanılıyor; ikisi de ölü. Bu ikisi gidince import satırından çıkarılmalı. |
| D6 | `main.py:19` `secrets` import'u | Kısmen | İki kullanım: 381 (Google OAuth `state` — **AKTİF**) ve 671 (ölü `/admin/giris`). Import **kalmalı**. |
| D7 | `main.py:184` | Agent prompt'unda `belirli_makaleleri_ozetle` aracına yönlendirme | Bu isimde kayıtlı bir `FunctionTool` yok (B13). Ölü kod değil ama **yanlış prompt**: LLM'e var olmayan bir araca yönlendiriliyor. Muhtemelen `oncul_kaynagi_ozetle` kastedilmiş. Ürün kararı gerekiyor — metin düzeltilsin mi, yoksa fonksiyon araç olarak kaydedilsin mi? |
| D8 | `frontend/index.html:1369–1371` | Yorum: "Admin endpoint'leri (Bearer header kullanıyor) bundan etkilenmez" | Kod değil ama artık yanlış; A/B temizliğiyle birlikte güncellenmeli. |
| D9 | `backend/config.py:30–31` | `ADMIN_PASSWORD`, `ADMIN_TOKEN_SURESI` env okumaları | B1 silinirse tek tüketicileri kalmaz. `config.py` bu görevin kapsamında değildi; `.env` / deploy dosyalarına etkisi elle kontrol edilmeli. |
| D10 | `frontend/index.html:2869–2876` | `ayarSekmesiniGoster` içindeki fallback dalı (`"${sekmeId}" sekmesi — içerik yakında eklenecek`) | Ölü değil ama altı sekmenin altısı da açıkça ele alındığı için bu dal pratikte erişilemez olabilir. Bilinçli bir emniyet dalı mı, artık mı — karar gerekiyor. |

---

## Aktif - Yanlışlıkla Ölü Sanılabilecek Ama SİLİNMEMELİ

| Ad | Yer | Neden aktif (kanıt) |
|---|---|---|
| **`adminFetch`** | `index.html:2451–2460` | **AKTİF, SİLİNMEMELİ.** Üç canlı çağıranı var: `domainsYamlYenile` (2310), `domainsYamlKaydet` (2324), `feedbackListesiniYukle` (2346). Bu üçü de yeni `ayarlar-overlay` panelinin `domainsSekmesiniCiz` (2905) / `feedbackSekmesiniCiz` (2915) template'lerinden çağrılıyor. Artık Bearer değil cookie kullanıyor (2452–2455 yorumu). |
| `admin_kullanici_dogrula` | `main.py:601–610` | Yeni auth. 9 endpoint `Depends(admin_kullanici_dogrula)` kullanıyor (644, 649, 725, 734, 739, 745, 762, 771, 937). |
| `GET /admin/kullanim-detay` | `main.py:724–730` | Yeni Usage sekmesi satır 3029'dan cookie ile çağırıyor. (Sadece **eski** çağıran `kullanimDetayiniYukle` ölü.) |
| `GET /admin/cache-listesi`, `POST /admin/cache/sil`, `POST /admin/cache/tumunu-sil` | `main.py:733–746` | `cacheListesiniYukle` (2540), `tekCacheSil` (2581), `cacheTumunuSil` (2603) — hepsi yeni panelden canlı. |
| `GET/PUT /admin/domains-config` | `main.py:761–778` | `adminFetch` üzerinden canlı (2310, 2324). |
| `GET /admin/geri-bildirimler` | `main.py:937` | `feedbackListesiniYukle` (2346) üzerinden canlı. |
| `GET /admin/kullanicilar`, `PUT .../aktiflik` | `main.py:644, 649` | Frontend 3088, 3149'dan canlı. |
| `cacheListesiniYukle` / `domainsYamlYenile` / `domainsYamlKaydet` / `feedbackListesiniYukle` | `index.html:2535 / 2306 / 2321 / 2337` | Yeni panelin `cacheSekmesiniCiz` (2888), `domainsSekmesiniCiz` (2905), `feedbackSekmesiniCiz` (2915) fonksiyonlarından çağrılıyor. İsimleri "admin" bağlamında olduğu için ölü sanılabilir. |
| `genelAyarlariKaydet` | `index.html:2421–2449` | Canlı: yeni General template'indeki `onclick` (2940). Eski A3 bloğundaki `onclick` (1303) ölü ama fonksiyon aktif. |
| `temaSec` / `temaUygula` / `seciliTema` | `index.html:2408, 2264, 2407` | Canlı: yeni General template'indeki `.tema-btn` butonları (2934–2936) ve 2946–2948. Sadece **çağıran** satır 2401 (`genelAyarlariYukle` içinde) ölü. |
| `cache_istatistikleri`, `gunluk_kullanim_getir` | `main.py:45, 40` | Ölü `/admin/istatistikler` dışında canlı kullanımları var (735; 727, 921). |
| `admin_giris_loglari` / `sistem_ayarlari` tabloları | `tools.py:126–131` + `tests/conftest.py:88,109` | Şema/veri konusu. Fonksiyonlar ölü olsa da tablo silme önerisi bu raporun kapsamı dışında. |

---

## Özet Tablo

| Dosya | Satır | Ad | Durum | Silinirse etkilenen bağımlılık |
|---|---|---|---|---|
| index.html | 166–179 | `#admin-btn` CSS | Kesin ölü | Yok (id HTML'de mevcut değil) |
| index.html | 422 | `body.dark #admin-btn` seçicisi | Kesin ölü | Yok |
| index.html | 424 | `body.dark #admin-panel-btn` seçicisi | Kesin ölü | Yok |
| index.html | 1016–1049 | `#admin-overlay` bloğu | Kesin ölü | A5, A7, A8 fonksiyonları (onlar da ölü) |
| index.html | 1174–1184 | `#oturum-sona-erdi-overlay` bloğu | Kesin ölü | A12 (ölü) |
| index.html | 1253–1361 | `#admin-panel-buyuk-overlay` bloğu | Kesin ölü | **Silinmesi duplike-id hatasını düzeltir** (A3 notu). A10/A11/A13/A14 onclick'leri. `genelAyarlariKaydet`, `domainsYamlYenile`, `temaSec` bu blokta da onclick'e sahip ama **fonksiyonlar aktif, korunmalı** |
| index.html | 2101–2105 | `adminToken`, `_adminPanelBtn` | Kesin ölü | A7/A8/A11/A13/A14 (hepsi ölü) + `localStorage["adminToken"]` artefaktı |
| index.html | 2107–2122 | `adminModalAc`, `adminModalKapat` | Kesin ölü | ESC listesi 2637 |
| index.html | 2124–2132 | `konumTahminiAl` | Kesin ölü | Yok (ipapi.co dış çağrısı da kalkar) |
| index.html | 2134–2157 | `adminGirisYap` | Kesin ölü | `POST /admin/giris` (B4) |
| index.html | 2159–2173 | `adminCikisYap` | Kesin ölü | `POST /admin/cikis` (B12) |
| index.html | 2272–2280 | `adminPaneliAc`, `adminPaneliKapat` | Kesin ölü | ESC listesi 2636 |
| index.html | 2282–2296 | `adminSekmeAc` | Kesin ölü | A11/A13/A14 + canlı `cacheListesiniYukle`/`domainsYamlYenile`/`feedbackListesiniYukle` çağrıları (bu fonksiyonlar yeni panelden ayrıca çağrılıyor, korunmalı) |
| index.html | 2396–2405 | `genelAyarlariYukle` | Kesin ölü | `GET /admin/ayarlar` (B8); `temaSec` aktif kalır |
| index.html | 2463–2466 | `oturumSonaErdiKapat` | Kesin ölü | ESC listesi 2630 |
| index.html | 2468–2488 | `hesapGirisleriniYukle` | Kesin ölü | `GET /admin/girisler` (B10) |
| index.html | 2490–2533 | `kullanimDetayiniYukle` | Kesin ölü | `GET /admin/kullanim-detay` **aktif kalmalı** (3029 kullanıyor) |
| index.html | 2630, 2636, 2637 | `ESC_KAPATMA_SIRASI` 3 girdisi | Kesin ölü | A1/A2/A3 blokları ile birlikte |
| index.html | 1369–1371 | Bearer'a atıf yapan yorum | Belirsiz (yorum) | Güncellenmeli |
| main.py | 2 | `Header` import | Belirsiz | B5+B12 silinince ölü olur |
| main.py | 33 | `belirli_makaleleri_ozetle_async` import | Kesin ölü | Yok; ama satır 184 prompt metni yanlış kalır (D7) |
| main.py | 44 | `gunluk_kullanim_son_7_gun` import | Belirsiz | B11 silinince ölü olur |
| main.py | 46–49 | 4 adet `tools` import'u | Kesin ölü | C1–C4 fonksiyonları çağrısız kalır |
| main.py | 105–106 | `ADMIN_PASSWORD`, `ADMIN_TOKEN_SURESI` | Kesin ölü | `config.py:30–31` (D9), `test_api_endpoints.py:48,63` |
| main.py | 109 | `gecerli_admin_tokenlari` | Kesin ölü | B4/B5/B12 |
| main.py | 290–293 | `AdminGirisIstegi` | Kesin ölü | B4 |
| main.py | 667–674 | `POST /admin/giris` | Kesin ölü | `test_api_endpoints.py:33,50,64` **kırılır** |
| main.py | 676–686 | `admin_dogrula` | Kesin ölü | B6/B8/B9/B10/B11 |
| main.py | 690–692 | `GET /admin/panel` | Kesin ölü | `test_api_endpoints.py:38,42,54` **kırılır** |
| main.py | 694–696 | `AyarlarIstegi` | Kesin ölü | B9 |
| main.py | 703–708 | `GET /admin/ayarlar` | Kesin ölü | `test_api_endpoints.py:70` **kırılır**; `sistem_ayari_getir` |
| main.py | 711–717 | `PUT /admin/ayarlar` | Kesin ölü | `test_api_endpoints.py:67` **kırılır**; `sistem_ayari_kaydet` |
| main.py | 720–722 | `GET /admin/girisler` | Kesin ölü | `test_api_endpoints.py:55` **kırılır**; `admin_giris_loglarini_getir` |
| main.py | 749–755 | `GET /admin/istatistikler` | Kesin ölü | `gunluk_kullanim_son_7_gun` çağrısız kalır (D4) |
| main.py | 780–785 | `POST /admin/cikis` | Kesin ölü | `Header` import'u (D5) |
| tools.py | 439–448 | `admin_giris_logla` | Kesin ölü (prod) | `test_admin_ayarlar.py:16,17,25` **kırılır** |
| tools.py | 607–616 | `kullanici_eposta_dogrula` | Kesin ölü | **Hiçbiri** — tüm projede 0 referans |
| tools.py | 788–792 | `admin_giris_loglarini_getir` | Kesin ölü (prod) | `test_admin_ayarlar.py:18,26` **kırılır** |
| tools.py | 795–797 | `sistem_ayari_getir` | Kesin ölü (prod) | `test_admin_ayarlar.py:5,10,12` **kırılır** |
| tools.py | 800–810 | `sistem_ayari_kaydet` | Kesin ölü (prod) | `test_admin_ayarlar.py:9,11` **kırılır** |
| tools.py | 126–131 | `admin_giris_loglari` tablo DDL | **Kapsam dışı** | Görev gereği silme önerisi yapılmadı |
| index.html | 2451–2460 | `adminFetch` | **AKTİF — SİLME** | 3 canlı çağıran (2310, 2324, 2346) |

### Silme sırası önerisi (B5 temizliği için)

1. Önce **A3** (`admin-panel-buyuk-overlay`, 1253–1361) — duplike-id hatasını düzeltir, en yüksek değer.
2. Sonra kalan frontend blokları: A1, A2, A4–A17.
3. Sonra backend endpoint'leri B4, B6, B8–B12 → ardından B5 (`admin_dogrula`) → B1/B2/B3/B7.
4. Sonra import temizliği: B13, B14, D4, D5.
5. En son `tools.py` C1–C4 + ilgili testler (D1–D3 kararı verildikten sonra). C5 bağımsız, her an silinebilir.

---

## Teyit

**Tarama sırasında (2026-08-20)** hiçbir kod dosyasına dokunulmamıştı. `main.py`,
`tools.py` ve `index.html` yalnızca okundu (`sed`, `grep`, salt-okunur Python analiz
script'i). Oluşturulan tek yeni dosya: `rag_webapp/OLU_KOD_ENVANTERI.md`.

**Silme işlemi Faz C-test'te yapıldı (2026-09-02, commit `0cc0d01`)** — yukarıdaki
"Silme sırası önerisi" adım adım uygulandı (önce A3'ün duplike-id'si, sonra kalan
frontend blokları, sonra backend endpoint'leri ve servis katmanı, en son testler).
Kalan tek kalem C5 (`kullanici_eposta_dogrula`) ve B13'ün fonksiyon gövdesidir;
ikisi de `Documents/FAZ_C_TEST_OZET.md` §A.24'te açık borç olarak kayıtlıdır.
