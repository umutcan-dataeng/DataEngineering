![alt text](image.png)
![alt text](image-1.png)
![alt text](image-2.png)
![alt text](image-3.png)
![alt text](image-4.png)
# Continue — Nerede Kaldım?

_Son güncelleme: 2026-08-10 · Branch: `umutcanokumus-patch-1`_

Bu dosya, bir sonraki oturumun "nerede kaldık" diye sıfırdan sormasına gerek kalmadan
devam edebilmesi için tutulan el notudur. Teknik detay değil, **karar ve sıra** notudur;
kod okumanın yerini tutmaz. Kod ile bu dosya çelişirse **kod kazanır**.

---

## Proje nedir, nereye gidiyor

**Bir cümle:** Makaleler bir kaynak listesine göre toplanır, dbt ile modellenir, Gemini ile
embed edilip pgvector'a yazılır ve tool-calling yapan bir agent üzerinden Türkçe sorulabilir.

**Nihai hedef:** Bunu tek bir domain'e (AI & Teknoloji haberleri) bağlı bir uygulama olmaktan
çıkarıp **config-driven, çok-domain'li bir literatür/haber araştırma asistanına** dönüştürmek —
farklı meslekler için (mühendislik, tıp, hukuk vb.) aynı altyapının, ingestion'dan prompt'a
kadar konfigürasyonla yeniden kullanılabilmesi.

Sistemin bugünkü genellik seviyesinin kod referanslı analizi: **`KONFIGURASYON-ANALIZI.md`**.

---

## Tamamlanan roadmap maddeleri (1–7)

| # | Madde | Kısaca ne yapıldı |
|---|---|---|
| 1 | **Arayüz** | Sidebar'lı sohbet arayüzü, kalıcı sohbet geçmişi, SSE ile token token akış, kaynak linkleri, araç rozetleri |
| 2 | **Admin paneli** | Şifreli giriş + 24 saatlik bearer token, 6 sekme (General / Account / Usage / Cache / Domains / Feedback), `domains.yml`'i Databricks Volume üzerinde düzenleme |
| 3 | **Geri bildirim** | Mesaj bazlı 👍/👎 + opsiyonel yorum, admin panelinde beğenmeme eşiği uyarısı ve **araç bazlı** beğenmeme oranı |
| 4 | **Testability** | `rag_webapp/backend/tests/` altında pytest ile 47 test; Gemini/Databricks/pgvector SDK'larına çıkmadan çalışan fixture'lar (`conftest.py`) |
| 5 | **Usability** | Klavye kısayolları, mesaj düzenleme (mesaj + sonrasını silip yeniden gönderme), sohbet listesinde arama, erişilebilirlik (ARIA, odak hapsi, `role="status"` duyuruları), tema |
| 6 | **Portability** | `config.py` ile tüm ortam değişkenlerinin merkezileştirilmesi, `.env.example` şablonları, `setup.sh` / `setup.ps1`, açılışta otomatik şema migrasyonu (`SEMA_SQL` + `migrasyonlari_calistir`) |
| 7 | **Reliability** | Healthcheck'ler + `service_healthy` bağımlılıkları, CORS kısıtlaması, XSS için DOMPurify, `contextvars` ile eşzamanlı kullanıcı izolasyonu, `MetadataFilters`'ın retriever'a itilmesi, `daily_article_counts`'un tablo olarak materialize edilmesi |

Detaylar README'de; burada tekrar edilmiyor.

---

## Şu an üzerinde çalışılan: madde 8 — domain / kaynak genişletme

Amaç: ikinci ve üçüncü domain'i eklemek, ama **önce ölçebilir hale gelmek ve sözleşmeyi
genelleştirmek**. Konuşulan mimari karar, dört aşamalı bir sıra:

### Aşama 0 — Ölçüm altyapısı (golden eval set)

Hiçbir şey değiştirilmeden önce "iyileşti mi kötüleşti mi" sorusunu cevaplayabilecek bir
zemin kurulur: elle etiketlenmiş soru→beklenen-kaynak çiftlerinden oluşan bir golden set ve
bunu koşturan bir script. Gerekçe: aşağıdaki her adım (chunking değişikliği, hybrid search,
yeni domain'in korpusa karışması) retrieval kalitesini sessizce bozabilir; ölçüm olmadan
regresyon fark edilmez.

**Şu an sistemde hiçbir retrieval kalite metriği yok** — tek sinyal, kullanıcının 👍/👎
geri bildirimi (`geri_bildirim_listesi`, `arac_bazli_begenmeme_orani`).

### Aşama 1 — Kaynak sözleşmesinin genelleştirilmesi

- **`domains.yml`'a `type` alanı**: `rss_scrape` | `arxiv_api` | `pubmed_api`. Toplama mantığı
  kaynak türüne göre dallanacak. Bugün böyle bir dallanma **hiçbir yerde yok** (ne repoda ne de
  şema seviyesinde) — bkz. `KONFIGURASYON-ANALIZI.md` §1.
- **`raw_articles`'a JSONB metadata sütunu**: DOI, yazarlar, dergi, atıf sayısı, arXiv kategorisi
  gibi kaynağa özgü alanlar için. Bugünkü şema tamamen haber-odaklı (title/link/published_ts/
  summary_clean/full_text) — bkz. §2.
- **Kaynak türüne göre chunking stratejisi**: bugün tek bir `SentenceSplitter(1024, 200)` var,
  tüm içerik aynı şekilde bölünüyor — bkz. §3.

### Aşama 2 — İkinci domain: arXiv (mühendislik)

Aşama 1'in sözleşmesi ilk kez gerçek bir API tabanlı kaynakla (arXiv Atom API) sınanır.
Mühendislik seçilmesinin sebebi: akademik metadata gerektirir ama tıbbın kanıt/atıf
sorumluluğunu taşımaz.

### Aşama 3 — RAG kalitesi

Hybrid search (BM25 + vektör) + reranking. `MetadataFilters` altyapısı **zaten var**
(`makale_ara`, `tools.py`) — bu adım onun üstüne gelir, sıfırdan kurulum değil.
Aşama 0'daki golden set bu adımın kazanç ölçüsüdür.

### Aşama 4 — En son: PubMed / tıp domain'i

Bilinçli olarak sona bırakıldı: kanıt hiyerarşisi (RCT / meta-analiz / vaka raporu ayrımı),
atıf zorunluluğu ve yanlış cevabın maliyeti bu domain'i diğerlerinden riskli kılıyor.
Altyapı önce mühendislikte prova edilecek.

---

## Henüz karara bağlanmamış açık sorular

Bunlar kod okunurken fark edilen, madde 8'i doğrudan etkileyen ve **henüz kararı verilmemiş**
konular:

1. **`domains.yml`'ın şeması hiçbir yerde tanımlı değil.** Dosya yalnızca Databricks Volume'de
   duruyor (`config.DOMAINS_YML_YOLU`), repoda kopyası yok. Backend onu ham metin olarak okuyup
   yazıyor ve kaydetmeden önce sadece **YAML sözdizimini** doğruluyor (`tools.domains_yaml_kaydet`
   → `yaml.safe_load`). Yani yanlış alan adı, eksik zorunlu alan veya geçersiz `type` değeri
   sessizce kaydedilir. `type` alanı eklenecekse: şema versiyonlanacak mı, repoda örnek bir
   `domains.example.yml` tutulacak mı, doğrulama backend'de mi Databricks job'ında mı yapılacak?
2. **Ingestion kodu version control dışında.** Pipeline'ın ilk adımı sabit bir job id'ye
   (`DatabricksRunNowOperator(job_id=998396375289778)`). Kaynak türü dallanması fiilen orada
   yazılacak; repoda hiç görünmeyecek. Bu iş repoya çekilecek mi, yoksa Databricks'te mi kalacak?
3. **Retrieval eşiği karma korpusta ne anlama gelecek?** `EŞİK_DEĞERİ = 0.5` tek ve global
   (`main.py`). Haber özetleri ile akademik abstract'ların skor dağılımları aynı olmayacak;
   eşik domain başına mı tanımlanacak, yoksa normalize mi edilecek?
4. **Agent domain'i bilmiyor.** Sistem prompt'u sabit ("Sen bir makale araştırma asistanısın"),
   tool açıklamalarındaki örnek kaynak değerleri hardcoded (`'techcrunch_ai'`, `'arstechnica_ai'`).
   Yeni domain eklendiğinde agent bu değerleri tahmin edemez. Çözüm domain seçimi mi (kullanıcı
   seçer), otomatik yönlendirme mi (agent karar verir), yoksa mevcut kaynak listesinin runtime'da
   DB'den prompt'a enjekte edilmesi mi?
5. **Frontend'de domain kavramı yok.** Başlık ve rozet sabit ("Makale Araştırma Asistanı",
   "AI & Teknoloji"). Çok-domain'e geçişte tek bir asistan mı olacak, domain başına ayrı bir
   giriş mi?
6. **Kullanıcı kavramı hâlâ yok.** `/sohbetler` ve `/sohbet/{id}` auth'suz, tek bir global sohbet
   havuzu var. Çok-domain öncesinde mi sonrasında mı ele alınacak?

---

## Roadmap'te bekleyenler

| # | Madde | Not |
|---|---|---|
| 9 | **Backfill** | Geriye dönük makale toplama / yeniden embed etme |
| 10 | **VPS / deployment** | Canlıya alma, domain, HTTPS, `ALLOWED_ORIGINS` |

**Bunlara madde 8 bitmeden dokunulmayacak.** Sebep: her ikisi de kaynak sözleşmesine ve
şemaya bağımlı; madde 8 şemayı değiştireceği için önce yapılan backfill boşa gider,
önce yapılan deployment ise migration yükü yaratır.

---

## Açık kalan borç (madde 8'i bloke etmiyor, ama duruyor)

Uzun hâli `BULGULAR.md`'de. Hâlâ kapanmamış olanlar:

- **`airflow-docker/config/airflow.cfg` hâlâ git'te takip ediliyor** ve `HEAD`'de gerçek
  `fernet_key` + `secret_key` duruyor (satır 202 ve 1395 — doğrulandı). `.gitignore`'a girmemiş.
  Bu, metadata DB'deki tüm Connection/Variable şifrelerinin anahtarıdır → **rotate + untrack**.
- `Yeni Text Document.txt` `.gitignore`'da ama diskte duruyor; içinde açık Databricks token ve
  Gemini API key var. Ölü kod (eski `generate_embeddings_pipeline` DAG'i) — rotasyondan sonra silinebilir.
- Airflow DAG'leri `config.py`'nin kapsamı dışında: Databricks host/http_path, pgvector şifresi
  ve Gemini model adı (`gemini-flash-latest`) hâlâ DAG içinde hardcoded — backend'deki
  merkezileştirme oraya uygulanmadı.
- `requirements.txt`'te `psycopg2-binary` yok; `tools.py` doğrudan import ediyor (transitive geliyor).
- `dbt_project.yml` hâlâ `name: olist_analytics` ve var olmayan `staging` / `marts` klasörlerine
  config veriyor.
- `daily_article_counts` için dbt testi yok.
- `weekly_report_dag.py`'de `on_failure_callback` yok; e-posta adresleri iki DAG'de de hardcoded.
- `tools.py` içindeki fonksiyon-içi `from main import index` (dairesel import). Çalışıyor ama kırılgan;
  madde 8'de index/retriever katmanı ayrı bir modüle alınırsa bu da temizlenir.
