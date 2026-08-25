# Backend Modülerleştirme Planı (Netflix Dispatch deseni)

> **Durum:** Adım 1 (keşif + eşleştirme tablosu) TAMAMLANDI.
> **Sıradaki:** Adım 2 — bağımlılık grafiği, contextvar/paylaşılan durum yerleşimi,
> `golden_eval/` ve `tests/` import güncelleme listesi.
> **Tarih:** 2026-08-24
> **Kural:** Bu bir planlama belgesidir. Kod taşıma işlemi Adım 3'ten itibaren,
> her domain için AYRI onayla yapılacak. Fonksiyon isimleri, mantığı ve davranışı
> DEĞİŞMEYECEK — sadece dosya/paket konumları değişiyor.

---

## Mevcut durum

| Dosya | Satır |
|---|---|
| `main.py` | 1227 |
| `tools.py` | 2601 |
| `config.py` | 61 |
| `domain_schema.py` | 138 |
| **Toplam** | **4027** |

`main.py`, `tools.py`'den tek bir blokta **90 fonksiyon** import ediyor (satır 28–111).
`tools.py` ise 10 ayrı yerde `from main import Settings / index / vector_store` yapıyor
(fonksiyon içi import ile döngüsel bağımlılık geçici olarak kırılmış durumda).

---

## 0. Hedef yapıya eklenmesi gereken 6 dosya

Orijinal iskelette karşılığı olmayan, mevcut kodda gerçekten var olan sorumluluklar:

| Yeni dosya | Neden gerekli |
|---|---|
| `core/state.py` | contextvar'lar + paylaşılan modül-seviyesi depolar (`_aktif_domain`, `_aktif_kullanici_id`, `_aktif_conversation_id`, `_gorsel_yuku_deposu`, `sohbet_baglam_deposu`, `sohbet_cevap_deposu`). 5 farklı domain okuyor; herhangi birinin içine koyarsak döngüsel import çıkar. |
| `core/vector.py` | `vector_store` + `index` (PGVectorStore / VectorStoreIndex). Şu an main.py'de; tools.py 4 yerde `from main import index/vector_store` yapıyor. |
| `core/domains.py` | domains.yml yükleme + eşik/hibrit/rerank cache'leri + Databricks dosya IO. Hem chat (arama), hem admin (yml düzenleme), hem startup kullanıyor. |
| `core/usage.py` | Gemini günlük kotası + kullanıcı kotası + istek logları. Hem chat/router (kota artır), hem admin/router (istatistik) kullanıyor. |
| `chat/retrieval.py` | Düşük seviyeli hibrit arama iç fonksiyonları (`_sparse_ara`, `_rrf_birlestir`, `_rerank_ile_sirala`, `_tsquery_or_olustur`, `_extra_ayristir`, `_reranker_yukle`). **golden_eval/retriever_runner.py bunları doğrudan import ediyor.** |
| `core/email.py` | `brevo_eposta_gonder` — şu an sadece auth kullanıyor; alternatif olarak `auth/service.py` içine de konabilir. |

### `config.py` ve `domain_schema.py` değerlendirmesi

- **`config.py` → `core/config.py`** (içerik aynen). Şu an 3 dosya `import config` yapıyor;
  `from core import config` olacak. Kökte bırakılırsa hedef yapıdaki `core/config.py` kutusu
  boş kalır, tutarsız olur.
- **`domain_schema.py` → `core/domain_schema.py`**. İçeriği saf pydantic şema, hiçbir şeye
  bağımlı değil, `core/domains.py` yanında durması doğal.

---

## 1. main.py eşleştirmesi

### 1a. Modül seviyesi (kod bloğu / sabit / global)

| main.py satır | Öğe | Hedef |
|---|---|---|
| 1–26 | import bloğu | dağılıyor (her dosya kendi ihtiyacını alır) |
| 28–111 | `from tools import (...)` 90 fonksiyonluk blok | **silinir** — yerine domain bazlı importlar |
| 113 | `DOGRULA_KOMUTU` | `chat/service.py` |
| 115 | `load_dotenv()` | `core/config.py` (zaten orada da var) |
| 117–119, 122 | `ADMIN_PASSWORD`, `ADMIN_TOKEN_SURESI`, `KULLANICI_TOKEN_SURESI`, `KULLANICI_GUNLUK_SORU_LIMITI` | `core/config.py` üzerinden okunur; `ADMIN_*` → `admin/service.py`, `KULLANICI_*` → `auth/service.py` |
| 121 | `gecerli_admin_tokenlari` (RAM dict) | `admin/service.py` |
| 124–129 | `TOOL_ETIKETLERI` | `chat/tools.py` |
| 131–132 | `GEMINI_API_KEY`, `GEMINI_LLM_API_KEY` | `core/llm.py` |
| 135–143 | `Settings.embed_model` / `Settings.llm` kurulumu | **`core/llm.py`** |
| 145–154 | `vector_store`, `index` | **`core/vector.py`** |
| 158–260 | `tools = [FunctionTool.from_defaults(...)]` (8 tool tanımı) | **`chat/tools.py`** |
| 262–333 | `agent_olustur` + `cekirdek_kurallar` metni | **`chat/service.py`** |
| 335 | `app = FastAPI()` | **`main.py` (kalır)** |
| 337–340 | `@app.on_event("startup")` → `migrasyonlari_calistir()`, `domain_esiklerini_yukle()` | **`main.py` (kalır)** |
| 342–348 | CORS middleware | **`main.py` (kalır)** |
| 363–364 | `sohbet_baglam_deposu`, `sohbet_cevap_deposu` | **`core/state.py`** |
| 392 | `_istemci_ip` | `auth/router.py` |
| 452 | `_google_state_deposu` | `auth/service.py` |

### 1b. Pydantic modelleri

| Model | Hedef |
|---|---|
| `KayitIstegi`, `GirisIstegi`, `SifreSifirlamaIstegiModeli`, `SifreSifirlamaOnayIstegi`, `ProfilGuncelleIstegi`, `KullaniciAktiflikIstegi` | `auth/schemas.py` |
| `AdminGirisIstegi`, `AyarlarIstegi`, `CacheSilIstegi`, `DomainsKaydetIstegi` | `admin/schemas.py` (yeni) |
| `Mesaj`, `SoruIstegi`, `BaslikGuncelleIstegi`, `GeriBildirimIstegi` | `chat/schemas.py` (yeni) |

> `KullaniciAktiflikIstegi` admin endpoint'i kullanıyor ama konusu kullanıcı →
> `auth/schemas.py`'de tutup `admin/router.py`'nin import etmesi daha temiz.

### 1c. Endpoint'ler (40 adet — tam liste)

| Endpoint | Fonksiyon | Hedef router |
|---|---|---|
| `POST /kayit` | `kullanici_kayit` | `auth/router.py` |
| `GET /google-giris` | `google_girise_yonlendir` | `auth/router.py` |
| `GET /google-callback` | `google_callback` | `auth/router.py` |
| `POST /giris` | `kullanici_giris` | `auth/router.py` |
| *(dependency)* | `kullanici_dogrula` | **`auth/service.py`** |
| `POST /sifre-sifirlama-iste` | `sifre_sifirlama_iste` | `auth/router.py` |
| `GET /sifre-sifirlama-dogrula` | `sifre_sifirlama_dogrula_endpoint` | `auth/router.py` |
| `POST /sifre-sifirlama-onayla` | `sifre_sifirlama_onayla` | `auth/router.py` |
| `GET /eposta-dogrula` | `eposta_dogrula` | `auth/router.py` |
| `POST /eposta-dogrulama-gonder` | `eposta_dogrulama_yeniden_gonder` | `auth/router.py` |
| *(dependency)* | `admin_kullanici_dogrula` | **`auth/service.py`** |
| `POST /cikis` | `kullanici_cikis` | `auth/router.py` |
| `GET /ben` | `ben_kimim` | `auth/router.py` |
| `PUT /ben` | `ben_guncelle` | `auth/router.py` |
| `GET /hesabim/giris-gecmisi` | `hesabim_giris_gecmisi` | `auth/router.py` |
| `GET /hesabim/kullanim` | `hesabim_kullanim` | `auth/router.py` |
| `GET /admin/kullanicilar` | `admin_kullanicilari_listele` | `admin/router.py` |
| `PUT /admin/kullanicilar/{id}/aktiflik` | `admin_kullanici_aktiflik_degistir` | `admin/router.py` |
| `POST /admin/giris` | `admin_giris` | `admin/router.py` |
| *(dependency)* | `admin_dogrula` (Bearer, eski sistem) | `admin/service.py` |
| `POST /admin/cikis` | `admin_cikis` | `admin/router.py` |
| `GET /admin/panel` | `admin_panel` | `admin/router.py` |
| `GET /admin/ayarlar` | `admin_ayarlar_getir` | `admin/router.py` |
| `PUT /admin/ayarlar` | `admin_ayarlar_kaydet` | `admin/router.py` |
| `GET /admin/girisler` | `admin_girisler` | `admin/router.py` |
| `GET /admin/kullanim-detay` | `admin_kullanim_detay` | `admin/router.py` |
| `GET /admin/cache-listesi` | `admin_cache_listesi` | `admin/router.py` |
| `POST /admin/cache/sil` | `admin_cache_sil` | `admin/router.py` |
| `POST /admin/cache/tumunu-sil` | `admin_cache_tumunu_sil` | `admin/router.py` |
| `GET /admin/istatistikler` | `admin_istatistikler` | `admin/router.py` |
| `GET /admin/domains-config` | `admin_domains_getir` | `admin/router.py` |
| `PUT /admin/domains-config` | `admin_domains_kaydet` | `admin/router.py` |
| `GET /admin/geri-bildirimler` | `admin_geri_bildirimler` | `admin/router.py` |
| `GET /domainler` | `domainler` | `chat/router.py` (karar #4) |
| `POST /sohbet` | `yeni_sohbet` | `chat/router.py` |
| `GET /sohbetler` | `sohbetler` | `chat/router.py` |
| `GET /sohbet/{id}` | `sohbet_getir` | `chat/router.py` |
| `PUT /sohbet/{id}/baslik` | `sohbet_baslik_guncelle` | `chat/router.py` |
| `DELETE /sohbet/{id}/mesaj/{mid}/sonrasi` | `sohbet_mesaj_sonrasini_sil` | `chat/router.py` |
| `DELETE /sohbet/{id}` | `sohbet_sil_endpoint` | `chat/router.py` |
| `POST /sor` | `soru_sor` | `chat/router.py` |
| `POST /sor-stream` | `soru_sor_stream` | `chat/router.py` |
| *(helper)* | `sse` | `chat/router.py` |
| `PUT /mesaj/{id}/geri-bildirim` | `mesaj_geri_bildirim` | `chat/router.py` |
| `GET /kullanim-limiti` | `kullanim_limiti` | `chat/router.py` (karar #4) |
| `POST /belge-yukle` | `belge_yukle` | **`documents/router.py`** |
| `GET /health` | `health_check` | **`main.py` (kalır)** |

---

## 2. tools.py eşleştirmesi (2601 satırın tamamı)

### → `core/state.py`
| Öğe | satır |
|---|---|
| `_aktif_conversation_id`, `_aktif_domain`, `_aktif_kullanici_id` (contextvar) | 12–22 |
| `_gorsel_yuku_deposu` | 32 |
| `son_gorsel_yukunu_al_ve_temizle` | 35 |
| `aktif_kullaniciyi_ayarla` | 42 |
| `aktif_domaini_ayarla` | 51 |
| `aktif_domaini_getir` | 66 |
| `aktif_sohbeti_ayarla` | 1027 |

> `sohbet_baglam_deposu` / `sohbet_cevap_deposu` (main.py'den) da buraya gelir —
> koddaki yorum zaten "AYNI desen" diyor.

### → `core/db.py`
| Öğe | satır |
|---|---|
| `PG_BAGLANTI` | 140 |
| `SEMA_SQL` (176 satır şema) | 142–316 |
| `migrasyonlari_calistir` | 318 |
| `pgvector_sorgula` | 1266 |

### → `core/cache.py`
| Öğe | satır |
|---|---|
| `cache_ile_calistir` | 1228 |
| `cache_listesi`, `cache_sil`, `cache_tumunu_sil` | 885, 892, 901 |
| `cache_istatistikleri` | 1723 |

> Alternatif: son 4'ü yalnızca admin çağırıyor, `admin/service.py`'ye de konabilir.

### → `core/llm.py`
| Öğe | satır |
|---|---|
| `GEMINI_ESZAMANLI_LIMIT` (Semaphore) | 132 |
| `_guvenli_llm_cagrisi` | 1260 |

### → `core/domains.py`
| Öğe | satır |
|---|---|
| `TIP_ANSWER_POLICY`, `domain_answer_policy_getir` | 71, 86 |
| `domain_listesi_getir` | 93 |
| `domain_baglam_metni_uret` | 109 |
| `DATABRICKS_HOST`, `DATABRICKS_TOKEN_DOSYA`, `DOMAINS_YML_YOLU` | 333–335 |
| `_domain_esikleri_cache`, `_domain_hibrit_cache`, `_domain_rerank_cache`, `_domain_baglam_cache`, `_VARSAYILAN_*` | 338–344 |
| `domain_esiklerini_yukle` | 347 |
| `domain_esigini_getir`, `domain_hibrit_ayarini_getir`, `domain_rerank_ayarini_getir` | 395, 405, 417 |
| `databricks_dosya_oku`, `databricks_dosya_yaz` | 427, 435 |
| `domains_yaml_getir`, `domains_yaml_kaydet` | 445, 449 |

### → `core/usage.py`
| Öğe | satır |
|---|---|
| `GEMINI_GUNLUK_LIMIT`, `_gemini_kota_tarihi` | 134, 136 |
| `gunluk_kullanim_arttir`, `istek_logla`, `anlik_rpm` | 468, 488, 497 |
| `gunluk_kullanim_getir`, `gunluk_kullanim_son_7_gun`, `gunluk_kullanim_son_30_gun` | 909, 1716, 504 |
| `kullanici_kota_kontrol`, `kullanici_kota_arttir`, `kullanici_kota_durumu_getir`, `kullanici_kullanim_son_30_gun` | 813, 829, 842, 850 |

### → `auth/service.py`
| Öğe | satır |
|---|---|
| `sifre_hashle`, `sifre_dogrula` | 529, 537 |
| `kullanici_olustur` | 541 |
| `kullanici_girisini_logla`, `kullanici_giris_gecmisi_getir` | 564, 576 |
| `tum_kullanicilari_listele`, `kullanici_aktifligini_ayarla` | 585, 602 |
| `kullanici_email_ile_getir`, `kullanici_id_ile_getir`, `kullanici_google_sub_ile_getir` | 615, 631, 647 |
| `kullaniciya_google_sub_ekle` | 662 |
| `kullanici_eposta_dogrula` **(ölü kod)** | 679 |
| `kullanici_sifre_guncelle`, `kullanici_bilgilerini_guncelle` | 691, 702 |
| `giris_denemesi_asiri_mi`, `giris_denemesi_logla` | 713, 732 |
| `oturum_olustur`, `oturum_dogrula`, `oturum_sil`, `kullanicinin_tum_oturumlarini_sil` | 744, 762, 792, 801 |
| `eposta_dogrulama_tokeni_olustur`, `eposta_dogrulama_tokenini_kullan` | 2224, 2239 |
| `sifre_sifirlama_tokeni_olustur/_dogrula/_kullan` | 2262, 2277, 2294 |
| + main.py'den: `kullanici_dogrula`, `admin_kullanici_dogrula` | — |

### → `core/email.py`
| Öğe | satır |
|---|---|
| `brevo_eposta_gonder` | 2194 |

### → `admin/service.py`
| Öğe | satır |
|---|---|
| `admin_giris_logla`, `admin_giris_loglarini_getir` | 511, 860 |
| `sistem_ayari_getir`, `sistem_ayari_kaydet` | 867, 872 |
| + main.py'den: `gecerli_admin_tokenlari`, `admin_dogrula`, `ADMIN_PASSWORD`/`ADMIN_TOKEN_SURESI` | — |

### → `chat/service.py`
| Öğe | satır |
|---|---|
| `OZET_VERSIYON` | 929 |
| `yeni_sohbet_olustur`, `sohbetleri_listele`, `sohbet_mesajlarini_getir` | 932, 949, 970 |
| `mesaj_kaydet` | 998 |
| `son_kaynaklari_getir` | 1030 |
| `sohbet_adini_guncelle`, `sohbet_sil`, `mesaj_ve_sonrasini_sil` | 1100, 1112, 1120 |
| `sohbet_sahibi_mi` | 821 |
| `geri_bildirim_kaydet`, `geri_bildirim_listesi` | 1143, 1155 |
| `BEGENMEME_ESIK`, `begenmeme_uyarisi`, `arac_bazli_begenmeme_orani` | 1178, 1181, 1190 |
| `sadakat_kontrolu` | 1209 |
| + main.py'den: `agent_olustur`, `cekirdek_kurallar`, `DOGRULA_KOMUTU` | — |

### → `chat/tools.py` (agent'ın gördüğü tool'lar + özetleme)
| Öğe | satır |
|---|---|
| `makale_ara` | 1276 |
| `makaleleri_listele` | 1476 |
| `makale_sayisi` | 1541 |
| `makale_chunklarini_getir` | 1584 |
| `_chunk_ozetle`, `_makale_ozetle`, `_hafif_makale_ozetle` | 1607, 1618, 1643 |
| `makaleleri_ozetle_async` | 1648 |
| `belirli_makaleleri_ozetle_async` **(yarı-ölü: import ediliyor, tool listesinde YOK)** | 1683 |
| `oncul_kaynagi_ozetle_async` | 1064 |
| `_en_yakin_kaynagi_bul` | 2425 |
| `sohbetin_son_belgesini_getir` (karar #5) | 1043 |
| + main.py'den: `tools = [...]` listesi, `TOOL_ETIKETLERI` | — |

### → `chat/retrieval.py`
| Öğe | satır |
|---|---|
| `_tsquery_or_olustur` | 1736 |
| `_reranker`, `_reranker_yukle`, `_rerank_ile_sirala` | 1761, 1764, 1780 |
| `_extra_ayristir` | 1803 |
| `_sparse_ara` | 1818 |
| `_rrf_birlestir` | 1852 |

### → `documents/service.py`
| Öğe | satır |
|---|---|
| `PDF_MAX_BOYUT_MB`, `PDF_MAX_SAYFA`, `belge_metin_cikar` | 1883, 1884, 1887 |
| `belge_kaydet` | 1912 |
| `belge_getir` **(ölü kod: import ediliyor, çağrılmıyor)** | 1927 |
| `KONU_ANALIZI_PROMPT`, `belge_konu_analizi_yap` | 1943, 1959 |
| `belge_konu_analizini_guncelle`, `belge_embed_edildi_isaretle` | 1976, 1989 |
| `KARSILASTIRMA_PROMPT`, `_kaynak_degerlendir` | 1997, 2024 |
| `belgeyi_literatur_ile_karsilastir_async` (agent tool) | 2041 |
| `KISISEL_BELGE_DOMAIN_ISARETI` (karar #6 — `makale_ara` da kullanıyor) | 2111 |
| `_kisisel_belgeyi_embed_et` | 2113 |
| `kisisel_belgede_ara_async` (agent tool) | 2145 |

### → `images/service.py`
| Öğe | satır |
|---|---|
| `_makale_kaynak_bilgisini_getir` | 2305 |
| `_arxiv_gorselleri_cikar` | 2321 |
| `_pubmed_gorselleri_cikar` | 2377 |
| `_gorselleri_getir_ve_cachele` | 2456 |
| `_en_iyi_gorseli_bul` | 2478 |
| `GORSEL_ANALIZ_PROMPT`, `_gorsel_analizini_getir_ve_cachele` | 2494, 2515 |
| `gorseli_getir_async` (agent tool) | 2552 |

---

## 3. Kritik teknik riskler (taşımadan ÖNCE karara bağlanmalı)

### R1 (KRİTİK) — `PG_BAGLANTI` monkeypatch'i kırılacak

- `tests/conftest.py:46` → `tools.PG_BAGLANTI = TEST_PG_BAGLANTI`
- `golden_eval/retriever_runner.py:65` → `_tools_modul.PG_BAGLANTI = _PG_BAGLANTI`

Bu, modül-seviyesi global'i yeniden bağlama hilesi. Şu an çalışıyor çünkü tüm DB
fonksiyonları tek modülde ve `psycopg2.connect(**PG_BAGLANTI)` global'i runtime'da
okuyor. Fonksiyonlar 8 ayrı modüle dağılıp `from core.db import PG_BAGLANTI` yaparsa,
her modül import anında **kopyasını** alır — `core.db.PG_BAGLANTI` patch'lemek hiçbirini
etkilemez ve **tüm testler prod DB'ye bağlanmaya çalışır.**

**Çözüm A (önerilen):** `core/db.py`'ye `def baglanti_ac(): return psycopg2.connect(**PG_BAGLANTI)`
ekle; ~45 çağrı yerinde `psycopg2.connect(**PG_BAGLANTI)` → `db.baglanti_ac()` olur.
Test tek yeri patch'ler.

**Çözüm B:** Her modülde `from core import db` + `psycopg2.connect(**db.PG_BAGLANTI)` —
`db` modül nesnesi paylaşıldığı için patch işler. Daha az müdahale, daha çirkin.

### R2 (KRİTİK) — `from main import Settings / index / vector_store` (10 yer)

tools.py satır **1071, 1291, 1655, 1688, 2050, 2122, 2156, 2443, 2483, 2586**.
Yeni hâli: `from core.llm import Settings` / `from core.vector import index, vector_store`.

Ayrıca `tests/conftest.py:159-180`'deki `_main_modulunu_sahte_yap` fixture'ı sahte bir
`main` modülü enjekte ediyor — bu fixture'ın sahte `core.llm` / `core.vector` enjekte
edecek şekilde güncellenmesi **zorunlu**, yoksa testler gerçek Gemini'ye çıkar.

### R3 — `tests/test_api_endpoints.py` monkeypatch'leri

- `monkeypatch.setattr(main, "ADMIN_PASSWORD", ...)` (satır 48, 63) → `admin.service`
- `monkeypatch.setattr(main, "agent_olustur", ...)` (satır 109) → `chat.router`'ın import ettiği isim

### R4 — Dockerfile

`COPY main.py . / COPY tools.py . / COPY config.py . / COPY domain_schema.py .` satırları
paket yapısıyla birlikte güncellenmeli (`COPY core/ core/` vb.), yoksa container ayağa kalkmaz.

### R5 — Döngüsel import riski

`chat/tools.py` → `documents/service.py` + `images/service.py` import edecek (tool listesi için).
`documents/service.py` de `chat/tools.py`'deki `makale_ara`'yı çağırıyor (satır 2077).
**Gerçek bir döngü.** Çözüm: `belgeyi_literatur_ile_karsilastir_async` içindeki `makale_ara`
import'unu fonksiyon içine almak (kodda zaten bu desen mevcut) veya `makale_ara`'yı
`chat/retrieval.py`'ye almak.

### R6 — `golden_eval/retriever_runner.py` importu

```python
# ESKİ
import tools as _tools_modul
from tools import (_sparse_ara, _rrf_birlestir, _rerank_ile_sirala,
                   domain_hibrit_ayarini_getir, domain_rerank_ayarini_getir,
                   domain_esiklerini_yukle)
_tools_modul.PG_BAGLANTI = _PG_BAGLANTI

# YENİ
from chat.retrieval import _sparse_ara, _rrf_birlestir, _rerank_ile_sirala
from core.domains import (domain_hibrit_ayarini_getir, domain_rerank_ayarini_getir,
                          domain_esiklerini_yukle)
from core import db
db.PG_BAGLANTI = _PG_BAGLANTI
```

---

## 4. Onay bekleyen 6 karar

| # | Soru | Öneri | Karar |
|---|---|---|---|
| 1 | `PG_BAGLANTI` sorunu: A mı B mi? | **A** (`db.baglanti_ac()`) | _bekliyor_ |
| 2 | `config.py` / `domain_schema.py` → `core/` altına mı? | **`core/` altına** | _bekliyor_ |
| 3 | Önerilen 6 ek dosya kabul mü? | Hepsi | _bekliyor_ |
| 4 | `/domainler` ve `/kullanim-limiti` nereye? | `chat/router.py` | _bekliyor_ |
| 5 | `sohbetin_son_belgesini_getir` — chat mi documents mı? | **`documents/service.py`** | _bekliyor_ |
| 6 | `KISISEL_BELGE_DOMAIN_ISARETI` nereye? | **`core/config.py`** | _bekliyor_ |

---

## 5. Ölü kod tespiti (bilgi amaçlı — silme önerisi DEĞİL)

Taşıma sırasında **aynen taşınacak**, silinmeyecek. Adım 6'da `OLU_KOD_ENVANTERI.md`
güncellemesinde bunlara değinilecek.

| Fonksiyon | Durum |
|---|---|
| `kullanici_eposta_dogrula` (tools.py:679) | Hiçbir yerden çağrılmıyor |
| `belge_getir` (tools.py:1927) | main.py import ediyor, hiç çağrılmıyor |
| `belirli_makaleleri_ozetle_async` (tools.py:1683) | main.py import ediyor ama `tools` listesine kayıtlı DEĞİL |

---

## 6. Yol haritası

- [x] **Adım 1** — main.py + tools.py okuma, tam eşleştirme tablosu *(bu belge)*
- [ ] **Adım 2** — Bağımlılık grafiği; contextvar/paylaşılan durum yerleşimi;
      `golden_eval/` ve `tests/` import güncelleme listesi **← SIRADAKİ**
- [ ] **Adım 3** — Sadece `auth/` taşınır, test edilir, onaylanır
- [ ] **Adım 4** — Sırayla `chat/`, `documents/`, `images/`, `admin/` (her birinde durup onay;
      ilgili golden_eval/tests import düzeltmeleri o domainle birlikte)
- [ ] **Adım 5** — `main.py` sadece app kurulumu + router include'lara indirilir
- [ ] **Adım 6** — `README.md` mimari bölümü + `OLU_KOD_ENVANTERI.md` güncelleme ÖNERİSİ
      (düzenleme yapılmaz, sadece öneri sunulur)







      Kaydedildi: rag_webapp/backend/MODULERLESTIRME_PLANI.md (yeni dosya — bu oturumdaki tek yazma işlemi; kod dosyalarına dokunulmadı).

Belgenin içeriği:

┌───────┬────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ Bölüm │                                                                     İçerik                                                                     │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 0     │ Hedef yapıya eklenmesi gereken 6 ek dosya + config.py/domain_schema.py değerlendirmesi                                                         │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 1     │ main.py eşleştirmesi — modül seviyesi, Pydantic modelleri, 40 endpoint'in tamamı                                                               │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 2     │ tools.py eşleştirmesi — 2601 satırın tamamı, satır numaralarıyla, hedef dosya bazında                                                          │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 3     │ 6 kritik teknik risk (R1 PG_BAGLANTI patch'i, R2 from main import, R3 test monkeypatch'leri, R4 Dockerfile, R5 döngüsel import, R6             │
│       │ golden_eval)                                                                                                                                   │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 4     │ Onay bekleyen 6 karar — "Karar" sütunu şu an _bekliyor_, cevaplarını verdiğinde doldururum                                                     │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 5     │ Ölü kod tespiti (3 fonksiyon)                                                                                                                  │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 6     │ Yol haritası — Adım 1 ✅ işaretli, Adım 2 "← SIRADAKİ" olarak belirtilmiş                                                                      │
└───────┴────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘

Sıradaki adım (2): bağımlılık grafiği — hangi fonksiyon hangisini çağırıyor, contextvar'lar ve paylaşılan modül-seviyesi durumların (_aktif_domain, _aktif_kullanici_id, _aktif_conversation_id, _gorsel_yuku_deposu, sohbet_baglam_deposu/sohbet_cevap_deposu, gecerli_admin_tokenlari, _google_state_deposu) tam olarak nerede tanımlanıp nerede okunduğu, ve golden_eval/ + tests/ importlarının satır satır yeni hâli.

"Devam" dediğinde Adım 2'ye başlıyorum. 4. bölümdeki 6 karara da o arada cevap verirsen tabloyu kesinleştirip belgeye işlerim.




ADIM 1 — Tam Eşleştirme Tablosu

0. Önce: hedef yapıya eklenmesi gereken 6 dosya

Senin verdiğin iskelet doğru ama mevcut kodda karşılığı olan ve hiçbir kutuya sığmayan şeyler var. Önerdiğim eklemeler:

┌───────────────────┬────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│    Yeni dosya     │                                                           Neden gerekli                                                            │
├───────────────────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│                   │ contextvar'lar + paylaşılan modül-seviyesi depolar (_aktif_domain, _aktif_kullanici_id, _aktif_conversation_id,                    │
│ core/state.py     │ _gorsel_yuku_deposu, sohbet_baglam_deposu, sohbet_cevap_deposu). Bunlar 5 farklı domain tarafından okunuyor; herhangi birinin      │
│                   │ içine koyarsak döngüsel import çıkar.                                                                                              │
├───────────────────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ core/vector.py    │ vector_store + index (PGVectorStore / VectorStoreIndex). Şu an main.py'de; tools.py 4 yerde from main import index/vector_store    │
│                   │ yapıyor. core/llm.py'ye de konabilir ama LLM ile vektör deposu ayrı sorumluluk.                                                    │
├───────────────────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ core/domains.py   │ domains.yml yükleme + eşik/hibrit/rerank cache'leri + Databricks dosya IO. Hem chat (arama), hem admin (yml düzenleme), hem        │
│                   │ startup kullanıyor.                                                                                                                │
├───────────────────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ core/usage.py     │ Gemini günlük kotası + kullanıcı kotası + istek logları. Hem chat/router (kota artır), hem admin/router (istatistik) kullanıyor.   │
├───────────────────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│                   │ Düşük seviyeli hibrit arama iç fonksiyonları (_sparse_ara, _rrf_birlestir, _rerank_ile_sirala, _tsquery_or_olustur,                │
│ chat/retrieval.py │ _extra_ayristir, _reranker_yukle). golden_eval/retriever_runner.py bunları doğrudan import ediyor — agent tool'larıyla aynı        │
│                   │ dosyada tutmak yerine ayırmak, eval scriptinin import'unu temiz tutar.                                                             │
├───────────────────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ core/email.py     │ brevo_eposta_gonder — şu an sadece auth kullanıyor; auth/service.py'ye de konabilir (senin tercihin).                              │
└───────────────────┴────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘

config.py ve domain_schema.py hakkındaki değerlendirmem:
- config.py → core/config.py olarak taşınmalı (içeriği aynen). Şu an 3 dosya import config yapıyor; from core import config olacak. Alternatif: kökte bırakmak — ama o zaman "core/config.py" hedef yapıdaki kutu boş kalır, tutarsız olur.
- domain_schema.py → core/domain_schema.py. İçeriği saf pydantic şema, hiçbir şeye bağımlı değil, core/domains.py yanında durması doğal.

---

1. main.py eşleştirmesi

1a. Modül seviyesi (kod bloğu / sabit / global)

┌────────────┬───────────────────────────────────────────────────────────────────┬──────────────────────────────────────────────────────────────────────┐
│  main.py   │                                Öğe                                │                                Hedef                                 │
│   satır    │                                                                   │                                                                      │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 1–26       │ import bloğu                                                      │ dağılıyor (her dosya kendi ihtiyacını alır)                          │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 28–111     │ from tools import (...) 90 fonksiyonluk dev blok                  │ silinir — yerine domain bazlı importlar                              │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 113        │ DOGRULA_KOMUTU                                                    │ chat/service.py                                                      │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 115        │ load_dotenv()                                                     │ core/config.py (zaten orada da var)                                  │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 117–119,   │ ADMIN_PASSWORD, ADMIN_TOKEN_SURESI, KULLANICI_TOKEN_SURESI,       │ core/config.py üzerinden okunur; ADMIN_* → admin/service.py,         │
│ 122        │ KULLANICI_GUNLUK_SORU_LIMITI                                      │ KULLANICI_* → auth/service.py yerel sabiti                           │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 121        │ gecerli_admin_tokenlari (RAM dict)                                │ admin/service.py                                                     │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 124–129    │ TOOL_ETIKETLERI                                                   │ chat/tools.py                                                        │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 131–132    │ GEMINI_API_KEY, GEMINI_LLM_API_KEY                                │ core/llm.py                                                          │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 135–143    │ Settings.embed_model / Settings.llm kurulumu                      │ core/llm.py                                                          │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 145–154    │ vector_store, index                                               │ core/vector.py                                                       │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 158–260    │ tools = [FunctionTool.from_defaults(...)] (8 tool tanımı +        │ chat/tools.py                                                        │
│            │ açıklamaları)                                                     │                                                                      │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 262–333    │ agent_olustur + cekirdek_kurallar metni                           │ chat/service.py                                                      │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 335        │ app = FastAPI()                                                   │ main.py (kalır)                                                      │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 337–340    │ @app.on_event("startup") → migrasyonlari_calistir(),              │ main.py (kalır); çağırdıkları core/db.py ve core/domains.py'den      │
│            │ domain_esiklerini_yukle()                                         │ gelir                                                                │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 342–348    │ CORS middleware                                                   │ main.py (kalır)                                                      │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 363–364    │ sohbet_baglam_deposu, sohbet_cevap_deposu                         │ core/state.py                                                        │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 452        │ _google_state_deposu                                              │ auth/service.py                                                      │
├────────────┼───────────────────────────────────────────────────────────────────┼──────────────────────────────────────────────────────────────────────┤
│ 392        │ _istemci_ip                                                       │ auth/router.py (yalnızca auth endpoint'leri kullanıyor)              │
└────────────┴───────────────────────────────────────────────────────────────────┴──────────────────────────────────────────────────────────────────────┘

1b. Pydantic modelleri

┌────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┬──────────────────────────────┐
│                                                         Model                                                          │            Hedef             │
├────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────────────────┤
│ KayitIstegi, GirisIstegi, SifreSifirlamaIstegiModeli, SifreSifirlamaOnayIstegi, ProfilGuncelleIstegi,                  │ auth/schemas.py              │
│ KullaniciAktiflikIstegi                                                                                                │                              │
├────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────────────────┤
│ AdminGirisIstegi, AyarlarIstegi, CacheSilIstegi, DomainsKaydetIstegi                                                   │ admin/schemas.py (yeni       │
│                                                                                                                        │ dosya)                       │
├────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────────────────┤
│ Mesaj, SoruIstegi, BaslikGuncelleIstegi, GeriBildirimIstegi                                                            │ chat/schemas.py (yeni dosya) │
└────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┴──────────────────────────────┘

▎ Not: KullaniciAktiflikIstegi admin endpoint'i tarafından kullanılıyor ama konusu kullanıcı → auth/schemas.py'de tutup admin/router.py'nin import etmesi daha temiz. Sana kalmış.

1c. Endpoint'ler (tamamı — 40 adet)

┌─────────────────────────────────────────┬─────────────────────────────────────┬───────────────────────────────────────────────────────┐
│                Endpoint                 │              Fonksiyon              │                     Hedef router                      │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /kayit                             │ kullanici_kayit                     │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /google-giris                       │ google_girise_yonlendir             │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /google-callback                    │ google_callback                     │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /giris                             │ kullanici_giris                     │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ (dependency)                            │ kullanici_dogrula                   │ auth/service.py (tüm router'lar buradan Depends alır) │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /sifre-sifirlama-iste              │ sifre_sifirlama_iste                │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /sifre-sifirlama-dogrula            │ sifre_sifirlama_dogrula_endpoint    │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /sifre-sifirlama-onayla            │ sifre_sifirlama_onayla              │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /eposta-dogrula                     │ eposta_dogrula                      │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /eposta-dogrulama-gonder           │ eposta_dogrulama_yeniden_gonder     │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ (dependency)                            │ admin_kullanici_dogrula             │ auth/service.py (cookie + is_admin)                   │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /cikis                             │ kullanici_cikis                     │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /ben                                │ ben_kimim                           │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ PUT /ben                                │ ben_guncelle                        │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /hesabim/giris-gecmisi              │ hesabim_giris_gecmisi               │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /hesabim/kullanim                   │ hesabim_kullanim                    │ auth/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/kullanicilar                 │ admin_kullanicilari_listele         │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ PUT /admin/kullanicilar/{id}/aktiflik   │ admin_kullanici_aktiflik_degistir   │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /admin/giris                       │ admin_giris                         │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ (dependency)                            │ admin_dogrula (Bearer, eski sistem) │ admin/service.py                                      │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /admin/cikis                       │ admin_cikis                         │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/panel                        │ admin_panel                         │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/ayarlar                      │ admin_ayarlar_getir                 │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ PUT /admin/ayarlar                      │ admin_ayarlar_kaydet                │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/girisler                     │ admin_girisler                      │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/kullanim-detay               │ admin_kullanim_detay                │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/cache-listesi                │ admin_cache_listesi                 │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /admin/cache/sil                   │ admin_cache_sil                     │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /admin/cache/tumunu-sil            │ admin_cache_tumunu_sil              │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/istatistikler                │ admin_istatistikler                 │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/domains-config               │ admin_domains_getir                 │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ PUT /admin/domains-config               │ admin_domains_kaydet                │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /admin/geri-bildirimler             │ admin_geri_bildirimler              │ admin/router.py                                       │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /domainler                          │ domainler                           │ chat/router.py ⚠️ (karar #4)                          │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /sohbet                            │ yeni_sohbet                         │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /sohbetler                          │ sohbetler                           │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /sohbet/{id}                        │ sohbet_getir                        │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ PUT /sohbet/{id}/baslik                 │ sohbet_baslik_guncelle              │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ DELETE /sohbet/{id}/mesaj/{mid}/sonrasi │ sohbet_mesaj_sonrasini_sil          │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ DELETE /sohbet/{id}                     │ sohbet_sil_endpoint                 │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /sor                               │ soru_sor                            │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /sor-stream                        │ soru_sor_stream                     │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ (helper)                                │ sse                                 │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ PUT /mesaj/{id}/geri-bildirim           │ mesaj_geri_bildirim                 │ chat/router.py                                        │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /kullanim-limiti                    │ kullanim_limiti                     │ chat/router.py ⚠️ (karar #4)                          │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ POST /belge-yukle                       │ belge_yukle                         │ documents/router.py                                   │
├─────────────────────────────────────────┼─────────────────────────────────────┼───────────────────────────────────────────────────────┤
│ GET /health                             │ health_check                        │ main.py (kalır)                                       │
└─────────────────────────────────────────┴─────────────────────────────────────┴───────────────────────────────────────────────────────┘

---

2. tools.py eşleştirmesi (tam liste, 2601 satırın tamamı)

→ core/state.py

┌─────────────────────────────────────────────────────────────────────────┬────────────────┐
│                                   Öğe                                   │ tools.py satır │
├─────────────────────────────────────────────────────────────────────────┼────────────────┤
│ _aktif_conversation_id, _aktif_domain, _aktif_kullanici_id (contextvar) │ 12–22          │
├─────────────────────────────────────────────────────────────────────────┼────────────────┤
│ _gorsel_yuku_deposu                                                     │ 32             │
├─────────────────────────────────────────────────────────────────────────┼────────────────┤
│ son_gorsel_yukunu_al_ve_temizle                                         │ 35             │
├─────────────────────────────────────────────────────────────────────────┼────────────────┤
│ aktif_kullaniciyi_ayarla                                                │ 42             │
├─────────────────────────────────────────────────────────────────────────┼────────────────┤
│ aktif_domaini_ayarla                                                    │ 51             │
├─────────────────────────────────────────────────────────────────────────┼────────────────┤
│ aktif_domaini_getir                                                     │ 66             │
├─────────────────────────────────────────────────────────────────────────┼────────────────┤
│ aktif_sohbeti_ayarla                                                    │ 1027           │
└─────────────────────────────────────────────────────────────────────────┴────────────────┘

▎ sohbet_baglam_deposu / sohbet_cevap_deposu (main.py'den) da buraya gelir — kod içindeki yorum zaten "AYNI desen" diyor.

→ core/db.py

┌──────────────────────────────┬─────────┐
│             Öğe              │  satır  │
├──────────────────────────────┼─────────┤
│ PG_BAGLANTI                  │ 140     │
├──────────────────────────────┼─────────┤
│ SEMA_SQL (176 satırlık şema) │ 142–316 │
├──────────────────────────────┼─────────┤
│ migrasyonlari_calistir       │ 318     │
├──────────────────────────────┼─────────┤
│ pgvector_sorgula             │ 1266    │
└──────────────────────────────┴─────────┘

→ core/cache.py

┌────────────────────────────────────────────┬───────────────┐
│                    Öğe                     │     satır     │
├────────────────────────────────────────────┼───────────────┤
│ cache_ile_calistir                         │ 1228          │
├────────────────────────────────────────────┼───────────────┤
│ cache_listesi, cache_sil, cache_tumunu_sil │ 885, 892, 901 │
├────────────────────────────────────────────┼───────────────┤
│ cache_istatistikleri                       │ 1723          │
└────────────────────────────────────────────┴───────────────┘

▎ ⚠️ cache_listesi/sil/tumunu_sil/istatistikleri yalnızca admin endpoint'lerinden çağrılıyor. İstersen bunlar admin/service.py'ye de gidebilir; ben "cache mekanizması tek yerde" diye core/cache.py öneriyorum.

→ core/llm.py

┌────────────────────────────────────┬───────┐
│                Öğe                 │ satır │
├────────────────────────────────────┼───────┤
│ GEMINI_ESZAMANLI_LIMIT (Semaphore) │ 132   │
├────────────────────────────────────┼───────┤
│ _guvenli_llm_cagrisi               │ 1260  │
└────────────────────────────────────┴───────┘

→ core/domains.py

┌─────────────────────────────────────────────────────────────────────────────────────────────────────────┬───────────────┐
│                                                   Öğe                                                   │     satır     │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ TIP_ANSWER_POLICY, domain_answer_policy_getir                                                           │ 71, 86        │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ domain_listesi_getir                                                                                    │ 93            │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ domain_baglam_metni_uret                                                                                │ 109           │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ DATABRICKS_HOST, DATABRICKS_TOKEN_DOSYA, DOMAINS_YML_YOLU                                               │ 333–335       │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ _domain_esikleri_cache, _domain_hibrit_cache, _domain_rerank_cache, _domain_baglam_cache, _VARSAYILAN_* │ 338–344       │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ domain_esiklerini_yukle                                                                                 │ 347           │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ domain_esigini_getir, domain_hibrit_ayarini_getir, domain_rerank_ayarini_getir                          │ 395, 405, 417 │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ databricks_dosya_oku, databricks_dosya_yaz                                                              │ 427, 435      │
├─────────────────────────────────────────────────────────────────────────────────────────────────────────┼───────────────┤
│ domains_yaml_getir, domains_yaml_kaydet                                                                 │ 445, 449      │
└─────────────────────────────────────────────────────────────────────────────────────────────────────────┴───────────────┘

→ core/usage.py

┌───────────────────────────────────────────────────────────────────────────────────────────────────────────┬────────────────────┐
│                                                    Öğe                                                    │       satır        │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ GEMINI_GUNLUK_LIMIT, _gemini_kota_tarihi                                                                  │ 134, 136           │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ gunluk_kullanim_arttir, istek_logla, anlik_rpm                                                            │ 468, 488, 497      │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ gunluk_kullanim_getir, gunluk_kullanim_son_7_gun, gunluk_kullanim_son_30_gun                              │ 909, 1716, 504     │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ kullanici_kota_kontrol, kullanici_kota_arttir, kullanici_kota_durumu_getir, kullanici_kullanim_son_30_gun │ 813, 829, 842, 850 │
└───────────────────────────────────────────────────────────────────────────────────────────────────────────┴────────────────────┘

→ auth/service.py

┌───────────────────────────────────────────────────────────────────────────────────┬────────────────────┐
│                                        Öğe                                        │       satır        │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ sifre_hashle, sifre_dogrula                                                       │ 529, 537           │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ kullanici_olustur                                                                 │ 541                │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ kullanici_girisini_logla, kullanici_giris_gecmisi_getir                           │ 564, 576           │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ tum_kullanicilari_listele, kullanici_aktifligini_ayarla                           │ 585, 602           │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ kullanici_email_ile_getir, kullanici_id_ile_getir, kullanici_google_sub_ile_getir │ 615, 631, 647      │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ kullaniciya_google_sub_ekle                                                       │ 662                │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ kullanici_eposta_dogrula ⚠️ ölü kod — hiçbir yerden çağrılmıyor                   │ 679                │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ kullanici_sifre_guncelle, kullanici_bilgilerini_guncelle                          │ 691, 702           │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ giris_denemesi_asiri_mi, giris_denemesi_logla                                     │ 713, 732           │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ oturum_olustur, oturum_dogrula, oturum_sil, kullanicinin_tum_oturumlarini_sil     │ 744, 762, 792, 801 │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ eposta_dogrulama_tokeni_olustur, eposta_dogrulama_tokenini_kullan                 │ 2224, 2239         │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ sifre_sifirlama_tokeni_olustur/_dogrula/_kullan                                   │ 2262, 2277, 2294   │
├───────────────────────────────────────────────────────────────────────────────────┼────────────────────┤
│ + main.py'den: kullanici_dogrula, admin_kullanici_dogrula                         │ —                  │
└───────────────────────────────────────────────────────────────────────────────────┴────────────────────┘

→ core/email.py

┌─────────────────────┬───────┐
│         Öğe         │ satır │
├─────────────────────┼───────┤
│ brevo_eposta_gonder │ 2194  │
└─────────────────────┴───────┘

→ admin/service.py

┌──────────────────────────────────────────────────────────────────────────────────────────┬──────────┐
│                                           Öğe                                            │  satır   │
├──────────────────────────────────────────────────────────────────────────────────────────┼──────────┤
│ admin_giris_logla, admin_giris_loglarini_getir                                           │ 511, 860 │
├──────────────────────────────────────────────────────────────────────────────────────────┼──────────┤
│ sistem_ayari_getir, sistem_ayari_kaydet                                                  │ 867, 872 │
├──────────────────────────────────────────────────────────────────────────────────────────┼──────────┤
│ + main.py'den: gecerli_admin_tokenlari, admin_dogrula, ADMIN_PASSWORD/ADMIN_TOKEN_SURESI │ —        │
└──────────────────────────────────────────────────────────────────────────────────────────┴──────────┘

→ chat/service.py

┌───────────────────────────────────────────────────────────────────┬──────────────────┐
│                                Öğe                                │      satır       │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ OZET_VERSIYON                                                     │ 929              │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ yeni_sohbet_olustur, sohbetleri_listele, sohbet_mesajlarini_getir │ 932, 949, 970    │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ mesaj_kaydet                                                      │ 998              │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ son_kaynaklari_getir                                              │ 1030             │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ sohbet_adini_guncelle, sohbet_sil, mesaj_ve_sonrasini_sil         │ 1100, 1112, 1120 │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ sohbet_sahibi_mi                                                  │ 821              │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ geri_bildirim_kaydet, geri_bildirim_listesi                       │ 1143, 1155       │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ BEGENMEME_ESIK, begenmeme_uyarisi, arac_bazli_begenmeme_orani     │ 1178, 1181, 1190 │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ sadakat_kontrolu                                                  │ 1209             │
├───────────────────────────────────────────────────────────────────┼──────────────────┤
│ + main.py'den: agent_olustur, cekirdek_kurallar, DOGRULA_KOMUTU   │ —                │
└───────────────────────────────────────────────────────────────────┴──────────────────┘

→ chat/tools.py (agent'ın gördüğü tool'lar + özetleme)

┌──────────────────────────────────────────────────────────────────────────────────────────────────────┬──────────────────┐
│                                                 Öğe                                                  │      satır       │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ makale_ara                                                                                           │ 1276             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ makaleleri_listele                                                                                   │ 1476             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ makale_sayisi                                                                                        │ 1541             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ makale_chunklarini_getir                                                                             │ 1584             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ _chunk_ozetle, _makale_ozetle, _hafif_makale_ozetle                                                  │ 1607, 1618, 1643 │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ makaleleri_ozetle_async                                                                              │ 1648             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ belirli_makaleleri_ozetle_async ⚠️ yarı-ölü: main.py import ediyor ama tools listesine kayıtlı DEĞİL │ 1683             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ oncul_kaynagi_ozetle_async                                                                           │ 1064             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ _en_yakin_kaynagi_bul                                                                                │ 2425             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ sohbetin_son_belgesini_getir ⚠️ (karar #5 — documents mı chat mi)                                    │ 1043             │
├──────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ + main.py'den: tools = [...] listesi, TOOL_ETIKETLERI                                                │ —                │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┴──────────────────┘

→ chat/retrieval.py

┌────────────────────────────────────────────────┬──────────────────┐
│                      Öğe                       │      satır       │
├────────────────────────────────────────────────┼──────────────────┤
│ _tsquery_or_olustur                            │ 1736             │
├────────────────────────────────────────────────┼──────────────────┤
│ _reranker, _reranker_yukle, _rerank_ile_sirala │ 1761, 1764, 1780 │
├────────────────────────────────────────────────┼──────────────────┤
│ _extra_ayristir                                │ 1803             │
├────────────────────────────────────────────────┼──────────────────┤
│ _sparse_ara                                    │ 1818             │
├────────────────────────────────────────────────┼──────────────────┤
│ _rrf_birlestir                                 │ 1852             │
└────────────────────────────────────────────────┴──────────────────┘

→ documents/service.py

┌───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┬──────────────────┐
│                                                                Öğe                                                                │      satır       │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ PDF_MAX_BOYUT_MB, PDF_MAX_SAYFA, belge_metin_cikar                                                                                │ 1883, 1884, 1887 │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ belge_kaydet                                                                                                                      │ 1912             │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ belge_getir ⚠️ ölü kod — main.py import ediyor, hiç çağrılmıyor                                                                   │ 1927             │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ KONU_ANALIZI_PROMPT, belge_konu_analizi_yap                                                                                       │ 1943, 1959       │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ belge_konu_analizini_guncelle, belge_embed_edildi_isaretle                                                                        │ 1976, 1989       │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ KARSILASTIRMA_PROMPT, _kaynak_degerlendir                                                                                         │ 1997, 2024       │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ belgeyi_literatur_ile_karsilastir_async (agent tool)                                                                              │ 2041             │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ KISISEL_BELGE_DOMAIN_ISARETI ⚠️ makale_ara da bunu kullanıyor → core/state.py veya core/config.py'ye almak gerekebilir (karar #6) │ 2111             │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ _kisisel_belgeyi_embed_et                                                                                                         │ 2113             │
├───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┼──────────────────┤
│ kisisel_belgede_ara_async (agent tool)                                                                                            │ 2145             │
└───────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┴──────────────────┘

→ images/service.py

┌──────────────────────────────────────────────────────────┬────────────┐
│                           Öğe                            │   satır    │
├──────────────────────────────────────────────────────────┼────────────┤
│ _makale_kaynak_bilgisini_getir                           │ 2305       │
├──────────────────────────────────────────────────────────┼────────────┤
│ _arxiv_gorselleri_cikar                                  │ 2321       │
├──────────────────────────────────────────────────────────┼────────────┤
│ _pubmed_gorselleri_cikar                                 │ 2377       │
├──────────────────────────────────────────────────────────┼────────────┤
│ _gorselleri_getir_ve_cachele                             │ 2456       │
├──────────────────────────────────────────────────────────┼────────────┤
│ _en_iyi_gorseli_bul                                      │ 2478       │
├──────────────────────────────────────────────────────────┼────────────┤
│ GORSEL_ANALIZ_PROMPT, _gorsel_analizini_getir_ve_cachele │ 2494, 2515 │
├──────────────────────────────────────────────────────────┼────────────┤
│ gorseli_getir_async (agent tool)                         │ 2552       │
└──────────────────────────────────────────────────────────┴────────────┘

---

3. Kritik teknik riskler (taşımadan önce karara bağlanmalı)

🔴 R1 — PG_BAGLANTI monkeypatch'i kırılacak

tests/conftest.py:46 → tools.PG_BAGLANTI = TEST_PG_BAGLANTI
golden_eval/retriever_runner.py:65 → _tools_modul.PG_BAGLANTI = _PG_BAGLANTI

Bu, modül-seviyesi global'i yeniden bağlama hilesi. Şu an çalışıyor çünkü tüm DB fonksiyonları tek modülde ve psycopg2.connect(**PG_BAGLANTI) diye global'i runtime'da okuyor. Fonksiyonlar 8 ayrı modüle dağılıp from core.db import PG_BAGLANTI yaparsa, her modül import anında kopyasını alır — core.db.PG_BAGLANTI'yı patch'lemek hiçbirini etkilemez, tüm testler prod DB'ye bağlanmaya çalışır.

İki çözüm var (senin onayın lazım):
- (A) Önerdiğim: core/db.py'ye def baglanti_ac(): return psycopg2.connect(**PG_BAGLANTI) ekle; ~45 çağrı yerinde psycopg2.connect(**PG_BAGLANTI) → db.baglanti_ac() olur. Test tek yeri patch'ler. (Fonksiyon mantığı değişmiyor, sadece bağlantı açma satırı.)
- (B) Her modülde from core import db + psycopg2.connect(**db.PG_BAGLANTI) — db modül nesnesi paylaşıldığı için patch işler. Daha az müdahale, biraz daha çirkin.

🔴 R2 — from main import Settings / index / vector_store (10 yer)

tools.py satır 1071, 1291, 1655, 1688, 2050, 2122, 2156, 2443, 2483, 2586.
Yeni yapıda: from core.llm import Settings / from core.vector import index, vector_store.
Ayrıca tests/conftest.py:159-180'deki _main_modulunu_sahte_yap fixture'ı sahte bir main modülü enjekte ediyor — bu fixture'ın sahte core.llm / core.vector enjekte edecek şekilde güncellenmesi zorunlu, yoksa testler gerçek Gemini'ye çıkar.

🟠 R3 — tests/test_api_endpoints.py monkeypatch'leri

- monkeypatch.setattr(main, "ADMIN_PASSWORD", ...) (satır 48, 63) → admin.service'e taşınacak
- monkeypatch.setattr(main, "agent_olustur", ...) (satır 109) → artık chat.router'ın import ettiği isim patch'lenmeli

🟠 R4 — Dockerfile

COPY main.py . / COPY tools.py . / COPY config.py . / COPY domain_schema.py . satırları paket yapısıyla birlikte güncellenmek zorunda (COPY core/ core/ vb.), yoksa container ayağa kalkmaz.

🟡 R5 — Döngüsel import riski

chat/tools.py → documents/service.py ve images/service.py import edecek (tool listesi için). documents/service.py de chat/tools.py'deki makale_ara'yı çağırıyor (satır 2077). Gerçek bir döngü var. Çözüm: belgeyi_literatur_ile_karsilastir_async içindeki makale_ara import'unu fonksiyon içine almak (kodda zaten bu desen var) veya makale_ara'yı chat/retrieval.py'ye almak.

🟡 R6 — golden_eval/retriever_runner.py import'u

from tools import (_sparse_ara, _rrf_birlestir, _rerank_ile_sirala, domain_hibrit_ayarini_getir, domain_rerank_ayarini_getir, domain_esiklerini_yukle) → yeni hâli:
from chat.retrieval import _sparse_ara, _rrf_birlestir, _rerank_ile_sirala
from core.domains import domain_hibrit_ayarini_getir, domain_rerank_ayarini_getir, domain_esiklerini_yukle
from core import db  # PG_BAGLANTI patch'i için

---

4. Senden onay bekleyen 6 karar

┌─────┬────────────────────────────────────────────────────────────────────────────────────────────────┬────────────────────────────────────────────────┐
│  #  │                                              Soru                                              │                     Önerim                     │
├─────┼────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────────────────────────────────┤
│ 1   │ PG_BAGLANTI sorunu: A mı B mi?                                                                 │ A (db.baglanti_ac()) — test/eval için en       │
│     │                                                                                                │ sağlam                                         │
├─────┼────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────────────────────────────────┤
│ 2   │ config.py ve domain_schema.py → core/ altına taşınsın mı, kökte mi kalsın?                     │ core/ altına                                   │
├─────┼────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────────────────────────────────┤
│ 3   │ Önerdiğim 6 ek dosya (core/state.py, core/vector.py, core/domains.py, core/usage.py,           │ Hepsi                                          │
│     │ core/email.py, chat/retrieval.py) kabul mü?                                                    │                                                │
├─────┼────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────────────────────────────────┤
│ 4   │ Public ama chat'e ait olmayan /domainler ve /kullanim-limiti nereye?                           │ chat/router.py (frontend zaten sohbet          │
│     │                                                                                                │ ekranından çağırıyor)                          │
├─────┼────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────────────────────────────────┤
│ 5   │ sohbetin_son_belgesini_getir — chat mi documents mı?                                           │ documents/service.py (belge tablosunu okuyor)  │
├─────┼────────────────────────────────────────────────────────────────────────────────────────────────┼────────────────────────────────────────────────┤
│ 6   │ KISISEL_BELGE_DOMAIN_ISARETI sabiti nereye? (makale_ara + documents ortak kullanıyor)          │ core/config.py                                 │
└─────┴────────────────────────────────────────────────────────────────────────────────────────────────┴────────────────────────────────────────────────┘

Ölü kod tespiti (bilgi amaçlı, silme önerisi değil): kullanici_eposta_dogrula (hiç çağrılmıyor), belge_getir (import ediliyor, çağrılmıyor), belirli_makaleleri_ozetle_async (import ediliyor ama agent tool listesine kayıtlı değil). Bunları taşırken aynen taşıyacağım, silmeyeceğim — ama OLU_KOD_ENVANTERI.md güncellemesinde 6. adımda bunlara değineceğim.

---

Onaylarsan 2. adıma (bağımlılık grafiği + contextvar yerleşimi + golden_eval/tests import listesi) geçiyorum. Yukarıdaki 6 karardaki tercihlerini de yazarsan tabloyu ona göre kesinleştiririm.

✻ Churned for 4m 56s

※ recap: Goal: split the backend's giant main.py and tools.py into domain packages. I read everything and posted a full function-to-file mapping table, with 6 open decisions. Next: your approval before I build the dependency graph. (disable recaps in /config)

❯ Sonra devam edicez bunları bir md dosyasına kaydet 2.adıma geçeceğini de belirt
⧉ Selected 1 lines from ..\..\Continue.md in Visual Studio Code

  Ran 1 shell command

● Write(~\Desktop\ArticlesPipeline\rag_webapp\backend\MODULERLESTIRME_PLANI.md)
Wrote 399 lines to ..\backend\MODULERLESTIRME_PLANI.md
# Backend Modülerleştirme Planı (Netflix Dispatch deseni)

> **Durum:** Adım 1 (keşif + eşleştirme tablosu) TAMAMLANDI.
> **Sıradaki:** Adım 2 — bağımlılık grafiği, contextvar/paylaşılan durum yerleşimi,
> `golden_eval/` ve `tests/` import güncelleme listesi.
> **Tarih:** 2026-08-24
> **Kural:** Bu bir planlama belgesidir. Kod taşıma işlemi Adım 3'ten itibaren,
> her domain için AYRI onayla yapılacak. Fonksiyon isimleri, mantığı ve davranışı
> DEĞİŞMEYECEK — sadece dosya/paket konumları değişiyor.
… +396 lines

Kaydedildi: rag_webapp/backend/MODULERLESTIRME_PLANI.md (yeni dosya — bu oturumdaki tek yazma işlemi; kod dosyalarına dokunulmadı).

Belgenin içeriği:

┌───────┬────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ Bölüm │                                                                     İçerik                                                                     │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 0     │ Hedef yapıya eklenmesi gereken 6 ek dosya + config.py/domain_schema.py değerlendirmesi                                                         │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 1     │ main.py eşleştirmesi — modül seviyesi, Pydantic modelleri, 40 endpoint'in tamamı                                                               │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 2     │ tools.py eşleştirmesi — 2601 satırın tamamı, satır numaralarıyla, hedef dosya bazında                                                          │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 3     │ 6 kritik teknik risk (R1 PG_BAGLANTI patch'i, R2 from main import, R3 test monkeypatch'leri, R4 Dockerfile, R5 döngüsel import, R6             │
│       │ golden_eval)                                                                                                                                   │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 4     │ Onay bekleyen 6 karar — "Karar" sütunu şu an _bekliyor_, cevaplarını verdiğinde doldururum                                                     │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 5     │ Ölü kod tespiti (3 fonksiyon)                                                                                                                  │
├───────┼────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ 6     │ Yol haritası — Adım 1 ✅ işaretli, Adım 2 "← SIRADAKİ" olarak belirtilmiş                                                                      │
└───────┴────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘

Sıradaki adım (2): bağımlılık grafiği — hangi fonksiyon hangisini çağırıyor, contextvar'lar ve paylaşılan modül-seviyesi durumların (_aktif_domain, _aktif_kullanici_id, _aktif_conversation_id, _gorsel_yuku_deposu, sohbet_baglam_deposu/sohbet_cevap_deposu, gecerli_admin_tokenlari, _google_state_deposu) tam olarak nerede tanımlanıp nerede okunduğu, ve golden_eval/ + tests/ importlarının satır satır yeni hâli.

"Devam" dediğinde Adım 2'ye başlıyorum. 4. bölümdeki 6 karara da o arada cevap verirsen tabloyu kesinleştirip belgeye işlerim.

✻ Baked for 4m 20s
                                                                                                                      ✔ Update installed · Restart to update
─── History 3/3 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
❯ Sonra devam edicez bunları bir md dosyasına kaydet 2.adıma geçeceğini de belirt
──────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
  ⏵⏵ auto mode on (shift+ta
