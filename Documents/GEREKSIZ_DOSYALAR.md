# Gereksiz / Şüpheli Dosya Envanteri

> Tarama tarihi: **2026-08-25**
> Kapsam: `ArticlesPipeline/` kök dizininin tamamı (`.git/` hariç).
> Branch: `umutcanokumus-patch-1`, commit `9d5d03d` + working tree.
> **Bu rapor SALT ANALİZDİR. Hiçbir dosya silinmedi, taşınmadı, yeniden adlandırılmadı.**
> Karar tamamen kullanıcıya aittir.

> **GÜNCELLEME — 2026-09-02 (Faz C-test).** Analiz tarihinden sonra bir temizlik
> yapıldı (commit `5dc7cec`). Aşağıdaki tablolara **"Durum" sütununda** işaretlendi;
> tarama tarihindeki tespitler değiştirilmedi. Özet:
> Bölüm 2'nin tamamı (5 cookie/oturum dosyası) **temizlendi ✅**;
> Bölüm 1'in 4 dosyasından **yalnızca 1'i** silindi, 3'ü hâlâ takipli;
> Bölüm 5'teki `image-*.png`'lerin 17'si silindi, **4'ü hâlâ takipli**.
> Ayrıca `Documents/apikey.txt` takipten çıkarıldı (`.gitignore:25`).
> Kanıtlı döküm: `FAZ_C_TEST_OZET.md` §A.1–A.4 ve §A.24.

Ölçüt: dosyanın ArticlesPipeline'ın resmi yapısında (README.md → "Dizin Yapısı":
Airflow, Databricks, dbt, backend, frontend, golden_eval) tanımlı bir yeri var mı?

---

## 1. Kesin Gereksiz — Yanlışlıkla Oluşmuş Boş Dosyalar

Hepsi **git'te takipli**, ilk kez `df1d92b` (D3 fazı) ile commit'lenmiş. İsimleri
kabuk komutlarının kendisi (`cd`, `curl`, `docker`, `python`) — büyük olasılıkla
Windows'ta yanlış yönlendirme (`>` operatörü) ya da kesilmiş bir komut sonucu
oluşmuş sıfır baytlık artıklar.

| Dosya | Boyut | Durum | Not |
|---|---|---|---|
| `airflow-docker/cd` | 0 B | ⚠ **hâlâ takipli** (C-test'te silinmedi) | Dosya adı bir kabuk komutu; içi boş, hiçbir yerden referans verilmiyor. |
| `airflow-docker/curl` | 0 B | ⚠ **hâlâ takipli** (C-test'te silinmedi) | Aynı; `docker-compose.yaml` / DAG'lar bu isme atıf yapmıyor. |
| `airflow-docker/docker` | 0 B | ⚠ **hâlâ takipli** (C-test'te silinmedi) | Aynı. |
| `rag_webapp/frontend/python` | 0 B | **TEMİZLENDİ ✅ (2026-09-02, C-test)** | `frontend/` altında uzantısız, boş bir "python" dosyası; `index.html` tek frontend dosyası, bunu kullanan yok. |

---

## 2. Kesin Gereksiz — Depoya Girmiş Oturum/Kimlik Artıkları ⚠ GÜVENLİK

`curl -c/-b` ile elle API testi yaparken üretilmiş **Netscape cookie jar** dosyaları.
Beşi de **git'te takipli** ve içlerinde gerçek `kullanici_token` oturum UUID'leri var
(örn. `kul2.txt` → `kullanici_token 8021ea6a-...`). Bunlar proje yapısının parçası
değil; ayrıca depoya sızmış kimlik bilgisidir.

| Dosya | Boyut | Durum | Not |
|---|---|---|---|
| `airflow-docker/cookies.txt` | 234 B | **TEMİZLENDİ ✅ (2026-09-02, C-test)** | `kullanici_token` oturum çerezi içeriyor. |
| `airflow-docker/cookies2.txt` | 135 B | **TEMİZLENDİ ✅ (2026-09-02, C-test)** | Boş jar (yalnızca libcurl başlığı) — yine de artık. |
| `airflow-docker/kul1.txt` | 234 B | **TEMİZLENDİ ✅ (2026-09-02, C-test)** | `kullanici_token` oturum çerezi. |
| `airflow-docker/kul2.txt` | 234 B | **TEMİZLENDİ ✅ (2026-09-02, C-test)** | `kullanici_token` oturum çerezi. |
| `airflow-docker/admin_cookie.txt` | 234 B | **TEMİZLENDİ ✅ (2026-09-02, C-test)** | Admin hesabının `kullanici_token` çerezi. |

> Bu dosyalar yalnızca çalışma kopyasından silinirse **git geçmişinde kalmaya devam
> eder**. Token'lar zaten süresi dolmuş/iptal edilebilir olsa da, temizlikle birlikte
> `.gitignore`'a `*cookie*.txt` benzeri bir kural eklemek ve ilgili oturumları
> `oturumlar` tablosundan düşürmek mantıklı olur.

---

## 3. Gereksiz — Denemelik / Geçici Çalışma Dosyaları

| Dosya | Boyut | Durum | Not |
|---|---|---|---|
| `airflow-docker/sor_istegi.json` | 119 B | **takipsiz** | `POST /sor` endpoint'ini `curl` ile denemek için yazılmış tek satırlık istek gövdesi (`{"soru":"engineering domain hakkinda ne var",...}`). Elle test artığı; kodda okuyan yok. |
| `Yeni Text Document.txt` | 24 KB | takipsiz (`.gitignore`'da) | Windows'un varsayılan "yeni metin belgesi" adı. Zaten yok sayılıyor; sadece çalışma kopyasında duruyor. |

---

## 4. Üretilmiş / Yeniden Üretilebilir Klasörler (git'e girmemiş, ama diskte duruyor)

**İyi haber:** bunların **hiçbiri git'te takipli değil** — `git ls-files` ile
`__pycache__`, `.pytest_cache`, `node_modules`, `.venv`, `logs/`, `target/` araması
**sıfır sonuç** verdi. Yani yanlışlıkla commit edilmiş büyük dosya yok.

| Klasör | Boyut | `.gitignore`'da? | Not |
|---|---|---|---|
| `airflow-docker/logs/` | 22 MB | ✅ evet | Airflow task log'ları; en büyük kalem. |
| `dbt_local_project/target/` | 2.0 MB | ✅ evet (kök + `dbt_local_project/.gitignore`) | dbt derleme çıktısı. |
| `dbt_local_project/logs/` | 1.5 MB | ✅ evet | dbt log'ları. |
| `rag_webapp/backend/__pycache__/` + 7 paket alt klasörü | ~860 KB | ⚠ **hayır** | `.gitignore`'da yalnızca `*.pyc` var, `__pycache__/` **yok**. Şu an takipsiz kalmasını sağlayan tek şey `*.pyc` kuralı; klasörün kendisi için açık kural eklemek daha güvenli. |
| `airflow-docker/dags/__pycache__/` | 68 KB | ✅ evet (`airflow-docker/dags/__pycache__/`) | Yalnızca bu tek yol için kural var, geneli kapsamıyor. |
| `.pytest_cache/`, `rag_webapp/.pytest_cache/`, `rag_webapp/backend/.pytest_cache/`, `airflow-docker/.pytest_cache/` | ~30 KB | ⚠ **hayır** | Dört ayrı `.pytest_cache` birikmiş (pytest'in farklı dizinlerden koşulduğunun izi). Kendi içlerinde `.gitignore` taşıdıkları için git'e girmiyorlar, ama kök `.gitignore`'a eklenmeleri temizdir. |

### `.gitignore`'da olması gerekip olmayanlar

Aşağıdaki kurallar şu an **eksik**. Hiçbiri acil değil (ilgili dosyalar bugün takipsiz),
ama koruma tesadüfe dayanıyor:

```gitignore
__pycache__/
.pytest_cache/
.venv/
node_modules/
.claude/                 # .claude/settings.local.json takipsiz ama kuralsız
*.hf_cache/              # Dockerfile HF_HOME=/app/.hf_cache — host'a taşarsa ~1.1 GB
```

---

## 5. Proje Yapısında Yeri Olmayan / Amacı Belirsiz Dosyalar — ŞÜPHELİ

Bunlar **gereksiz olduğu kesin değil**; README'de tarif edilen resmi yapıda yerleri yok
ama içerikleri projeyle ilgili. Karar kullanıcıya ait.

| Dosya / Klasör | Boyut | Durum | Neden şüpheli |
|---|---|---|---|
| `image.png` … `image-13.png` (14 dosya) | toplam 584 KB | **KISMEN TEMİZLENDİ ⚠ (2026-09-02, C-test)** — 17 görsel silindi; `image-7/12/14/19.png` **hâlâ takipli** | Kök dizinde numaralı 14 ekran görüntüsü. `README.md` bunlara **hiç atıf yapmıyor** (grep → 0); tek referans veren `Continue.md` (kişisel not defteri). Yani depo kökünü kirleten, yalnızca bir çalışma notunun kullandığı görseller — bir `docs/` veya `notlar/` alt klasörüne toplanmaları düşünülebilir. |
| `rag_webapp/backend/MODULERLESTIRME_PLANI.md` | 140 KB | **takipsiz** | Modülerleştirme tamamlandı; bu, iş bitince değeri düşen bir çalışma planı. Deponun en büyük tek metin dosyası. Arşivlenir ya da tutulacaksa `Continue.md` gibi "not defteri" bölümüne konumlandırılır. |
| `rag_webapp/OLU_KOD_ENVANTERI.md` | 22 KB | takipli | 2026-08-20 tarihli, silinmiş `main.py`/`tools.py` satır numaralarına göre yazılmış. Frontend bulguları hâlâ geçerli, backend bulguları artık `rag_webapp/backend/OLU_KOD_ENVANTERI.md` ile değiştirildi. **İkisi birden durduğu sürece hangisinin güncel olduğu belirsiz.** |
| `Continue.md` | 68 KB | takipli | Kişisel "nerede kaldım" not defteri. README bunu açıkça "kod değil, not defteri" diye etiketliyor → bilinçli tutuluyor, ama depoya mı yoksa yerel bir nota mı ait olduğu kullanıcı kararı. |
| `BULGULAR.md` | 10 KB | takipli | Aynı kategori; README'de "not defteri / analiz dosyaları" altında kayıtlı. |
| `KONFIGURASYON-ANALIZI.md` | 15 KB | takipli | Aynı kategori. |
| `article_pipeline_dashboard.pbix` | 48 KB | takipli | Power BI dosyası (ikili). README "Dizin Yapısı"nda listeli → **projeye ait**, ama ikili dosya olduğu için her değişiklikte tam kopya olarak commit'lenir. `.gitattributes`'ta LFS kuralı yok. |
| `airflow-docker/config/airflow.cfg` | 170 KB | **UNTRACK EDİLDİ ✅ (2026-09-02, C-test)** — `.gitignore:5`; içindeki anahtarların **rotasyonu hâlâ açık** (`BULGULAR.md` A1) | Airflow'un tam varsayılan config'i; README'de listeli → **bilinçli tutuluyor**. Yalnızca boyut olarak dikkat çekiyor. |
| `golden_eval/golden_set_taslak.jsonl`, `..._engineering_taslak.jsonl`, `..._tip_taslak.jsonl` | 26 + 9 + 24 KB | takipli | `soru_uret.py`'nin ürettiği **taslak** setler; elle gözden geçirilip dondurulmuş sürümleri (`golden_set*.jsonl`) zaten yanlarında duruyor. Yeniden üretilebilir ara çıktılar — README'de taslak dosyalar dizin ağacında listelenmiyor. |
| `dbt_local_project/README.md` | 17 B | takipli | Tek satır: `# DataEngineering`. İçerik taşımıyor; ya doldurulmalı ya kaldırılmalı. |

---

## 6. Aranan Ama BULUNMAYAN Kategoriler

Tarandı, **sonuç yok** — bu kategorilerde temizlik gerekmiyor:

- IDE artıkları: `.vscode/`, `.idea/`, `*.swp`, `*.iml` → yok.
- OS artıkları: `.DS_Store`, `Thumbs.db`, `desktop.ini` → yok.
- Yedek/eski kopyalar: `*.bak`, `*.orig`, `*~`, `*_eski*`, `backup_*`, `*kopya*`, `*copy*` → yok.
- Taslak isimli dosyalar: `deneme*`, `test123*`, `untitled*` → yok.
- Yanlışlıkla commit edilmiş ağır klasör: `.venv/`, `node_modules/`, `*.pyc` → git'te **hiç yok**.
- Projeyle konusu alakasız kişisel belge (fotoğraf, CV, fatura vb.) → yok. Kökteki
  `image-*.png` dosyaları projeyle ilgili ekran görüntüleridir (bkz. Bölüm 5).
- `.env` dosyaları (`airflow-docker/.env`, `rag_webapp/backend/.env`,
  `dbt_local_project/dbt_profile/.user.yml`) → hepsi takipsiz ve `.gitignore` kapsamında,
  yanlarında `.env.example` şablonları var. **Doğru kurulmuş, dokunulmamalı.**

---

## 7. Özet

| Kategori | Adet | Toplam boyut |
|---|---|---|
| Kesin gereksiz — boş komut-adı artığı (takipli) | 4 | 0 B |
| Kesin gereksiz — cookie/oturum artığı (takipli, ⚠ güvenlik) | 5 | ~1 KB |
| Kesin gereksiz — geçici test dosyası | 2 | ~24 KB |
| Üretilmiş klasör (git'e girmemiş, diskte) | 9 | ~26 MB |
| Şüpheli — elle karar gerektiren | 10 kalem | ~1 MB |

**En yüksek öncelikli iki iş:** (1) Bölüm 2'deki cookie dosyaları — depoda kimlik
bilgisi duruyor; (2) Bölüm 1'deki dört boş dosya — sıfır risk, tek satırlık temizlik.

**Hiçbir dosya silinmedi.**
