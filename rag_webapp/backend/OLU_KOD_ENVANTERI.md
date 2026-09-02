# Ölü Kod Envanteri — Modülerleştirme Sonrası (backend/)

> Tarama tarihi: **2026-08-25**
> Kapsam: `rag_webapp/backend/` altındaki `core/`, `auth/`, `chat/`, `documents/`,
> `images/`, `admin/` paketleri + `main.py`, `tests/`, `golden_eval/` ve
> `rag_webapp/frontend/index.html` (endpoint çağrıları için).
> Çalışma kopyası: branch `umutcanokumus-patch-1`, commit `9d5d03d` + working tree.
> **Bu rapor SALT ANALİZDİR. Hiçbir kod dosyası değiştirilmemiştir.**

> **GÜNCELLEME — 2026-09-02 (Faz C-test).** Bu envanterdeki bulguların bir kısmı
> C-test'te fiilen silindi (commit `0cc0d01`). Aşağıdaki tablolarda **satır satır**
> işaretlendi (`SİLİNDİ ✅ (C-test)`); tarama tarihindeki tespit metinleri ve satır
> numaraları **değiştirilmedi**. Özet: §1'in 8 bulgusundan 4'ü silindi;
> §2'deki kırık import düzeltildi; **§3'ün tamamı (13 kalem + 4 test-bağımlı)
> silindi** — `admin/service.py` dosyası artık yok. §4'ten S4 ve S5 kapandı.
> Kanıtlı döküm: `Documents/FAZ_C_TEST_OZET.md` §A.5, §A.9, §A.11–A.15, §A.24.

Bu dosya, D3 sonrası yapılan `rag_webapp/OLU_KOD_ENVANTERI.md` taramasının
**modülerleştirme sonrası devamıdır**. Eski dosyadaki frontend (`index.html`)
bulguları hâlâ geçerlidir — o dosya bu taramada değiştirilmedi; burada yalnızca
backend paketleri ve o bulguların yeni dosyalardaki karşılıkları ele alınıyor.

## Yöntem

1. Altı pakette tanımlı **tüm** `def` / `async def` / `class` / modül seviyesi
   sabitler çıkarıldı (`grep -nE "^(def |async def |class |NAME = )"`).
2. Her sembol için `backend/` altındaki tüm `.py` dosyalarında (`main.py`,
   router'lar, `tests/`, `golden_eval/` dahil) `grep -nw` ile referans arandı;
   tanım satırı ve yorum/docstring geçişleri elenerek **gerçek çağrı** sayıldı.
3. Endpoint'ler isimle çağrılmadığı için ayrıca **route path**'leri çıkarılıp
   `rag_webapp/frontend/index.html` içinde arandı; bulunanların çağıran JS
   fonksiyonunun canlı olup olmadığı `rag_webapp/OLU_KOD_ENVANTERI.md`'deki
   zincir kanıtıyla karşılaştırıldı.
4. Kullanılmayan import'lar için `pyflakes` koşuldu.

---

## 1. Kesin Ölü — Hiçbir Yerden Çağrılmıyor

| # | Dosya:Satır | Sembol | Neden ölü |
|---|---|---|---|
| 1 | `auth/service.py:258` | `kullanici_eposta_dogrula(kullanici_id)` | Tüm backend'de tek geçişi kendi tanım satırı; e-posta doğrulama akışı `eposta_dogrulama_tokenini_kullan()` (satır 311) içindeki `UPDATE kullanicilar SET eposta_dogrulandi = TRUE` ile hallediliyor, bu fonksiyona hiç uğramıyor. |
| 2 | `documents/service.py:55` | `belge_getir(belge_id, kullanici_id)` | Tek geçişi tanım satırı; belge okuma akışının tamamı `sohbetin_son_belgesini_getir()` (satır 73) üzerinden ilerliyor, `belge_id` ile tekil okuma yapan hiçbir router/servis yok. |
| 3 | `chat/tools.py:120` | `belirli_makaleleri_ozetle_async(linkler)` | Tanımlı ama `chat/tools.py:229`'daki `tools = [...]` listesine (agent'a bağlanan `FunctionTool`'lar) hiç eklenmemiş ve Python tarafından da çağrılmıyor → agent bu fonksiyona erişemiyor. |
| 4 | **SİLİNDİ ✅ (C-test)** — `golden_eval/retriever_runner.py:57` | `import tools as _tools_modul` | Kökteki `backend/tools.py` modülerleştirmede **silindi**; modül adı artık çözülmüyor ve zaten dosyada `_tools_modul` hiç kullanılmıyor. Ayrıntı için aşağıdaki "Kırık" bölümüne bak. |
| 5 | **SİLİNDİ ✅ (C-test)** — `documents/service.py:5` | `from core import cache as core_cache` | Dosyanın hiçbir yerinde `core_cache` referansı yok (`pyflakes`: *imported but unused*). |
| 6 | **SİLİNDİ ✅ (C-test)** — `documents/service.py:8` | `from chat import service as chat_service` | Dosyanın hiçbir yerinde `chat_service` referansı yok (`pyflakes`: *imported but unused*). |
| 7 | **SİLİNDİ ✅ (C-test)** — `chat/service.py:2` | `from core.llm import _guvenli_llm_cagrisi` | Modül seviyesindeki bu import kullanılmıyor; tek kullanım yeri `sadakat_kontrolu()` (satır 239) ve o da satır 244'te **aynı sembolü fonksiyon içinde yeniden import ediyor** (`pyflakes`: *redefinition of unused*). |
| 8 | `core/config.py:64-65` | Yorum satırına alınmış `KISISEL_BELGE_DOMAIN_ISARETI` | Satır 74'te canlı tanım zaten var; 64-65 modülerleştirme sırasında bırakılmış "ESKİ: tools.py'de şöyleydi" notunun kod kopyası. |

---

## 2. Kırık (Ölüden Beter) — Çalıştırılınca `ModuleNotFoundError`

`golden_eval/retriever_runner.py:57` → `import tools as _tools_modul`

> **DÜZELTİLDİ ✅ (C-test, 2026-09-02).** Satır kaldırıldı; `grep -n "_tools_modul"` → boş,
> `ast.parse` temiz. Aşağıdaki dört script de bu düzeltmeyle birlikte tekrar import
> edilebilir hâle geldi.

Kökteki `backend/tools.py` silindiği için bu satır artık **import hatası veriyor**.
Doğrulandı:

```
$ python -c "import sys; sys.path.insert(0,'rag_webapp/backend'); import golden_eval.retriever_runner"
ModuleNotFoundError: No module named 'tools'
```

Etkisi tek dosyayla sınırlı değil — `golden_eval` paketindeki **diğer dört script de**
bu modülden import ettiği için hepsi birlikte kırıldı:

| Dosya | Kırılma yolu |
|---|---|
| `golden_eval/run_eval.py:26` | `from golden_eval.retriever_runner import golden_set_yukle, golden_set_kostur` |
| `golden_eval/esik_sweep.py:24` | `from golden_eval.retriever_runner import golden_set_yukle, retrieve_et` |
| `golden_eval/kontaminasyon_analizi.py:17` | `from golden_eval.retriever_runner import golden_set_yukle, soru_embed, _index` |
| `golden_eval/soru_uret.py:18` | `from golden_eval.retriever_runner import _PG_BAGLANTI` |

`tests/test_metrics.py` etkilenmez (yalnızca `golden_eval.metrics`'i import eder,
o da bağımsız/saf bir modüldür — host koşumunda 18 testin hepsi geçiyor).

Not: satır 57'nin üstündeki yorum bloğu (54-56) hâlâ *"tools.py oradan görünür"*
diyor; asıl import'lar bir satır aşağıda `from chat.retrieval import ...` ile
zaten yapılmış durumda, yani **satır 57 fonksiyonel olarak gereksiz**.
`SADECE TESPİT — silinmedi.`

---

## 3. Ölü Zincir — Eski Bearer Token Admin Akışı (modülerleştirmede taşındı)

`rag_webapp/OLU_KOD_ENVANTERI.md` (2026-08-20) eski `main.py`/`tools.py` üzerinde
bu zincirin tamamını ölü olarak kanıtlamıştı. Modülerleştirme **davranışı bozmama**
kuralıyla yapıldığı için zincir aynen `admin/` paketine taşındı; frontend tarafı da
temizlenmediği için **kanıt hâlâ geçerli**:

`index.html`'de bu endpoint'leri çağıran tek yerler `adminGirisYap()` (2313),
`adminCikisYap()` (2335), `genelAyarlariYukle()` (2572), `hesapGirisleriniYukle()` (2646)
— dördü de eski taramada ölü olduğu kanıtlanan `admin-overlay` /
`admin-panel-buyuk-overlay` zincirinin içinde ve `adminPaneliAc()` (index.html'de
**hiç çağrılmıyor**, `grep` → tek geçiş kendi tanımı) arkasında kalıyor.

> **BU BÖLÜMÜN TAMAMI SİLİNDİ ✅ (C-test, commit `0cc0d01`).** `admin/service.py`
> dosyası tamamen kaldırıldı (−85 satır), `admin/router.py`'den 6 ölü endpoint
> (−57 satır), `admin/schemas.py`'den 2 ölü şema (−11 satır), `index.html`'den iki
> overlay bloğu (−154 satır), `admin.js`'den 12 ölü fonksiyon çıkarıldı. Test-bağımlı
> dört sembol `tests/test_admin_ayarlar.py` ile birlikte silindi. Aşağıdaki tablo
> **tarihsel kanıt** olarak olduğu gibi bırakılmıştır.

| # | Dosya:Satır | Sembol / Endpoint | Neden ölü |
|---|---|---|---|
| 3.1 | `admin/router.py:16` | `POST /admin/giris` → `admin_giris` | Tek çağıran `index.html:2313` = ölü `adminGirisYap()`. |
| 3.2 | `admin/router.py:24` | `POST /admin/cikis` → `admin_cikis` | Tek çağıran `index.html:2335` = ölü `adminCikisYap()`. |
| 3.3 | `admin/router.py:32` | `GET /admin/panel` → `admin_panel` | `/admin/panel` string'i frontend'de **hiç geçmiyor** (grep → 0); yalnızca `tests/test_api_endpoints.py:38/42/54` çağırıyor. |
| 3.4 | `admin/router.py:37` | `GET /admin/ayarlar` → `admin_ayarlar_getir` | Tek çağıran `index.html:2572` = ölü `genelAyarlariYukle()`; yeni General sekmesi `GET /ben` kullanıyor. |
| 3.5 | `admin/router.py:45` | `POST /admin/ayarlar` → `admin_ayarlar_kaydet` | Frontend'de `POST /admin/ayarlar` çağrısı yok (tek `/admin/ayarlar` geçişi 2572, o da GET). |
| 3.6 | `admin/router.py:54` | `GET /admin/girisler` → `admin_girisler` | Tek çağıran `index.html:2646` = ölü `hesapGirisleriniYukle()`; yeni Account sekmesi `GET /hesabim/giris-gecmisi` kullanıyor. |
| 3.7 | `admin/router.py:85` | `GET /admin/istatistikler` → `admin_istatistikler` | Frontend'de string olarak **hiç geçmiyor** (grep → 0) ve testlerde de yok → hiçbir çağıranı olmayan tek endpoint. |
| 3.8 | `admin/service.py:16` | `admin_dogrula(authorization)` | `Depends(admin_service.admin_dogrula)` kullanan beş endpoint (`admin/router.py` 32, 37, 45, 54, 85) da yukarıda ölü. Canlı admin endpoint'lerinin tamamı `auth_service.admin_kullanici_dogrula` (cookie + `is_admin`) kullanıyor. |
| 3.9 | `admin/service.py:13` | `gecerli_admin_tokenlari` | Okunan/yazılan tüm satırlar (`service.py` 27, 31, 46; `router.py` 27) ölü zincirin içinde. |
| 3.10 | `admin/service.py:36` | `admin_giris_dogrula_ve_token_uret(...)` | Tek çağıran `admin/router.py:17` = ölü `/admin/giris`. |
| 3.11 | `admin/service.py:10-11` | `ADMIN_PASSWORD`, `ADMIN_TOKEN_SURESI` | Yalnızca `admin_dogrula` (3.8) ve `admin_giris_dogrula_ve_token_uret` (3.10) içinde okunuyor. |
| 3.12 | `admin/schemas.py:4` | `class AdminGirisIstegi` | Tek kullanım `admin/router.py:16` imzası = ölü `/admin/giris`. |
| 3.13 | `admin/schemas.py:10` | `class AyarlarIstegi` | Tek kullanım `admin/router.py:45` imzası = ölü `POST /admin/ayarlar`. |

**Zincire bağlı, yalnızca testlerden erişilenler** (ürün akışında ölü, ama silinirse
test kırılır — silme sırasında birlikte ele alınmalı):

| Dosya:Satır | Sembol | Canlı çağıran | Test çağıranı |
|---|---|---|---|
| `admin/service.py:51` | `admin_giris_logla` | yok (yalnızca ölü 3.10 içinden) | `tests/test_admin_ayarlar.py:16,17,25` |
| `admin/service.py:63` | `admin_giris_loglarini_getir` | yok (yalnızca ölü 3.6 içinden) | `tests/test_admin_ayarlar.py:18,26` |
| `admin/service.py:70` | `sistem_ayari_getir` | yok (yalnızca ölü 3.4 içinden) | `tests/test_admin_ayarlar.py:5,10,12` |
| `admin/service.py:75` | `sistem_ayari_kaydet` | yok (yalnızca ölü 3.5 içinden) | `tests/test_admin_ayarlar.py:9,11` |

> Bu zincir `README.md` → "Bilinen açıklar ve teknik borç" tablosunda **1 numaralı
> madde** olarak zaten kayıtlı; burada modülerleştirme sonrası yeni satır numaralarıyla
> güncellendi.

---

## 4. ŞÜPHELİ — Elle Kontrol Edilmeli

Aşağıdakiler **ölü DEĞİL** ya da ölü olup olmadığı statik analizle kesinleştirilemedi.
Kesin listeye karıştırılmadı.

| # | Dosya:Satır | Sembol | Neden şüpheli |
|---|---|---|---|
| S1 | `core/vector.py:11` | `from core import llm as core_llm  # noqa: F401` | `pyflakes` "unused" diyor ama **yan etkili import**: `VectorStoreIndex.from_vector_store` çağrısı `Settings.embed_model`'i okuyor, onu `core/llm.py` kuruyor. Silinirse index yanlış/boş embed model ile kurulur. **Ölü değil, silme.** |
| S2 | `main.py:18-19` | `core_llm`, `core_vector` import'ları | Aynı gerekçe; dosyada `# noqa: F401 - açılışta ... garanti kurmak için` notuyla bilinçli bırakılmış. Router zincirinden zaten tetikleniyor, yani **teknik olarak fazlalık** ama savunma amaçlı. Kaldırma kararı davranış riski taşıdığı için kullanıcıya ait. |
| S3 | `images/service.py:124` | `_en_yakin_kaynagi_bul` | `chat/tools.py:153`'teki fonksiyonla **birebir aynı mantığın kopyası** (dosyanın kendi yorumu da bunu söylüyor, satır 131). İkisi de çağrılıyor → ölü değil, ama **çift bakım yükü**; ortak bir yardımcıya (örn. `core/`) taşınması düşünülebilir. |
| S4 | **KAPANDI ✅ (C-test)** — `chat/tools.py:222` | `TOOL_ETIKETLERI` (artık 8 anahtar) | Sözlükte 4 anahtar var (`makale_ara`, `makaleleri_listele`, `makale_sayisi`, `makaleleri_ozetle`), ama `tools` listesinde 8 tool kayıtlı. `chat/router.py:164/294` `.get(t, t)` ile fallback yaptığı için **hata vermez**, kalan 4 tool ham adıyla rozete düşer. Ölü kod değil, **eksik veri**. |
| S5 | **KAPANDI ✅ (C-test)** — `chat/tools.py:262-267` | `makaleleri_ozetle` tool açıklaması (artık `oncul_kaynagi_ozetle`'ye yönlendiriyor) | LLM'e *"onun yerine belirli_makaleleri_ozetle kullan"* diyor; bu isimde kayıtlı bir `FunctionTool` **yok** (bkz. Bulgu 3). README known-issues #7 ile aynı konu; prompt metni düzeltilmeli mi yoksa tool mu kaydedilmeli, ürün kararı. |
| S6 | `admin/service.py:38` | `admin_giris` (docstring geçişi) | `admin/service.py:38`'deki *"ESKİ: main.py'deki admin_giris endpoint'inin gövdesiydi (satır 743-750)"* yorumu artık var olmayan bir dosyaya/satıra atıf yapıyor. Kod değil, **bayat yorum**. Modülerleştirme sırasında bırakılmış benzer "ESKİ: ... / YENİ: ..." yorumları `core/config.py`, `core/vector.py`, `golden_eval/retriever_runner.py` içinde de var. |
| S7 | `golden_eval/*` | Tüm paket | Host-only çalışır ve şu an Bulgu 4 yüzünden **hiç import edilemiyor**; paketin gerçekten hâlâ kullanılıp kullanılmadığı (yoksa arşivlenecek mi) ürün kararı. |

---

## 5. Ölü OLMADIĞI Doğrulanan, Sık Şüphelenilen Semboller

Aramada "az kullanılıyor" göründükleri için ayrıca kontrol edildiler; **hepsi canlı**:

- `chat/retrieval.py:90/124/51` → `_sparse_ara`, `_rrf_birlestir`, `_rerank_ile_sirala`:
  hem `makale_ara` içinden hem `golden_eval/retriever_runner.py`'den çağrılıyor.
- `core/state.py` içindeki dördü (`aktif_kullaniciyi_ayarla`, `aktif_domaini_ayarla`,
  `aktif_sohbeti_ayarla`, `son_gorsel_yukunu_al_ve_temizle`) → `chat/router.py`.
- `auth/service.py:380` `_google_state_deposu` → `auth/router.py:81,102`.
- `core/domain_schema.py` içindeki `KaynakTuru` / `Source` / `Domain` / `DomainsConfig` →
  `domains_yaml_dogrula` zinciri ve `tests/test_domain_schema.py`.
- `documents/service.py:73` `sohbetin_son_belgesini_getir` → aynı dosyada 209 ve 310.
- `chat/tools.py:14` `makale_chunklarini_getir` → `_makale_ozetle` (satır 51) + test.
- Tüm `auth/`, `chat/`, `documents/` endpoint'leri (Bölüm 3'tekiler hariç) →
  `index.html` içinde canlı `fetch` çağrısı bulundu. `GET /google-callback`
  frontend'de geçmez ama **Google'ın redirect hedefidir**, ölü değildir.

---

## 6. Özet

| Kategori | Adet |
|---|---|
| Kesin ölü sembol/import | 8 |
| Kırık import (çalışma anında hata) | 1 (→ 5 script'i birden etkiliyor) |
| Ölü admin zinciri kalemi | 13 (+ 4 test-bağımlı) |
| Şüpheli, elle karar gerektiren | 7 |

**Tarama anında hiçbir dosya değiştirilmemişti.** Silme işlemi **Faz C-test'te**
(2026-09-02, commit `0cc0d01`) envanterdeki sıraya uyularak — frontend'den backend'e
doğru — yapıldı. Kapanan/kalan dökümü yukarıdaki işaretlemelerde ve
`Documents/FAZ_C_TEST_OZET.md` §A.24'tedir.

| Kategori | Adet | C-test sonrası |
|---|---|---|
| Kesin ölü sembol/import | 8 | 4 silindi, 4 duruyor (1, 2, 3, 8) |
| Kırık import | 1 | ✅ düzeltildi |
| Ölü admin zinciri kalemi | 13 (+4) | ✅ tamamı silindi |
| Şüpheli | 7 | S4, S5 kapandı |
