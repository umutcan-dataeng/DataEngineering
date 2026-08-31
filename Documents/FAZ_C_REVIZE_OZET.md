# Faz C-revize — Özet Rapor

_Son güncelleme: 2026-08-31 · Branch: `umutcanokumus-patch-1`_

Bu belge, Faz C-revize sürecinde yapılan ölçüm, düzeltme ve karar işlerinin tek yerde
toplanmış özetidir. `Continue.md` "karar ve sıra" notudur, bu belge ise **ne ölçüldü,
hangi sayı çıktı, neden bu karar verildi** sorusunun cevabıdır. Kod ile bu belge
çelişirse **kod kazanır**.

İlgili belgeler: `README.md` §Retrieval Değerlendirmesi (araç/bayrak referansı) ·
`Continue.md` (roadmap sırası) · `KONFIGURASYON-ANALIZI.md` (genellik seviyesi).

---

## 1. Giriş

**Amaç:** Yeni bir domain eklemeden, yeni bir yetenek açmadan — **mevcut 3 domain'de
(`ai_tech`, `engineering`, `tip`) retrieval kalitesini en iyi hâle getirmek.** Faz C
(C1 hibrit arama, C2 rerank, C4 sorgu ayrıştırma) katmanları kurmuştu; C-revize bu
katmanların *kalibrasyonunu, ölçümünü ve dürüstlüğünü* ele alır.

Faz C-revize maddeleri:

| # | Madde | Durum |
|---|---|---|
| **C-R1** | Transparency layer — "doğrula" akışının uçtan uca çalışır hâle getirilmesi | ✅ tamamlandı |
| **C-R2** | Eval set genişlemesi — dal bazlı ve çapraz-domain soruların eklenmesi | ✅ tamamlandı |
| **C-R3** | HyDE A/B testi — hipotetik cevap embedding'inin retrieval'a katkısı | ✅ ölçüldü → **terk edildi** |
| **C-R4** | Citation-level grounding | 🔄 devam ediyor |
| **C-R5** | Chunk / embedding re-tuning | 🔄 devam ediyor |

Bunların yanında, tek bir maddeye bağlanmayan iki enine iş yürütüldü ve bu belgede
raporlanıyor: **eşik kalibrasyonu** (§2) ve **faithfulness / answer relevancy ölçüm
katmanı** (§5).

> **Not:** C-R3 başlığı roadmap dosyasında yazılı hâlde bulunamadı; bu belgede fiilen
> yürütülen HyDE A/B çalışması C-R3 olarak numaralandırılmıştır. Roadmap'teki asıl
> başlık farklıysa bu tablo düzeltilmelidir.

---

## 2. Eşik kalibrasyonu

### Eski durum

| Domain | `esik` | Kalibre edildi mi? |
|---|---|---|
| `ai_tech` | 0.6 | ✅ (Faz A3) |
| `engineering` | 0.5 | ❌ varsayılan |
| `tip` | 0.5 | ❌ varsayılan — B1'de arXiv'den kopyalanan değer |

Semptom net ölçülebilirdi: domain filtresiz senaryoda **`bos_donme_orani = 0.0`** —
yani sistem, korpusta karşılığı olmayan sorularda dahi **hiç susmuyordu**. Negatif
sorulara bile bir şeyler döndürüyor, "bilgi yok" diyemiyordu.

### Yöntem

`esik_sweep.py`'a `--domain` filtresi eklendi ve üç domain **ayrı ayrı**, `0.3–0.8`
aralığında taranarak ölçüldü. Sweep her soru için pgvector'a bir kez gidip (`esik=0.0`)
adayları Python'da filtreliyor — yani eşik karşılaştırması aynı ham skorlar üzerinde
yapılıyor, retrieval gürültüsü karışmıyor.

### Yeni durum

| Domain | Eski | Yeni |
|---|---|---|
| `engineering` | 0.5 | **0.7** |
| `tip` | 0.5 | **0.7** |
| `ai_tech` | 0.6 | 0.6 (değişmedi) |

### Gerekçe

0.7'de **recall kaybı ~%4–8** iken **`bos_donme_orani` %80–92'ye** çıkıyor. Yani çok
küçük bir "doğru makaleyi kaçırma" bedeli karşılığında, sistemin *bilmediğinde susma*
yeteneği sıfırdan neredeyse tama çıkıyor. Bir literatür asistanında bu takas açık
şekilde susma lehinedir: kaçırılan bir makale kullanıcının tekrar sormasıyla telafi
edilir, uydurulmuş bir cevap edilmez.

### İkinci doğrulama — kontaminasyon analizi

`kontaminasyon_analizi.py` (domain filtresi **yokken** top-10'un ne kadarının yanlış
domain'den geldiğini doğrudan sayar) kararı bağımsız olarak doğruladı:

| Soru tipi | `esik=0.5` kontaminasyon | `esik=0.7` kontaminasyon |
|---|---|---|
| lexical | %6.00 | **%0.12** |
| negative | %58.40 | **%0.00** |

Negatif sorularda %58 → %0: eşik yükseltmesinin asıl kazancı burada. Eski eşikte
"karşılığı olmayan" sorular korpusun yanlış köşesinden sonuç çekiyordu; 0.7'de bu
tamamen kesildi.

---

## 3. C-R1 — Transparency layer

Kullanıcının bir cevabın altına **"doğrula"** yazarak, cevabın gerçekten getirilen
bağlama dayanıp dayanmadığını sorgulayabilmesi (`chat/service.py` →
`sadakat_kontrolu`, `DOGRULA_KOMUTU`). Özellik kâğıt üzerinde vardı, canlıda
çalışmıyordu. İki ayrı bug bulundu:

**(a) Komut `/sor-stream`'e hiç taşınmamıştı.** Backend modülerleştirme (Faz F2)
sırasında "doğrula" akışı yalnızca `/sor` endpoint'inde kalmış, akışlı endpoint'e
kopyalanmamıştı. Frontend varsayılan olarak `/sor-stream` kullandığı için özellik
kullanıcı açısından *hiç yoktu*. Düzeltme `chat/router.py:206` civarında, akışın
**en başında** (mesaj kaydedilmeden önce) tetiklenecek şekilde yapıldı.

**(b) `icerik_ozeti` / `icerik` anahtar uyuşmazlığı.** `chat/router.py` bağlamı
toplarken tool çıktısından yanlış anahtarı okuyordu; sonuç olarak **`baglam_parcalari`
her zaman boş kalıyordu** ve "doğrula" ne sorulursa sorulsun "kaynak bulunamadı"
diyordu. Yani (a) düzeltilse bile özellik yine çalışmayacaktı. Düzeltme, iki anahtarı
da kabul eden bir fallback ile yapıldı (`chat/router.py:127`).

İkisi de düzeltildi ve **canlıda uçtan uca doğrulandı** — gerçek bir cevabın altına
"doğrula" yazıldığında sistem artık cevabı getirdiği bağlamla karşılaştırıp
kaynaklı/kaynaksız iddia ayrımını raporluyor.

---

## 4. C-R2 — Eval set genişlemesi

### 240 → 296 soru

| Küme | Önce | Sonra | Fark |
|---|---|---|---|
| `ai_tech` (`at_`) | 109 | 109 | — |
| `engineering` (`eng_`) | 40 | **90** | +50 dal bazlı |
| `tip` (`tip_`) | 91 | 91 | — |
| çapraz-domain (`cross_`) | 0 | **6** | +6 |
| **Toplam** | **240** | **296** | **+56** |

Tip dağılımı (296 soru): 120 lexical · 119 semantic · 32 multi_doc · 25 negative.
Üç set `golden_set.jsonl` içinde birleştirilmiş durumda.

### +50 dal bazlı soru

`engineering` domain'inin 5 alt dalından **10'ar** soru: `yazilim`,
`robotik_mekatronik`, `malzeme`, `elektrik_elektronik`, `bilgisayar_muhendisligi`.
Gerekçe: engineering artık tek bir arXiv kategorisi değil; dal bazlı filtrenin
(`MetadataFilter(key="dal")`) gerçekten ayırt edip etmediği ölçülemiyordu.
`soru_uret.py`'a `--dal` parametresi bunun için eklendi; ara çıktılar
`dal_*_taslak.jsonl` olarak duruyor.

### +6 çapraz-domain sorusu

`capraz_domain_uret.py` (yeni) **60 rastgele domain-çifti denemesi** üretti; her aday
için LLM ile alaka kontrolü yapıldı ve yalnızca gerçekten iki domain'i birden gerektiren
**6 tanesi** kabul edildi — **%10 kabul oranı**. Düşük oran beklenen bir sonuç:
rastgele iki domain'in kesişiminde anlamlı bir soru çoğu zaman yoktur. Bu kayıtlarda
`domain = null`, ayrıştırma `domain_cifti` alanı üzerinden yapılıyor.

### ID çakışması sorunu ve çözümü

Setler birleştirilirken üç dosyanın da `q001`, `q002`… şeklinde numaralandığı fark
edildi. Bu yalnızca kozmetik bir sorun değildi: `retriever_runner.py`'deki **eval embed
cache, soru ID'sini anahtar olarak kullanıyor** — yani `ai_tech`'in `q001`'i ile
`tip`'in `q001`'i aynı cache satırını paylaşıp birbirinin embedding'ini okuyacaktı ve
tüm ölçüm sessizce bozulacaktı.

Çözüm: **domain önekli ID şeması** — `at_`, `eng_`, `tip_`, `cross_`. Dal bazlı sorular
ikinci bir seviye taşıyor: `eng_{dal}_qNNN` (örn. `eng_robotik_q003`). `soru_uret.py`
artık ID'leri bu şemaya göre üretiyor.

---

## 5. Faithfulness ve answer relevancy (yeni ölçüm katmanı)

### Kurulum kararı

İki yeni script eklendi: `golden_eval/faithfulness_eval.py` (prompt'lar ve
değerlendirme fonksiyonları) ve `golden_eval/faithfulness_run.py` (CLI koşucu).

**Production'daki `sadakat_kontrolu`'na dokunulmadı.** Gerekçe: o fonksiyon kullanıcı
tarafından manuel tetiklenen, canlı davranışı olan bir yol; toplu değerlendirme ihtiyacı
için onu genelleştirmek çalışan bir özelliği bozma riski taşıyordu. Bunun yerine **ayrı
bir toplu/otomatik değerlendirme katmanı** kuruldu — aynı fikir, ayrı kod yolu.
`retriever_runner.retrieve_et`'e eklenen `metin_de_dondur` bayrağı, bu katmanın gerçek
chunk metnini alabilmesi içindir.

### Faithfulness sonuçları

| Küme | Sadık | Oran |
|---|---|---|
| `tip` | 86 / 86 | **%100** |
| `engineering` | 85 / 85 | **%100** |
| `ai_tech` | 30 / 30 | **%100** |
| çapraz-domain | 6 / 6 | **%100** |
| **Toplam** | **207 / 207** | **%100** |

**Test edilen hiçbir soruda halüsinasyon yok** — `kaynaksiz_iddia_var_mi` alanı hiçbir
kayıtta pozitif çıkmadı. (`tip` + `engineering` = 171 soru tek koşumda; `ai_tech`'in 30
sorusu daha erken bir koşumdan, `faithfulness_sonuclari.json`.)

### Answer relevancy sonuçları

| Küme | Ortalama (5 üzerinden) | Dağılım |
|---|---|---|
| `tip` | **4.81** | 79×5 · 2×4 · 3×3 · 2×1 |
| `engineering` | **4.61** | 73×5 · 3×4 · 3×3 · 6×1 |
| çapraz-domain | 2.17 | 1×5 · 1×4 · 4×1 |

### Düşük relevancy puanlarının yorumu

**Bunlar sistem hatası değil.** Düşük çıkan kayıtlar tek tek incelendiğinde iki
kategoriye ayrılıyor:

**(a) Chunk eşiğini kıl payı geçemeyen makaleler.** `tip_q004`, `tip_q017`, `eng_q018`,
`eng_q028` — sistem burada **doğru davrandı** ve "bilgi yok" dedi. Relevancy düşük çıktı
çünkü soru gerçekten yanıtsız kaldı; ölçülen şey cevabın kalitesizliği değil, cevabın
*yokluğu*. Bu, §2'deki eşik takasının beklenen ve kabul edilmiş maliyetidir.

**(b) Sorunun bir alt-detayının atlanması.** Kısmi kapsama: cevap doğru ve kaynaklı, ama
sorunun ikinci yarısına değinmiyor. **Kaynaksız iddia yok** — yani bu kayıtlar
faithfulness tarafında sorunsuz, yalnızca eksik.

Kısacası relevancy metriği burada bir *hata sayacı* değil, **kapsama sayacı** olarak
okunmalıdır.

### Çapraz-domain relevancy'nin düşüklüğü — metodolojik

2.17/5 puanı **production'ın gerçek gücünü ölçmüyor.** Sebep şu: `faithfulness_run.py`,
agent'ın sistem prompt'undaki **"çok-konulu sorguları ayrı ayrı ara"** kuralını (Faz C4,
`agent_olustur()` → `cekirdek_kurallar`) uygulamıyor — retriever'a **tek birleşik sorgu**
atıyor. Çapraz-domain soruları tam olarak bu kuralın var olma sebebidir; kuralın devre
dışı olduğu bir koşumda düşük çıkmaları beklenen sonuçtur.

Bu sayı **ayrı not düşülmüştür** ve genel relevancy ortalamasına karıştırılmamalıdır.
Gerçek ölçüm ancak agent tabanlı bir test yöntemiyle (gerçek `/sor-stream` çağrısı
simüle ederek) yapılabilir — bu iş **C-revize kapsamı dışına** bırakılmıştır.

---

## 6. C-R3 — HyDE A/B testi ve neden terk edildiği

**Hipotez:** HyDE (soruya karşılık önce hipotetik bir *cevap* üretip onun embedding'iyle
arama yapmak) retrieval kalitesini artırır — özellikle soru dili ile doküman dilinin
ayrıştığı semantic sorularda.

Uygulama `retriever_runner.py`'a izole edildi (`_hyde_hipotetik_cevap_uret`,
`retrieve_et(hyde=...)`, `run_eval.py --hyde`). Embed cache anahtarı `{soru_id}:hyde`
olarak ayrıldı ki HyDE'li ve HyDE'siz koşumlar birbirinin cache'ini kirletmesin.
**Production koduna hiç dokunulmadı** — HyDE yalnızca eval yolunda mevcut.

### Test 1 — izole `ai_tech` (109 soru)

**Her metrikte kötüleşme:**

| Metrik | Δ |
|---|---|
| MRR | **−0.035** |
| recall@5 | **−0.053** |
| recall@5 (yalnız `semantic` alt-kategori) | **−0.103** |

Semantic alt-kategorideki −0.103, hipotezin en güçlü olması beklenen yerde en sert
kötüleşmeyi göstermesi bakımından özellikle belirleyiciydi.

### Test 2 — tüm set (296 soru, güncel eşiklerle)

Net etki **istatistiksel gürültü seviyesinde**:

| Metrik | Δ |
|---|---|
| MRR | +0.0011 |
| recall@5 | −0.0067 |

Kırılım: `lexical`'de hafif iyileşme, `semantic`'te hafif kötüleşme — **birbirini
götürüyor.**

### Karar: HyDE entegre edilmedi

Üç gerekçe:

1. `ai_tech`'te **kanıtlanmış olumsuz etki** var (Test 1).
2. Genelde **net kazanç yok** (Test 2 — iki alt-kategori birbirini nötrleyip sıfıra
   yakınsıyor).
3. Karşılığında **her sorguda ek bir LLM çağrısı** maliyeti ve gecikmesi var. Ölçülebilir
   fayda getirmeyen bir yola kalıcı gider ve gecikme eklemenin gerekçesi yok.

Kod eval tarafında duruyor; kota/model/korpus koşulları değişirse tekrar ölçülebilir.

---

## 7. C-R4 (citation-level grounding) ve C-R5 (chunk / embedding re-tuning)

> 🔄 **Devam ediyor.** Bu bölüm çalışma tamamlandığında doldurulacaktır.

- **C-R4 — Citation-level grounding:** cevap içindeki her iddianın hangi chunk'a
  dayandığının cümle/iddia seviyesinde işaretlenmesi.
- **C-R5 — Chunk / embedding re-tuning:** chunk boyutu / örtüşme ve embedding
  konfigürasyonunun mevcut karma korpusta (news 1024 / full_paper 2048) yeniden
  ölçülmesi.

Bu iki maddeye başlanmadan önceki referans noktası —
`golden_eval/baselines/2026-08-30_esik-07-296-set_baseline.json` (296 soru, domain-özel
eşikler, hibrit/rerank otomatik):

| Metrik | Değer |
|---|---|
| MRR | 0.9121 |
| recall@5 | 0.9440 |
| precision@5 | 0.6449 |
| nDCG@5 | 0.9093 |
| recall@10 | 0.9533 |
| `bos_donme_orani` | 0.88 |

---

## 8. Yapılan kod değişiklikleri

C-revize kapsamında dokunulan dosyalar:

### Konfigürasyon

| Dosya | Değişiklik |
|---|---|
| `domains.yml` (Databricks Volume) | `esik`: `engineering` ve `tip` için **0.5 → 0.7** |

> ⚠️ Repodaki referans dosya `rag_webapp/backend/domain_example.yml` hâlâ
> `engineering: esik: 0.5` gösteriyor ve `tip` domain'ini hiç içermiyor. Gerçek config
> Volume'de olduğu için bu bir çalışma hatası değil, ama örnek dosya artık production
> ile tutarsız — güncellenmesi ayrı bir iş olarak duruyor.

### Retrieval

| Dosya | Değişiklik |
|---|---|
| `chat/retrieval.py` | `RERANK_ESIK` modül seviyesine taşındı (`retrieval.py:37`); `node.score` raporlama düzeltmesi; logging |

### `golden_eval/`

| Dosya | Değişiklik |
|---|---|
| `retriever_runner.py` | `dal` parametresi (metadata filtresi); `hyde` parametresi + `_hyde_hipotetik_cevap_uret`; **`esik=None` sentinel** — eşik verilmezse domain-özel değer `domains.yml`'den otomatik çözümlenir; `metin_de_dondur` (faithfulness katmanı gerçek chunk metnini alsın diye) |
| `run_eval.py` | `--hyde` bayrağı; `--esik` varsayılanı `None` (domain-özel otomatik çözümleme) |
| `esik_sweep.py` | `--domain` filtresi (domain başına ayrı sweep) |
| `kontaminasyon_analizi.py` | Hardcoded `"engineering"` yerine dinamik domain listesi; domain bazlı sızıntı raporu |
| `soru_uret.py` | `--dal` parametresi; domain önekli ID üretimi |
| `capraz_domain_uret.py` | **YENİ** — domain çifti üretimi + LLM alaka kontrolü |
| `faithfulness_eval.py` | **YENİ** — cevap üretimi, sadakat ve relevancy değerlendirme prompt'ları/fonksiyonları |
| `faithfulness_run.py` | **YENİ** — toplu koşucu CLI (`--domain`, `--n`, `--top-k`, `--cikti`) |
| `tekil_sorgu_incele.py` | **YENİ** — tek bir sorgunun / ID kümesinin retrieval çıktısını inceleme aracı |

### Loglama

| Dosya | Değişiklik |
|---|---|
| `core/logging_config.py` | **YENİ** — merkezî logging konfigürasyonu |
| `core/`, `chat/`, `documents/`, `images/` altındaki modüller | `print()` → `logging` geçişi |

### API

| Dosya | Değişiklik |
|---|---|
| `chat/router.py` | `icerik_ozeti` / `icerik` anahtar düzeltmesi (`:127`); `/sor-stream`'e "doğrula" akışı eklendi (`:206`) — bkz. §3 |

### Çalışma ortamı

| Dosya | Değişiklik |
|---|---|
| `rag_webapp/backend/Dockerfile` | `TORCH_VARIANT` build arg (`cpu` varsayılan, `cuda` ile override) |
| `airflow-docker/docker-compose.yaml` | `rag-backend` için `TORCH_VARIANT: cuda` + nvidia GPU rezervasyonu — yerel geliştirmede cross-encoder'ı GPU'da koşturmak için |

---

## 9. Bilinen artıklar

- **`golden_eval/faithfulness_cross_domain.json` bozuk.** Dosyanın sonuna, geçerli
  6 kayıtlık JSON dizisinden sonra, ~28 KB'lık bir terminal traceback'i yapışmış;
  `json.load` ile okunamıyor (`Extra data: line 63`). İçerikteki 6 kayıt sağlam,
  yalnızca sondaki artık metnin temizlenmesi gerekiyor.
- Bu traceback'in kendisi bir kod hatası değil, **yanlış yol** kullanımıydı:
  `--karsilastir eval/baselines/...` verilmiş; doğru yol
  `golden_eval/baselines/2026-08-30_esik-07-296-set_baseline.json`. Dosya yerinde duruyor.
- `run_eval.py`'da **`--domain` bayrağı yok** (`--domain-filtresiz` var, o farklı bir
  şey). Domain bazlı koşum şu an `--golden-set` ile ayrı dosya vererek ya da
  `esik_sweep.py --domain` üzerinden yapılıyor. C-R4/C-R5 ölçümlerinde tek set üzerinden
  domain kırılımı isteniyorsa bu bayrak eklenmeli.
