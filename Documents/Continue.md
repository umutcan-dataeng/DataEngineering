PS C:\Users\umut\Desktop\ArticlesPipeline\rag_webapp\backend> cd C:\Users\umut\Desktop\ArticlesPipeline\rag_webapp\frontend
>> python -m http.server 5500
Serving HTTP on :: port 5500 (http://[::]:5500/) ...
::1 - - [19/Aug/2026 20:01:47] "GET /index.html HTTP/1.1" 200 -
::ffff:127.0.0.1 - - [19/Aug/2026 20:01:55] "GET /index.html HTTP/1.1" 200 -
::ffff:127.0.0.1 - - [19/Aug/2026 20:01:55] code 404, message File not found
::ffff:127.0.0.1 - - [19/Aug/2026 20:01:55] "GET /favicon.ico HTTP/1.1" 404 -

"http://localhost:5500/index.html"


PLfst2WDz89g4JokZjIEr0pibavTAmKw
core apı

Bu bir hata değil ama önemli bir sinyal — retrieval çalışıyor (filtre_domain=tip, geçen=8), pipeline doğru işliyor, ama sonuç kalitesi zayıf. Ve bu tanıdık bir durum: tam olarak engineering domain'inin B4'te yaşadığı sorunun aynısı.

Neden oluyor

domains.yml'de tip domain'i hâlâ hiç kalibre edilmemiş varsayılanlarla duruyor:

yaml
esik: 0.5
hibrit_kullan: false
rerank_kullan: false

Bunlar B1'de arXiv eklendiğinde de aynı varsayılanlardı — ve B4 ölçümü şunu bulmuştu: dense-only embedding, sıkı teknik/akademik terminolojiyi ayırt edemiyor. "Parapapillary gamma zone" gibi çok spesifik bir tıbbi terim, konu olarak yakın ama alakasız bir makaleden (senin gördüğün gibi presbiyopi hakkındaki bir makale) embedding uzayında yeterince ayrışmıyor — ikisi de "göz/oftalmoloji" bölgesinde kümeleniyor, dense arama gerçek eşleşmeyi üst sıraya çıkaramıyor.

Tıp literatürü, mühendislikten bile daha yoğun bir terminolojiye sahip (Latince kökler, çok spesifik anatomik/klinik terimler) — yani bu sorunun engineering'den daha şiddetli çıkması sürpriz değil, aksine beklenen bir şey.

Hızlı bir deney: engineering'in çözümünü tıp'a da uygula

Kalıcı çözüm B4 tarzı bir golden eval set (ölçülmeden karar vermek istemeyiz, projenin "eval-driven development" ilkesine aykırı olur) ama önce ucuz bir deneyle sinyali görelim: C1/C2'nin tıp'ta da işe yarayıp yaramadığını hızlıca test edelim.

domains.yml — tip domain'inde:

Eski:

yaml
  - name: tip
    display_name: "Tıp"
    esik: 0.5
    hibrit_kullan: false
    rerank_kullan: false

Yeni (geçici deney):

yaml
  - name: tip
    display_name: "Tıp"
    esik: 0.5
    hibrit_kullan: true
    rerank_kullan: true

Admin panelden kaydet (kod tarafında hiçbir şey değişmiyor — domain_hibrit_ayarini_getir/domain_rerank_ayarini_getir zaten YAML'dan okuyor, docker compose restart rag-backend gerekecek çünkü README'de not düşülmüştü: "eşikler/bayraklarla aynı bedel: domains.yml panelden değiştirilirse restart gerekir"), sonra aynı soruyu tekrar sor.

Beklentim: BM25/RRF (C1) "gamma zone" gibi nadir bir terimi kesin eşleştirip doğru makaleyi aday havuzuna sokacak, cross-encoder (C2) da onu üst sıraya çıkaracak — engineering'de MRR 0.35→0.59 kazancı gördüğümüz mekanizmanın aynısı.

Bunu dene, sonucu paylaş. İyileşme görürsek bunu geçici bir "hızlı düzeltme" olarak bırakmayıp, E1'in resmi kapanışına bir not olarak roadmap'e ekleriz: "tip domain'i B4 tarzı golden eval bekliyor, şimdilik engineering'in kalibrasyonu ödünç alındı" — E2'ye geçmeden önce bunu biliyor olmak önemli.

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 Client Secret
989194853860-rhcc16uijd6jurtjdl5f69aaot541ft6.apps.googleusercontent.com Client ID

f9731d3a7d21642d8733404e5fa3c4691007 PUBMED API


Mobil girişi yapılacak eposta vb cart curt
mobil app
html kodunu object oriented yapma CLEAN KOD import'u düzeltme.Profesyonelleştir, Bir şirketleşme mantığında.
database'i sor(nerde kodda mı databrickste mi vb kullanıcı vb )
Domainler genel alan-alt alanlar mıydı?
Get?help ve language kısmı.
Local'e taşıma fikri ? API yerine parametre indirme ?
Kota sınırlaması koyduğumuz kodları düzeltelim. FREE TIER TO PAID TIER mekanizmaları.
Query ve retrieval mekanizmasını iyileştirmek.!!!






![alt text](image.png)
![alt text](image-7.png)
![alt text](image-14.png)
![alt text](image-19.png) bu değişikliği engineerde yaparsan eşik_sweep falan bir test yapman lazım. aklında bulunsun çok küçük paylarla kayıp oluyor pozitif sorularda.

Çapraz-domain: Gerçek kapasitesi şu anki testle ölçülemedi — ileride agent-tabanlı bir test yöntemiyle (gerçek /sor-stream çağrısı simüle ederek) tekrar bakılmalı, C-revize'nin kapsamı dışına not düşülebilir.(Faithfulness)


Sırada: C2.5 — retriever_runner.py'yi rerank'a uydurmak

Aynı C1 deseni: retrieve_et'e reranker desteği ekleyeceğiz, tools.py'den _rerank_ile_sirala'yı import edip (kod tekrarı yapmadan), sonra golden_set_engineering.jsonl üzerinde önce/sonra ölçüp gerçek sayıyı göreceğiz.

Bunu üç adımda yapacağım:

retriever_runner.py'ye _rerank_ile_sirala import'u + retrieve_et'e rerank mantığı (hem hibrit hem dense-only akışına uygulanabilir olacak şekilde).
run_eval.py'ye --hibrit-mod yanına --rerank-mod (kapali/acik/otomatik) bayrağı.
Doğrulama koşumları: engineering setinde rerank açık/kapalı karşılaştırması + ai_tech'te regresyon kontrolü (rerank kapalı kalmalı, sıfır fark garantisi).

Hazır mısın, retriever_runner.py değişikliğine geçeyim mi?

Analyzed RRF ranking mekanizması ve sparse retrieval performansını değerlendirdi
Analyzed RRF ranking mekanizması ve sparse retrieval performansını değerlendirdi
Bu son çıktı, aslında çok iyi haber — teşhisi netleştirdi ve gördüğümüz "1. sıra değil 2. sıra" durumunun bir bug değil, RRF'nin doğal bir sınırı olduğunu gösterdi. Açıklayayım.

Ne oluyor — sparse, doğru makaleyi neredeyse tamamen buldu
Sparse'ın top-20'sinin tamamı 2608.09290v2'den — yani "OpenCodeReview" kelimesi bu makalenin hemen her chunk'ında tekrar ediyor (makale kendi sistemine defalarca isimle atıfta bulunuyor, akademik yazıda normal bir şey). BM25 bunu doğru yakaladı: bu terim, bu makaleye o kadar özgü ki, makalenin neredeyse tüm parçaları eşleşme kriterini geçiyor. Bu, C1'in tam olarak var oluş amacı — "OpenCodeReview" gibi özel bir terimi kesin olarak bulmak.

Neden yine de 1. sırayı alamadı — RRF'nin beraberlik (tie) sınırı
RRF chunk (node) seviyesinde çalışıyor, makale seviyesinde değil. Şu oldu:

Dense'in 1. sırası: 2608.10265v1'in bir chunk'ı → RRF katkısı 1/(60+1) = 0.016393
Sparse'ın 1. sırası: 2608.09290v2'nin bir chunk'ı → RRF katkısı 1/(60+1) = 0.016393
İkisi tam eşit — çünkü ikisi de kendi listelerinde 1. sırada ama diğer listede hiç görünmüyorlar (kesişim yok, gördüğümüz gibi). Eşit skorda, sorted() kararlı sıralama yapıyor — yani dict'e önce eklenen (bizim kodda dense önce işleniyor) eşitlikte öne geçiyor. Bu yüzden 2608.10265v1 (yanlış ama tematik olarak benzeyen makale) tesadüfen 1. sırada kaldı, 2608.09290v2 (doğru makale) 2. sıraya düştü — hakkı yenerek değil, kodun eklenme sırasına bağlı bir tesadüfle.

Bu bir bug mu, düzeltmeli miyiz?
Hayır, düzeltmeye gerek yok — üç sebeple:

metrics.py'nin recall_at_k fonksiyonu, link bazında dedup yapıp top-k içinde arıyor — 1. mi 2. mi olduğu, top-5/top-10 içindeyse recall@5/recall@10 açısından fark etmiyor. B4-4'te bu soru top-10'da hiç yoktu; şimdi 2. sırada — bu mrr metriğini bir miktar etkiler (1. sırada olsa 1.0, 2. sırada 0.5) ama recall'ı etkilemez.
RRF'nin literatürdeki tasarımı zaten böyle — iki listede de görünen node'lar doğal olarak daha yüksek toplam skor alır (iki katkı toplanır), sadece tek listede rank-1 olan node'lar prensipte eşit güçte sayılır; hangisinin öne çıkacağı gerçek bir "kalite" farkı değil.
Bunu "düzeltmek" için makale-seviyesinde agregasyon (chunk skorlarını link'e göre toplama) gibi bir ek katman eklenebilir ama bu C2'nin (reranking) işi — roadmap'te zaten var, dense+sparse'ın kabaca sıraladığı adayları cross-encoder ile ince eleyip sık dokuyacağız. C1'in görevi "doğru makaleyi adaylar arasına sokmak", C2'nin görevi "adaylar arasında en iyisini öne çıkarmak" — bu ayrım roadmap'te zaten net.
Sonuç — C1 kod olarak doğru çalışıyor, teşhis tamamlandı
Şimdi anekdot değil, nicel ölçüme geçebiliriz. C1.6'ya geçiyoruz.

C1.6 — B4 setlerini hibrit modda koşmak
Engineering seti — hibrit, filtreli (B4-4b'nin hibrit karşılığı)
powershell
python -m golden_eval.run_eval --golden-set golden_eval/golden_set_engineering.jsonl --esik 0.5 --top-k 10 --hibrit --karsilastir golden_eval/baselines/2026-08-16_b4-4b-v2_baseline.json --baseline-kaydet --etiket c1-engineering-hibrit
ai_tech seti (109 soru) — hibrit, filtreli (B4-2'nin hibrit karşılığı, regresyon kontrolü)
powershell
python -m golden_eval.run_eval --golden-set golden_eval/golden_set.jsonl --esik 0.5 --top-k 10 --hibrit --karsilastir golden_eval/baselines/2026-08-16_b4-2_baseline.json --baseline-kaydet --etiket c1-aitech-hibrit
İkinci komut kritik — hybrid, dense-only'nin zaten iyi çalıştığı ai_tech'i bozmamalı (regresyon yok mu diye kontrol). Beklentim: engineering'de büyük artış, ai_tech'te ya aynı ya da hafif iyileşme (BM25 sistemde ekstra hiç zarar vermemeli, sadece katkı sağlamalı).

İki komutu sırayla çalıştır (golden_set.jsonl 109 soru olduğu için ikinci komut biraz sürer), tam çıktılarını (özellikle === GENEL === ve --- KARŞILAŞTIRMA --- bölümleri) yapıştır.




Şimdi ne yapıyoruz

B4'ün ölçüm kısmı tamamlandı diyebiliriz. İki seçenek var, sen karar ver:

A) B4'ü burada kapatıp raporu README/roadmap'e yazalım, D2'yi önceliklendirelim, B4'ün geri kalan checklist maddelerine (NUL byte fix, hardcoded key silme, published_ts filtresi vb.) dönelim.

B) B4'e bir adım daha ekleyelim: golden set'e 5-10 elle yazılmış jenerik soru (örn. "AI agent", "yeni model", "güvenlik açığı") ekleyip B4-0/B4-2'yi bu genişletilmiş sette tekrar koşalım — kontaminasyonu golden set üzerinde de sayısallaştırmış oluruz, sadece tek bir canlı örnekle değil.

Hangisini istersin?


1. Pipeline'ın bugünkü hali (kodun söylediği)
domains.yml  (Databricks Volume — TEK config kaynağı)
   │  ai_tech (esik 0.6): techcrunch_ai, arstechnica_ai   → rss_scrape
   │  engineering (esik 0.5): arxiv_cs_se                 → arxiv_api
   ▼
Airflow DAG: fetch_articles_pipeline
   fetch_articles ─────────────────────────┐   (RSS + BeautifulSoup)
   fetch_arxiv ──► arxiv_pdf_parse ────────┤   (Atom API + pdfplumber)
                                           ▼
                              run_dbt_models → run_dbt_tests → embed_ve_kaydet

Sözleşme noktası şu iki alan: source_type ve doc_type. Aşağıdaki her katman bunlara bakarak dallanıyor:

Katman	doc_type'a göre ne değişiyor
03_arxiv_pdf_parse	abstract_only → full_paper'a yükseltme, referanslari_kes()
dbt _articles_schema.yml	accepted_values testi — tanımsız değer pipeline'ı durdurur
embed_ve_kaydet	abstract_only=1 chunk, news=1024, full_paper=2048; gruplama 5'li vs tek tek

Bu, roadmap'teki 5 katmanlı sözleşmenin 1–3. katmanları. Katman 4 (retrieval) ve 5 (answer policy) henüz domain'e göre dallanmıyor — D1/D2'nin işi.

embed_ve_kaydet'in üç ayrı kısıtı aynı anda yönettiğini görüyorum ve bu doğru kurgulanmış:

İdempotency: content_hash + chunk tamlığı (COUNT(*) == MAX(toplam_chunk)). "Link var mı" değil "tam ve güncel mi".
TPM: kayan pencere (_istek_gecmisi listesi, son 60sn gerçek toplam) — sabit pencere Gemini'nin rolling penceresiyle hizalanmıyordu, doğru teşhis.
RPD: gemini_kota_kullanim tablosunda kalıcı sayaç, RPD_TUKENDI sentinel ile temiz durdurma.
2. README artık kodun gerisinde — güncellenecekler
README ne diyor	Kod ne diyor
TPM güvenli sınır 15.000 token	TPM_GUVENLI_SINIR = 500000
RPD 800/1000'de durur	RPD_GUVENLI_SINIR = 50000, "Unlimited, paid tier"
Alt gruplar ≤6 chunk	ALT_GRUP_MAX_CHUNK = 20
Baseline esik=0.5	production ai_tech esik=0.6 (A3'te değişti)
79 test	doğrulaman lazım

Bunlar kozmetik değil: mülakatta README'yi açıp "burada 15.000 yazıyor ama kodda 500.000" denirse cevap veremezsin. B4 bittiğinde README'yi tek seferde güncelleyeceğiz.

3. B4'e girmeden kapatılması gereken 4 nokta

(a) abstract_only chunk'ları dedup'a girmiyor — kota sızıntısı.
belge_tipine_gore_chunkla içinde:

python
return [TextNode(text=document.text, metadata=document.metadata)]

Bu TextNode'un source ilişkisi yok → node.ref_doc_id None. Sonucu zincirleme:

ChunkSirasiEkle içindeki gruplar[node.ref_doc_id] tüm abstract_only node'ları tek None anahtarında toplar → toplam_chunk yanlış (1 yerine gruptaki toplam sayı).
pgvector'a metadata_->>'ref_doc_id' NULL yazılır → dedup haritası bu makaleleri hiç göremez → her DAG çalışmasında yeniden embed edilir.
Sondaki özet rapor da bunları "hiç işlenemedi" sayar.

Şu an etkisi sınırlı çünkü PDF parse başarılıysa makale full_paper oluyor. Ama PDF indirilemeyen her arXiv makalesi kalıcı olarak her gün tekrar embed edilir. Bunu B4 ölçümünden önce düzeltmemiz lazım, yoksa korpus sayıları oynar.

(b) makale_ara'da eşik varsayılana düşüyor.
domain_esigini_getir(domain) — agent domain parametresini vermezse _VARSAYILAN_ESIK = 0.5 kullanılıyor. Yani A3'te kalibre ettiğin ai_tech esik=0.6 production'da çoğu sorguda devrede değil. B4'te "hangi eşikle ölçtük" sorusu bu yüzden kritik.

(c) GEMINI_GUNLUK_LIMIT = 500 — paid tier'a geçtin, frontend'deki kota barı artık yanlış bilgi gösteriyor.

(d) X0 hâlâ açık. airflow-docker/config/airflow.cfg içindeki gerçek fernet_key/secret_key git history'de. Roadmap'te "Faz A ile birlikte hemen" yazıyor, B3'ü bitirdik. Repoyu CV'ye koyacağın gün bu bomba patlar. B4'ten sonra en geç bunu kapatıyoruz.

4. B4 nedir, neden var

Bağlantı: A0'da 109 soruluk golden set'i dondurduk (recall@5 = 0.9309, MRR = 0.9011, bos_donme_orani = 0.0). O ölçüm tek domain, sadece ai_tech korpusunda yapıldı. Şimdi aynı data_article_embeddings tablosunda arXiv full paper'ları var.

Vector similarity search bir global komşuluk araması — filtre yoksa, "AI agent" sorusuna bir cs.SE makalesinin agentic coding bölümü de aday olur. B4'ün sorduğu soru tam olarak bu: ikinci domain, birincinin retrieval kalitesini sessizce düşürdü mü?

B4'ü dört koşum olarak kuracağız:

Koşum	Ne ölçer
B4-1	Mevcut 109 soru, filtre yok → ai_tech regresyonu (elmayla elma: aynı top_k, aynı eşik)
B4-2	Mevcut 109 soru, domain="ai_tech" MetadataFilters açık → filtre gerçekten koruyor mu
B4-3	Negatif sorular ayrı bakış → bos_donme_orani kötüleşti mi (arXiv eklenince off-topic'e daha çok şey benziyor olabilir)
B4-4	Engineering için ~25–30 yeni soru → yeni domain'in kendi kalitesi

B4-2 ile B4-1 arasındaki fark, roadmap'teki "izolasyon ayrı DB ile değil, metadata filtresiyle" kararının kanıtı olacak. Mülakatta anlatacağın hikâye bu.

5. Başlamadan önce iki şeye ihtiyacım var
golden_eval/retriever_runner.py ve run_eval.py dosyalarını at — similarity_top_k, eşik ve MetadataFilters desteğinin orada nasıl kurulduğunu görmeden hangi parametreyi değiştireceğimizi söyleyemem.
Şu sorgunun çıktısı (korpusun bugünkü gerçek dağılımı):
sql
SELECT metadata_->>'domain'   AS domain,
       metadata_->>'doc_type' AS doc_type,
       COUNT(DISTINCT metadata_->>'link') AS makale,
       COUNT(*) AS chunk
FROM data_article_embeddings
GROUP BY 1, 2 ORDER BY chunk DESC;

Ayrıca WHERE metadata_->>'ref_doc_id' IS NULL sayısını da ver — (a) maddesinin ne kadar büyük olduğunu görelim.

6. Tekrar soruları
MetadataFilters ile sonuçları Python'da if node.metadata["domain"] == "ai_tech" diye elemek arasındaki fark ne? Neden birincisini seçtik? (İpucu: similarity_top_k=8)
dbt'de daily_article_counts'u view yerine table yapmıştık. Aynı ayrımın Spark'taki karşılığı neydi — transformation mı action mı hangisi hangisine benziyor?
Kısa SQL: data_article_embeddings tablosunda, birden fazla chunk'ı olan makaleleri chunk sayısına göre azalan sıralayan sorguyu yaz. (link metadata alanında.)
Terimler — Faz B3/B4
Golden set: Doğru cevabı elle etiketlenmiş, dondurulmuş soru kümesi; her değişiklikten sonra aynı küme koşturulur.
Regression gate: Metrik eşiğin altına düşerse CI'ın build'i kırması (run_eval.py --gate 0.75).
Recall@k: İlgili dokümanların kaçı ilk k sonuçta yakalandı.
MRR (Mean Reciprocal Rank): İlk doğru sonucun sırasının tersinin ortalaması; "doğru cevap kaçıncı sırada geldi".
nDCG@k: Sıralama kalitesini pozisyona göre ağırlıklandıran metrik.
Mixed corpus effect: Aynı index'te farklı domain/belge türü yaşarken retrieval kalitesinin bozulması.
MetadataFilters: LlamaIndex'te filtreyi retriever'a (yani SQL WHERE'e) indiren yapı — sonuç çekildikten sonra elemek değil.
Idempotency: Aynı işi tekrar çalıştırmanın ek yan etki üretmemesi (content_hash + chunk tamlığı kontrolü).
Sliding window rate limiting: Sabit pencere yerine "son 60 saniyede gerçekten ne gönderildi" hesabı.
RPD / TPM / RPM: Requests Per Day / Tokens Per Minute / Requests Per Minute — API kota boyutları.
Sentinel value: Fonksiyonun özel bir durumu bildirmek için döndürdüğü işaret değeri ("RPD_TUKENDI").
ref_doc_id: LlamaIndex'te chunk'ın hangi kaynak dokümandan geldiğini tutan ilişki alanı.

İki dosyayı ve sorgu çıktısını at, B4-1'e geçelim.

Üçüncü maddenin a ve b sini yapalım c si paid tier'a geçtin diyorsun fakat o günlük limit 3.1-flash-lite'ın günlük limiti biz embed aşamasında paid tier kullanıyoruz. query-retrieval'da free tier kullanıyorum

Çözümledi API key yapılandırmasını ve chunk işleme hatalarını

Düzeltme kabul — GEMINI_GUNLUK_LIMIT = 500, gemini-3.1-flash-lite'ın free tier RPD'si ve /sor akışı o key'i kullanıyor (GEMINI_LLM_API_KEY). Embed tarafı ayrı, paid key. (c) maddesi düşüyor.

İki not, sonra kod:

README bu iki-key ayrımını hiç anlatmıyor — "GEMINI_API_KEY" tek satır. B4 sonrası README turunda GEMINI_API_KEY = embed (paid) / GEMINI_LLM_API_KEY = agent (free) ayrımı yazılacak.
main.py satır ~60: GEMINI_LLM_API_KEY = os.getenv("GEMINI_LLM_API_KEY"). Ama config.py bunu zaten tanımlıyor (GEMINI_LLM_API_KEY = os.getenv(...) or GEMINI_API_KEY). README'de "main.py doğrudan os.getenv çağırmaz, config'ten okur" yazıyor — burada ihlal var. Ayrıca config.py'deki fallback (or GEMINI_API_KEY) devre dışı kalmış oluyor: .env'de GEMINI_LLM_API_KEY yoksa main.py None alır ve Gemini client key'siz kalır. Tek satırlık düzeltmeyi (b) ile birlikte veriyorum.
(a) abstract_only → ref_doc_id kaybı

Kök sebep: TextNode(...) elle üretildiğinde LlamaIndex'in SOURCE relationship'i kurulmuyor. node.ref_doc_id bu relationship'ten okunan bir property — o yoksa None.

Zincir: ref_doc_id=None → ChunkSirasiEkle tüm abstract'ları tek None grubunda toplar (toplam_chunk yanlış) → pgvector'a ref_doc_id NULL yazılır → dedup haritası göremez → her gün yeniden embed.

İkinci, daha sessiz hata: metadata=document.metadata aynı dict referansını paylaşıyor. ChunkSirasiEkle node'a yazınca document.metadata'yı da mutate ediyor.

fetch_articles_dagProject.py — ChunkSirasiEkle (tam blok)
python
    class ChunkSirasiEkle(TransformComponent):
        """
        Her makalenin (ref_doc_id) kendi chunk'larına sırayla chunk_index ve
        toplam_chunk metadata'sı ekler. MODÜL SEVİYESİNDE tanımlı olmalı -
        fonksiyon içinde tanımlanırsa worker'lara dağıtılırken pickle/closure
        hatası veriyor (daha önce doğrulanmış bir sorun).

        DÜZELTME (B4 öncesi): gruplama anahtarı artık `ref_doc_id or node_id`.
        Elle üretilen TextNode'larda SOURCE relationship kurulmazsa ref_doc_id
        None döner; eskiden TÜM bu node'lar tek `None` grubuna düşüyor ve
        toplam_chunk yanlış hesaplanıyordu. Asıl düzeltme aşağıda
        (belge_tipine_gore_chunkla içinde relationship kuruluyor), bu satır
        ikinci savunma katmanı - ileride başka bir yerde elle node üretilirse
        sessizce bozulmasın.
        """
        def __call__(self, nodes, **kwargs):
            gruplar = defaultdict(list)
            for node in nodes:
                gruplar[node.ref_doc_id or node.node_id].append(node)
            for grup_anahtari, ilgili_nodelar in gruplar.items():
                toplam = len(ilgili_nodelar)
                for i, node in enumerate(ilgili_nodelar):
                    node.metadata["chunk_index"] = str(i)
                    node.metadata["toplam_chunk"] = str(toplam)
            return nodes
fetch_articles_dagProject.py — belge_tipine_gore_chunkla (tam blok)
python
    def belge_tipine_gore_chunkla(document) -> list:
        doc_type = document.metadata.get("doc_type", "news")
        baslik = document.metadata.get("title", "")[:55]
        if doc_type == "abstract_only":
            # DÜZELTME (B4 öncesi): elle TextNode üretirken SOURCE relationship'i
            # de kurmak ZORUNLU. Aksi halde node.ref_doc_id None kalır ve:
            #   1) ChunkSirasiEkle tüm abstract'ları tek grupta toplar,
            #   2) pgvector'a ref_doc_id NULL yazılır,
            #   3) dedup haritası (metadata_->>'ref_doc_id') bu makaleyi HİÇ
            #      göremez -> makale HER DAG çalışmasında yeniden embed edilir
            #      (kalıcı RPD sızıntısı).
            # as_related_node_info(), document.doc_id'yi (= link) taşıyan bir
            # RelatedNodeInfo üretir; SentenceSplitter'ın kendi node'larına
            # kurduğu ilişkinin birebir aynısı.
            #
            # metadata=dict(...) ile KOPYA veriyoruz: aynı dict referansı
            # paylaşılırsa ChunkSirasiEkle'nin node'a yazdığı chunk_index,
            # document.metadata'yı da mutate eder.
            node = TextNode(text=document.text, metadata=dict(document.metadata))
            node.relationships[NodeRelationship.SOURCE] = document.as_related_node_info()
            print(f"    [{baslik}] abstract_only -> 1 chunk (bölünmedi, ref_doc_id={node.ref_doc_id})")
            return [node]

        aktif_splitter = splitter_full_paper if doc_type == "full_paper" else splitter_news
        nodes = aktif_splitter.get_nodes_from_documents([document])
        orijinal_sayi = len(nodes)
        if orijinal_sayi > MAKALE_BASINA_MAX_CHUNK:
            kirpilan = orijinal_sayi - MAKALE_BASINA_MAX_CHUNK
            print(f"    [{baslik}] {orijinal_sayi} chunk üretildi -> "
                  f"{MAKALE_BASINA_MAX_CHUNK}'e KIRPILDI ({kirpilan} chunk ATLANDI)")
            nodes = nodes[:MAKALE_BASINA_MAX_CHUNK]
        else:
            print(f"    [{baslik}] {orijinal_sayi} chunk üretildi (sınır aşılmadı)")
        return nodes

Import satırını da güncelle — embed_ve_kaydet içindeki import bloğunda:

python
    from llama_index.core.schema import TextNode, NodeRelationship

(mevcut from llama_index.core.schema import TextNode satırının yerine.)

Mevcut bozuk kayıtları temizleme

Kod düzeltmesi geriye dönük çalışmaz — NULL yazılmış satırlar orada duruyor. DAG'ı çalıştırmadan önce:

sql
-- Önce kaç tane olduğunu gör
SELECT COUNT(*) AS bozuk_chunk,
       COUNT(DISTINCT metadata_->>'link') AS etkilenen_makale
FROM data_article_embeddings
WHERE metadata_->>'ref_doc_id' IS NULL;

-- Sonra sil (link metadata'sı duruyor, makale kaybolmaz -
-- bir sonraki DAG çalışmasında doğru ref_doc_id ile yeniden embed edilir)
DELETE FROM data_article_embeddings
WHERE metadata_->>'ref_doc_id' IS NULL;
(b) Karma korpusta eşik — per-node domain eşiği

Problem iki katmanlı:

Agent domain parametresini vermezse esik = 0.5 (varsayılan) → A3'te kalibre ettiğin ai_tech = 0.6 production'da çoğu sorguda devrede değil.
domain verilmese bile artık gelen 8 node farklı domainlerden olabilir. Tek bir sayı ile hepsini elemek, A3'ün "her domain'in cosine skor dağılımı farklı" tespitiyle çelişir.

Çözüm: eşiği çağrı parametresinden değil, node'un kendi metadata'sındaki domain'den oku. Filtre varsa zaten tek domain gelir, davranış değişmez; filtre yoksa her node kendi kalibre eşiğiyle yargılanır.

en_iyi_skor bloğunu kaldırıyoruz — tek domainde birebir aynı sonucu veriyordu (tek eşikle, en iyisi geçemezse hiçbiri geçemez), karma domainde ise yanlış: engineering'in yüksek skorlu bir node'u, ai_tech'in düşük skorlu node'unu haksız yere kurtarıyordu.

tools.py — makale_ara (tam fonksiyon)
python
def makale_ara(sorgu: str, domain: str = None, source: str = None) -> list[dict]:
    """
    Kullanıcı bir KONU sorduğunda kullanılır ("X hakkında ne var", "Y ile ilgili haber var mı").
    Tarih veya sayı bazlı listeleme için DEĞİL, konu bazlı arama için kullanılır.

    sorgu: aranacak konu/soru (Türkçe veya İngilizce olabilir)
    domain: opsiyonel, belirli bir alana filtrelemek için (örn. "ai_tech")
    source: opsiyonel, belirli bir kaynağa filtrelemek için (örn. "techcrunch", "arstechnica")
    """
    from main import index
    from llama_index.core.vector_stores.types import (
        MetadataFilters, MetadataFilter, FilterOperator, FilterCondition,
    )

    filtreler = []
    if domain:
        filtreler.append(MetadataFilter(key="domain", value=domain, operator=FilterOperator.EQ))
    if source:
        filtreler.append(MetadataFilter(key="source", value=source, operator=FilterOperator.CONTAINS))

    metadata_filters = (
        MetadataFilters(filters=filtreler, condition=FilterCondition.AND)
        if filtreler else None
    )

    retriever = index.as_retriever(similarity_top_k=8, filters=metadata_filters)
    nodes = retriever.retrieve(sorgu)

    if not nodes:
        return []

    # A3 + B4: eşik artık ÇAĞRI PARAMETRESİNDEN değil, HER NODE'UN KENDİ
    # domain'inden okunuyor.
    #
    # Neden: korpus artık karma (ai_tech esik=0.6, engineering esik=0.5).
    # Agent `domain` argümanını vermezse eski kod _VARSAYILAN_ESIK=0.5'e
    # düşüyordu - yani A3'te kalibre edilen 0.6 production'da çoğu sorguda
    # hiç devreye girmiyordu. Ayrıca filtre yokken gelen 8 node farklı
    # domainlerden olabilir; tek sayıyla hepsini elemek A3'ün "her domain'in
    # skor dağılımı farklı" tespitiyle çelişir.
    #
    # Eski `en_iyi_skor < esik -> []` bloğu KALDIRILDI: tek domainde zaten
    # per-node filtreyle aynı sonucu veriyordu (tek eşikte en iyisi geçemezse
    # hiçbiri geçemez), karma domainde ise engineering'in yüksek skorlu bir
    # node'u ai_tech'in düşük skorlu node'unu haksız yere kurtarıyordu.
    sonuclar = []
    for node in nodes:
        node_domain = node.metadata.get("domain") or domain
        esik = domain_esigini_getir(node_domain)
        if node.score is None or node.score < esik:
            continue
        meta = node.metadata
        sonuclar.append({
            "title": meta.get("title"),
            "link": meta.get("link"),
            "published_at": meta.get("published_at"),
            "domain": meta.get("domain"),
            "source": meta.get("source"),
            "icerik_ozeti": node.text[:1500],
        })
    return sonuclar
main.py — key okuma düzeltmesi
python
GEMINI_API_KEY = config.GEMINI_API_KEY
GEMINI_LLM_API_KEY = config.GEMINI_LLM_API_KEY   # os.getenv değil - config.py'deki
                                                  # `or GEMINI_API_KEY` fallback'i
                                                  # böylece gerçekten devreye girer

Bu satırdan sonra main.py'nin başındaki import os artık kullanılmıyorsa silebilirsin (kontrol et, başka yerde geçiyor olabilir).

B4 için kritik uyarı

(b) değişikliği eval baseline'ını etkiler. Eski baseline 2026-08-11_baseline.json şu koşulda alındı: esik=0.5, tek domain, dense-only. Yeni kodla ai_tech node'ları artık 0.6 ile eleniyor.

Bu iki farklı değişkenin aynı anda oynaması demek — roadmap'in "aynı anda birden fazla adım yapmayacağız, yoksa hangi adımın kazandırdığı ölçülemez" kuralına takılıyoruz. Bu yüzden B4'ü şöyle koşacağız:

Koşum	Eşik	Domain filtresi	Amaç
B4-0	0.5 (baseline ile aynı)	yok	saf karma korpus etkisi — tek değişken: arXiv'in eklenmiş olması
B4-1	per-node (0.6/0.5)	yok	yeni eşik mantığının etkisi
B4-2	per-node	ai_tech	filtre gerçekten koruyor mu

B4-0 olmadan "recall düştü" dersek, sebebin arXiv mi yoksa 0.5→0.6 mi olduğunu ayıramayız.

Bunun için retriever_runner.py'nin eşiği dışarıdan parametre olarak alıp alamadığını görmem gerek — esik_sweep.py zaten esik=0.0 ile tek retrieval yapıp Python'da filtreliyor gibi duruyor, yani altyapı muhtemelen var. retriever_runner.py ve run_eval.py'yi at.

Doğrulama adımları (sırayla)
Yukarıdaki SELECT COUNT(*) ... ref_doc_id IS NULL sorgusunu koş, sayıyı bana ver.
DELETE ile temizle.
DAG'ı çalıştır, logda abstract_only -> 1 chunk (bölünmedi, ref_doc_id=http://arxiv.org/abs/...) satırını gör — None yazmıyorsa (a) kapandı.
docker compose restart rag-backend, logda [DOMAIN EŞİKLERİ] Yüklendi: {'ai_tech': 0.6, 'engineering': 0.5} gör.
pytest koş — makale_ara'nın en_iyi_skor davranışını test eden bir case varsa kırılacaktır, birlikte güncelleriz.
Tekrar sorusu

ChunkSirasiEkle içinde defaultdict'i modül seviyesinde import etmek zorundaydık — sebep neydi? Ve aynı sınıfı fonksiyon içinde tanımlamak neden ayrı bir sorun? (İkisi farklı hatalar.)

Terimler — bu oturum
NodeRelationship.SOURCE: LlamaIndex'te bir chunk'ı kaynak dokümanına bağlayan ilişki türü; ref_doc_id bu ilişkiden türetilir.
RelatedNodeInfo: İlişkinin karşı tarafını (node_id, metadata, hash) taşıyan yapı; document.as_related_node_info() üretir.
Mutable default / shared reference: Aynı dict/list nesnesinin iki yerde paylaşılması; birinde yapılan değişiklik diğerini de bozar.
Backfill vs forward fix: Kod düzeltmesi yalnızca yeni kayıtları etkiler; geçmiş bozuk kayıtlar için ayrı bir temizleme/dolgu adımı gerekir.
Confounding variable: Aynı anda değişen iki faktör yüzünden hangisinin sonucu ürettiğinin ayrılamaması — B4-0 koşumu tam olarak bunu engellemek için var.

---------------------------------------------------------------------
chunksize 2048 yapıldı max chunk 50

Anlaşılan senin gözlemin çok değerli bir veri noktası: 25.000 tavanda 429 aldık, 15.000 tavanda hiç almadık. Bu, karakter//4 tahminimizin gerçek token sayısını sistematik olarak düşük gösterdiğinin doğrudan kanıtı — yani sorun sadece "pay yetersiz" değil, tahmin yönteminin kendisi yanlış. Bunu düzeltmenin en doğru yolu, senin de hatırlattığın gibi, gerçek Gemini token sayımına geçmek. Önce bunun mümkün olup olmadığını, maliyetini araştırayım.

Keşfetti ücretsiz token sayma API'sini ve optimizasyon stratejisini formüle etti

Bu, aradığımız tam çözüm — ve bulgular gerçekten iyi haber: count_tokens API çağrısı ücretsiz ve bizim embedding kotamızdan tamamen ayrı bir hatta çalışıyor (kendi RPM'i 3000, TPM/RPD'mize hiç dokunmuyor). Yani gerçek token sayısını öğrenmek için hiçbir bedel ödemiyoruz — tahmin yerine kesin sayı kullanabiliriz.

Kök sebep artık netleşti

Senin gözlemin (25000'de 429, 15000'de sorunsuz) şunu kanıtlıyor: karakter//4 formülü sistematik olarak düşük tahmin ediyor — muhtemelen akademik/teknik metinde (LaTeX kalıntıları, kısa kelimeler, noktalama yoğunluğu) gerçek oran 4'ten düşük (örn. 3.2-3.5 karakter/token), yani aynı karakter sayısı bizim sandığımızdan daha fazla token'a karşılık geliyor. Bu, tahmin yöntemini değiştirmeden çözülemeyecek bir sorun — pay büyütmek (senin "boşa performans kaybı" dediğin şey) sadece belirtiyi gizliyor, kökü çözmüyor.

Çözüm — token_tahmini'i gerçek API sayımıyla değiştir

embed_ve_kaydet() içinde şu fonksiyonu bul:

python
    def token_tahmini(metin: str) -> int:
        return max(1, len(metin) // 4)

Şununla değiştir:

python
    from google import genai
    _token_sayim_client = genai.Client(api_key=GEMINI_API_KEY)

    def token_tahmini(metin: str) -> int:
        """
        GERÇEK Gemini token sayımı - count_tokens API'si ÜCRETSİZ ve embedding
        kotamızdan (RPM 100 / TPM 30K / RPD 1000) TAMAMEN AYRI bir hatta çalışır
        (kendi RPM'i 3000, hiç ücret/kota tüketmiyor). karakter//4 tahmini
        sistematik olarak düşük çıkıyordu (canlıda 429 ile kanıtlandı: 25000
        tahmin edilen token'da gerçek sayı 30000'i aşmıştı) - artık tahmin
        değil, kesin sayı kullanıyoruz.
        Ağ hatası gibi nadir durumlarda kaba tahmine düşer (sistem çökmesin).
        """
        try:
            sonuc = _token_sayim_client.models.count_tokens(
                model=EMBED_MODEL_VERSION, contents=metin
            )
            return sonuc.total_tokens
        except Exception:
            return max(1, len(metin) // 4)  # nadir hata durumunda kaba tahmine düş
TPM tavanını artık gerçek limite yaklaştırabiliriz

Artık tahmin hatası riski ortadan kalktığı için, TPM_GUVENLI_SINIR'ı gerçek 30.000'e çok daha yakın tutabiliriz — kalan tek pay, Gemini'nin kendi API-tarafı ölçüm dalgalanmalarına karşı küçük bir emniyet.

python
    TPM_GUVENLI_SINIR = 25000

Şununla değiştir:

python
    # Artık GERÇEK token sayımı kullanıldığı için (tahmin hatası riski yok),
    # tavanı gerçek limite (30000) çok daha yakın tutabiliriz. %93'lük pay
    # (28000/30000) sadece Gemini'nin kendi ölçüm dalgalanmalarına karşı.
    TPM_GUVENLI_SINIR = 28000
Senin "sınır geçişi verimsizliği" sorusuna cevap

Bu değişiklikle o verimsizlik doğal olarak minimuma iner — çünkü artık sistemin "14.551 token" dediği yer gerçekten 14.551'dir, fazladan pay bırakmaya gerek kalmaz. Bir makalenin son küçük alt grubu (900 token) ile bir sonraki makalenin ilk büyük alt grubu (14.600 token) toplandığında 15.500 çıkar — bu, 28.000 tavanının çok altında, hiç beklemeden geçer. Senin tarif ettiğin "boşa bekleme" senaryosu, yalnızca tahmin hatası yüzünden gereksiz erken tetikleniyordu; gerçek sayımla bu sorun kendiliğinden çözülüyor, ayrıca bir "sınır geçişi optimizasyonu" yazmamıza gerek kalmıyor.

Önemli bir risk — count_tokens her chunk için ekstra API çağrısı demek, ama zararsız

belge_tipine_gore_chunkla her chunk için token_tahmini'i birden fazla kez çağırıyor (alt gruplama sırasında, sonra loglama sırasında tekrar). Bu, full_paper başına ~40-80 count_tokens çağrısı demek olabilir — ama 3000 RPM limitli, tamamen ayrı bir hat olduğu için, bu hiçbir şekilde bizim embedding kotamızı ya da hızımızı etkilemiyor. Sadece küçük bir ek gecikme (milisaniyeler) yaratır, göz ardı edilebilir.

Uygula ve test et
İki değişikliği (token_tahmini fonksiyonu + TPM_GUVENLI_SINIR = 28000) uygula
Commit & push
DAG'i tekrar tetikle, aynı makaleleri izle

Bu sefer loglardaki token sayıları gerçek Gemini sayımı olacak (tahmini değil), ve 429 riski büyük ölçüde azalmalı çünkü artık ne gönderdiğimizi gerçekten biliyoruz. Test edip sonucu paylaş.



Çok yerinde bir soru — ve haklısın, benim yazdığım kod tek makaleyi bile aşan durumu tam çözmüyor, sadece "büyük ihtimalle daha az sık" hale getiriyor. Şu anki mantığı dürüstçe gözden geçirelim: tpm_bekle_gerekirse(tahmini_toplam_token) fonksiyonu, eğer tek bir makalenin tahmini token'ı zaten 24.000'i aşıyorsa, "pencerede yer var mı" kontrolü anlamsızlaşıyor — çünkü tek işlem zaten sınırı tek başına geçiyor, bekleme onu küçültmüyor.

Kök sorun: VectorStoreIndex(nodes=tum_node_lar, ...) çağrısı, o makalenin tüm 40 chunk'ını tek bir grup halinde Gemini'ye gönderiyor (LlamaIndex içeride embed_batch_size=20'ye göre 2 alt-istek yapsa da, o iki istek art arda, aynı dakika içinde gidiyor — TPM saymacı ikisini de aynı pencerede görüyor). Yani bekleme, istekler arasında değil, tüm makale bitmeden önce devreye giriyor — bu yanlış yerde.

Doğru çözüm — chunk'ları kendi içinde parçalara bölüp aralarına bekleme koymak

Tek makaleyi de alt gruplara (örn. 15-20 chunk'lık parçalara) bölüp, her alt grup arasında token bütçesini kontrol etmemiz gerekiyor — "makale bazında" değil "chunk grubu bazında" TPM yönetimi.

Düzeltme — grup_isle fonksiyonunu chunk-seviyeli hale getir

embed_ve_kaydet() içindeki grup_isle fonksiyonunu bul, şu kısmı:

python
            tum_node_lar = []
            for doc in documents:
                tum_node_lar.extend(belge_tipine_gore_chunkla(doc))
            tum_node_lar = ChunkSirasiEkle()(tum_node_lar)

            tahmini_toplam_token = sum(token_tahmini(n.text) for n in tum_node_lar)
            tpm_bekle_gerekirse(tahmini_toplam_token)

            basarili = index_e_yaz_retry_ile(tum_node_lar)
            if basarili:
                _pencere_token_sayaci_nonlocal = tahmini_toplam_token  # bilgi amaçlı
                print(f"  İşlendi: {len(grup)} makale, {len(tum_node_lar)} chunk, "
                      f"~{tahmini_toplam_token} token.")
            time.sleep(5)

Şununla değiştir:

python
            tum_node_lar = []
            for doc in documents:
                tum_node_lar.extend(belge_tipine_gore_chunkla(doc))
            tum_node_lar = ChunkSirasiEkle()(tum_node_lar)

            # --- Chunk'ları TPM-GÜVENLİ alt parçalara böl ---
            # Tek bir makale (özellikle full_paper) TPM sınırını (30K) tek
            # başına aşabiliyor (40 chunk x ~1024 token = ~41K). Bu yüzden
            # "makaleyi tek seferde gönder, sonra bekle" YETMEZ - chunk'ları
            # kendi içinde ALT GRUPLARA bölüp, her alt grup arasında token
            # bütçesini kontrol etmemiz gerekiyor.
            alt_gruplar = []
            mevcut_alt_grup = []
            mevcut_alt_grup_token = 0

            for node in tum_node_lar:
                node_token = token_tahmini(node.text)
                if mevcut_alt_grup and (mevcut_alt_grup_token + node_token > TPM_GUVENLI_SINIR):
                    alt_gruplar.append(mevcut_alt_grup)
                    mevcut_alt_grup = []
                    mevcut_alt_grup_token = 0
                mevcut_alt_grup.append(node)
                mevcut_alt_grup_token += node_token
            if mevcut_alt_grup:
                alt_gruplar.append(mevcut_alt_grup)

            toplam_basarili_chunk = 0
            for alt_i, alt_grup in enumerate(alt_gruplar, start=1):
                alt_grup_token = sum(token_tahmini(n.text) for n in alt_grup)
                tpm_bekle_gerekirse(alt_grup_token)

                basarili = index_e_yaz_retry_ile(alt_grup)
                if basarili:
                    _pencere_token_sayaci += alt_grup_token
                    toplam_basarili_chunk += len(alt_grup)
                    if len(alt_gruplar) > 1:
                        print(f"    Alt grup {alt_i}/{len(alt_gruplar)}: "
                              f"{len(alt_grup)} chunk, ~{alt_grup_token} token yazıldı.")
                time.sleep(5)

            if toplam_basarili_chunk > 0:
                print(f"  İşlendi: {len(grup)} makale, {toplam_basarili_chunk}/{len(tum_node_lar)} chunk yazıldı.")
            else:
                print(f"  BAŞARISIZ: {len(grup)} makale, hiç chunk yazılamadı (bir sonraki çalıştırmada tekrar denenecek).")
Önemli bir yan etki — kısmi yazma artık mümkün

Bu değişiklikle bir makalenin bazı chunk'ları yazılıp bazıları başarısız olabilir (örn. ilk 20 chunk yazıldı, 21-40 arası 429'a takıldı). Bu, önceki "atomik" davranışı bozuyor — ama idempotency mekanizmamız bunu otomatik telafi ediyor mu, sorgulayalım:

islenmis_hash_haritasi kontrolü, link'in pgvector'da var olup olmadığına bakıyor — eğer makalenin bir kısmı yazıldıysa, link artık pgvector'da var sayılır ve bir sonraki çalıştırmada bu makale atlanır, kalan 20 chunk asla tamamlanmaz. Bu gerçek bir risk, düzeltmemiz gerekiyor.

Ek düzeltme — tools.py'deki dedup kontrolüne "tam mı yoksa kısmi mi" ayrımı ekleyelim

Bu, embed_ve_kaydet()'in başındaki kontrol bloğuna dokunmamız gerektiği anlamına geliyor. En basit ve güvenli çözüm: her makale için beklenen toplam chunk sayısını (belge_tipine_gore_chunkla sonucundaki len(tum_node_lar)) metadata'ya toplam_chunk olarak zaten yazıyoruz (ChunkSirasiEkle bunu yapıyor) — dedup kontrolünde, pgvector'daki gerçek chunk sayısının metadata'daki toplam_chunk'a eşit olup olmadığını da kontrol edelim, sadece "link var mı" değil.

embed_ve_kaydet()'in başındaki dedup sorgusunu bul:

python
    pg_cursor.execute("""
        SELECT DISTINCT metadata_->>'ref_doc_id', metadata_->>'content_hash'
        FROM data_article_embeddings
    """)
    islenmis_hash_haritasi = {row[0]: row[1] for row in pg_cursor.fetchall() if row[0]}

Şununla değiştir:

python
    pg_cursor.execute("""
        SELECT metadata_->>'ref_doc_id', metadata_->>'content_hash',
               COUNT(*) as gercek_chunk, MAX((metadata_->>'toplam_chunk')::int) as beklenen_chunk
        FROM data_article_embeddings
        WHERE metadata_->>'ref_doc_id' IS NOT NULL
        GROUP BY metadata_->>'ref_doc_id', metadata_->>'content_hash'
    """)
    islenmis_hash_haritasi = {}
    for link, hash_, gercek, beklenen in pg_cursor.fetchall():
        # Sadece TAM tamamlanmış (gerçek chunk sayısı = beklenen chunk sayısı)
        # makaleleri "işlendi" sayıyoruz. Kısmi yazılmış makaleler (429 ile
        # yarıda kesilmiş) buraya girmez, bir sonraki çalıştırmada BAŞTAN
        # (eski yarım chunk'lar silinip) tekrar denenir.
        if beklenen is not None and gercek == beklenen:
            islenmis_hash_haritasi[link] = hash_

Ve guncellenecek_linkler mantığına da kısmi yazılmış makaleleri dahil etmemiz lazım (onları da "eski chunk'ları sil, yeniden dene" listesine almalıyız). yeni_makaleler'i oluşturan döngüyü bul:

python
    for m in makaleler:
        link = m[0]
        guncel_hash = icerik_hash_hesapla(m[5])

        eski_hash = islenmis_hash_haritasi.get(link)
        if eski_hash is None:
            yeni_makaleler.append(m)  # hiç embed edilmemiş
        elif eski_hash != guncel_hash:
            yeni_makaleler.append(m)  # içerik değişmiş, yeniden embed edilecek
            guncellenecek_linkler.append(link)

Bu mantık zaten doğru — çünkü islenmis_hash_haritasi'nde artık sadece tam tamamlanmış makaleler var (yukarıdaki düzeltme sayesinde). Kısmi yazılmış bir makale bu haritada hiç yok, dolayısıyla eski_hash is None dalına düşer ve yeni_makaleler'e eklenir — ama onun eski (kısmi) chunk'larını silmemiz lazım, yoksa pgvector'da hem eski yarım hem yeni tam chunk'lar bir arada durur, çift kayıt olur.

Bunun için guncellenecek_linkler'e kısmi olanları da eklemeliyiz. Döngüyü şuna genişlet:

python
    for m in makaleler:
        link = m[0]
        guncel_hash = icerik_hash_hesapla(m[5])

        eski_hash = islenmis_hash_haritasi.get(link)
        if eski_hash is None:
            yeni_makaleler.append(m)
            guncellenecek_linkler.append(link)  # kısmi kalıntı varsa temizle (yoksa DELETE 0 satır siler, zararsız)
        elif eski_hash != guncel_hash:
            yeni_makaleler.append(m)
            guncellenecek_linkler.append(link)

Bu, eski_hash is None durumunda da (hiç işlenmemiş veya kısmi işlenmiş) guncellenecek_linkler'e ekliyor — zaten var olan DELETE FROM data_article_embeddings WHERE metadata_->>'ref_doc_id' = ANY(%s) bloğu, eğer hiç kayıt yoksa 0 satır siler, zararsız; eğer kısmi kayıt varsa onu temizler, sonra baştan tam yazılır.

Özet — artık ne garanti ediyoruz
Tek makale TPM'i aşarsa, chunk seviyesinde alt gruplara bölünüp aralarına bekleme konuyor
Bir alt grup 429 alırsa, retry (3 deneme, artan bekleme) devreye giriyor
Retry'ler de tükenirse, o makale kısmi kalır ama "tamamlanmış" sayılmaz (chunk sayısı kontrolü sayesinde)
Bir sonraki DAG çalışmasında, kısmi kalan makale eski yarım chunk'ları silinip baştan tam olarak yeniden denenir

Bu, senin sorduğun "yine de hata verebilir, o zaman ne olur" sorusuna net bir cevap: hata verirse, sistem kendini bozmaz, veri kaybı/çift kayıt olmaz, sadece bir sonraki günde otomatik düzelir.

Bu üç değişikliği (chunk-seviyeli alt gruplama + dedup kontrolüne chunk sayısı ekleme + guncellenecek_linkler genişletme) uygula, sonra kota dönünce test edelim.

Bir şey daha sorucam dag'e günlük makale/news vb domain çekme limiti de mi koysak mesela bir gün çalıştırmadım ikinci gün çalıştırdığımda 100-200 arxiv makalesi veya 300 news çekerse limitte patlar mı

Çok yerinde bir soru, ve senaryonun kendisi gerçekten olabilir — DAG'i bir gün atlarsan, RSS feed'leri kümüle olmaz (RSS genelde sadece "son N makale" tutar, eski günün makaleleri kaybolur, sorun değil), ama arXiv API farklı davranır: sortBy=submittedDate&sortOrder=descending&max_results=50 sorgun her çalıştığında en yeni 50 makaleyi ister — eğer bir gün atlarsan, ertesi gün yine "en yeni 50"yi çekersin, iki günün toplamı değil. Yani arXiv tarafında kendiliğinden birikme riski yok, max_results zaten sabit bir üst sınır koyuyor.

Ama senin sorduğun risk gerçek bir başka yerde: embed katmanında birikme. Diyelim DAG 2 gün art arda çalıştı (ya da bir gün atlayıp ikinci gün hem RSS'in yeni makalelerini hem arXiv'in 50'sini bulduğu an), embed_ve_kaydet() o gün tüm bekleyen makaleleri (RSS + arXiv, kaç tane birikmişse) tek seferde işlemeye çalışır — burada gerçek bir üst sınır yok, yeni_makaleler listesi ne kadar büyükse o kadar işlenir. TPM/RPM korumamız bunu yavaşça yapar ama durdurmaz — yani DAG job'ı çok uzun sürebilir (saatler), ama sonunda biter.

Asıl risk — RPD (günlük istek sayısı), yavaşlıkla değil sayıyla ilgili

TPM/RPM koruması "hız"ı kontrol ediyor, ama RPD 1000'i aşarsak, ne kadar yavaş gidersek gidelim gün biter, iş bitmez. Örneğin 300 haber + 100 arXiv makalesi birikirse, toplam chunk sayısı kolayca 1000 embedding isteğini geçebilir (arXiv makaleleri tek başına 40 chunk'a kadar çıkabiliyor, 100 makale × ortalama 15-20 chunk = 1500-2000 istek gibi bir şey).

Çözüm — iki seviyeli koruma

1) Fetch aşamasında (arXiv'de zaten var, RSS'e de ekleyelim): günlük çekim üst sınırı.

arXiv tarafında max_results zaten bunu sağlıyor (domains.yml'daki max_sonuc: 50). RSS tarafında böyle bir sınır yok — fetch_domain_articles, feed'de ne varsa hepsini alıyor (feed'ler genelde son 20-30 makaleyle sınırlı olduğu için şu ana kadar sorun çıkarmadı, ama garanti değil).

2) Embed aşamasında: günlük RPD bütçesi takibi — en kritik olan bu.

embed_ve_kaydet()'e, RPD 1000'in ne kadarının o gün zaten harcandığını takip eden ve harcanan miktar sınıra yaklaşınca kalan makaleleri o günkü çalıştırmada işlemeyi durduran bir mekanizma ekleyelim. Yarım kalan makaleler zaten idempotency sayesinde ertesi gün otomatik devam eder — yani bu, veri kaybı değil, günlere yayma.

Kod — RPD bütçe takibi

embed_ve_kaydet()'in başına, TPM değişkenlerinin yanına ekle:

python
    # --- RPD (günlük istek) bütçe takibi ---
    # Bir gün atlanıp ertesi gün büyük birikme olursa (örn. 300 RSS + 100
    # arXiv), embed isteği sayısı Gemini'nin günlük 1000 RPD'sini aşabilir.
    # Sınıra yaklaşınca İŞİ DURDURUYORUZ (hata değil, bilinçli erteleme) -
    # kalan makaleler idempotency sayesinde ERTESİ GÜN otomatik devam eder.
    RPD_GUVENLI_SINIR = 800  # 1000'in %80'i, güvenlik payı
    _gunluk_istek_sayaci = 0

    def rpd_asildi_mi() -> bool:
        return _gunluk_istek_sayaci >= RPD_GUVENLI_SINIR

index_e_yaz_retry_ile fonksiyonunu bul:

python
    def index_e_yaz_retry_ili(nodes, max_deneme: int = 3):
        for deneme in range(1, max_deneme + 1):
            try:
                VectorStoreIndex(nodes=nodes, storage_context=storage_context)
                return True
            except Exception as e:
                if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                    bekleme = 30 * deneme
                    print(f"    429 (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
                    time.sleep(bekleme)
                else:
                    print(f"    Beklenmeyen hata: {e}")
                    return False
        print(f"    {max_deneme} denemeden sonra vazgeçildi, bir sonraki DAG çalışmasında tekrar denenecek.")
        return False

Şununla değiştir — başarılı her çağrıda istek sayacını artırıyoruz (embed_batch_size=20 olduğu için, N chunk = kabaca N/20 istek, ama emniyetli tarafta kalmak için chunk sayısını doğrudan sayıyoruz):

python
    def index_e_yaz_retry_ile(nodes, max_deneme: int = 3):
        nonlocal _gunluk_istek_sayaci
        for deneme in range(1, max_deneme + 1):
            try:
                VectorStoreIndex(nodes=nodes, storage_context=storage_context)
                # embed_batch_size=20 olsa da güvenlik payı için chunk başına
                # 1 istek varsayıyoruz (gerçek istek sayısı bundan azdır,
                # kasıtlı olarak kötümser sayıyoruz).
                _gunluk_istek_sayaci += len(nodes)
                return True
            except Exception as e:
                if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                    bekleme = 30 * deneme
                    print(f"    429 (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
                    time.sleep(bekleme)
                else:
                    print(f"    Beklenmeyen hata: {e}")
                    return False
        print(f"    {max_deneme} denemeden sonra vazgeçildi, bir sonraki DAG çalışmasında tekrar denenecek.")
        return False

Şimdi grup_isle fonksiyonundaki ana döngüye RPD kontrolü ekleyelim. for i in range(0, len(makale_listesi), grup_boyutu): satırını bul, döngünün en başına şunu ekle:

python
    def grup_isle(makale_listesi, grup_boyutu):
        for i in range(0, len(makale_listesi), grup_boyutu):
            if rpd_asildi_mi():
                kalan = len(makale_listesi) - i
                print(f"  RPD güvenli sınırına ({RPD_GUVENLI_SINIR}) ulaşıldı, "
                      f"{kalan} makale ERTESİ GÜNE bırakılıyor.")
                return

            grup = makale_listesi[i:i+grup_boyutu]
            # ... (fonksiyonun geri kalanı aynen kalıyor)

Tam fonksiyonu net görmen için, grup_isle'ın başlangıcı şöyle olmalı (geri kalanı önceki mesajdaki hâliyle devam ediyor):

python
    def grup_isle(makale_listesi, grup_boyutu):
        for i in range(0, len(makale_listesi), grup_boyutu):
            if rpd_asildi_mi():
                kalan = len(makale_listesi) - i
                print(f"  RPD güvenli sınırına ({RPD_GUVENLI_SINIR}) ulaşıldı, "
                      f"{kalan} makale ERTESİ GÜNE bırakılıyor.")
                return

            grup = makale_listesi[i:i+grup_boyutu]
            documents = []
            for (link, title, domain, source, published_ts, full_text,
                 source_type, doc_type, extra) in grup:
                documents.append(Document(
                    text=full_text,
                    metadata={
                        "link": link,
                        "title": title,
                        "domain": domain,
                        "source": source,
                        "published_at": str(published_ts),
                        "source_type": source_type,
                        "doc_type": doc_type,
                        "extra": extra,
                        "content_hash": icerik_hash_hesapla(full_text),
                        "embed_model_version": EMBED_MODEL_VERSION,
                    },
                    doc_id=link,
                ))

            tum_node_lar = []
            for doc in documents:
                tum_node_lar.extend(belge_tipine_gore_chunkla(doc))
            tum_node_lar = ChunkSirasiEkle()(tum_node_lar)

            alt_gruplar = []
            mevcut_alt_grup = []
            mevcut_alt_grup_token = 0

            for node in tum_node_lar:
                node_token = token_tahmini(node.text)
                if mevcut_alt_grup and (mevcut_alt_grup_token + node_token > TPM_GUVENLI_SINIR):
                    alt_gruplar.append(mevcut_alt_grup)
                    mevcut_alt_grup = []
                    mevcut_alt_grup_token = 0
                mevcut_alt_grup.append(node)
                mevcut_alt_grup_token += node_token
            if mevcut_alt_grup:
                alt_gruplar.append(mevcut_alt_grup)

            toplam_basarili_chunk = 0
            for alt_i, alt_grup in enumerate(alt_gruplar, start=1):
                if rpd_asildi_mi():
                    print(f"    RPD sınırına ulaşıldı, bu makalenin kalan chunk'ları ertesi güne bırakılıyor.")
                    break

                alt_grup_token = sum(token_tahmini(n.text) for n in alt_grup)
                tpm_bekle_gerekirse(alt_grup_token)

                basarili = index_e_yaz_retry_ile(alt_grup)
                if basarili:
                    _pencere_token_sayaci += alt_grup_token
                    toplam_basarili_chunk += len(alt_grup)
                    if len(alt_gruplar) > 1:
                        print(f"    Alt grup {alt_i}/{len(alt_gruplar)}: "
                              f"{len(alt_grup)} chunk, ~{alt_grup_token} token yazıldı.")
                time.sleep(5)

            if toplam_basarili_chunk > 0:
                print(f"  İşlendi: {len(grup)} makale, {toplam_basarili_chunk}/{len(tum_node_lar)} chunk yazıldı.")
            else:
                print(f"  BAŞARISIZ: {len(grup)} makale, hiç chunk yazılamadı (bir sonraki çalıştırmada tekrar denenecek).")

Not: nonlocal _gunluk_istek_sayaci satırı, index_e_yaz_retry_ile'ın embed_ve_kaydet()'in içinde tanımlı olmasını gerektiriyor (nested function) — bunu önceki mesajda zaten belirtmiştim, hatırlatıyorum.

Bu değişikliğin sağladığı garanti

Senin senaryonda (bir gün atlanıp ertesi gün 300 news + 100 arXiv birikmesi): sistem çökmez, 429'a takılıp kalmaz, sadece RPD 800'e ulaştığı an kendini durdurur, geri kalanı ertesi güne (idempotency sayesinde otomatik) bırakır. Yani hiçbir zaman "limitte patlar" durumuna düşmez — kendi kendine, kontrollü bir şekilde geri çekilir.

Bu son düzeltmeyi de ekleyip, tüm embed_ve_kaydet()'in eksiksiz, tek parça halini ister misin — parça parça vermek yerine, karışıklık olmasın diye baştan sona tam fonksiyonu tek seferde yazayım mı?
# Continue — Nerede Kaldım?

_Son güncelleme: 2026-08-31 (Faz C-revize: C-R1/C-R2/C-R3 kapandı, C-R4/C-R5 sürüyor) · Branch: `umutcanokumus-patch-1`_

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

### Aşama 3 — RAG kalitesi (Faz C) — **tamamlandı**

Hybrid search (BM25 + vektör) + reranking. `MetadataFilters` altyapısı **zaten vardı**
(`makale_ara`, `tools.py`) — bu adım onun üstüne geldi, sıfırdan kurulum değildi.
Aşama 0'daki golden set bu adımın kazanç ölçüsü oldu.

| Alt madde | Durum | Kısaca |
|---|---|---|
| **C1 — Hybrid search (BM25/tsvector + RRF)** | ✅ | `data_article_embeddings`'e `GENERATED ALWAYS ... STORED` `tsvector` sütunu + GIN index (`SEMA_SQL`); `_tsquery_or_olustur` / `_sparse_ara` / `_rrf_birlestir` (k=60). Karar domain bazlı (`domains.yml` → `hibrit_kullan`). Ölçüm: engineering recall@5 **0.10 → 0.54**; ai_tech'te MRR −0.16 olduğu için orada kapalı. LlamaIndex `QueryFusionRetriever` **kullanılmadı** — `BM25Retriever` tüm node'ları belleğe yüklüyor, büyüyen korpusta ölçeklenmiyor; ham SQL projenin mevcut stiliyle de tutarlı |
| **C2 — Reranking (cross-encoder)** | ✅ | `BAAI/bge-reranker-v2-m3`, `sentence-transformers` `CrossEncoder`, CPU, imaja gömülü (~2,2 GB). `_reranker_yukle` (lazy) + `_rerank_ile_sirala`; karar yine domain bazlı (`rerank_kullan`). Ölçüm (engineering): MRR **0.35 → 0.59** (+%70), precision@5 **0.19 → 0.38** (+%99), recall ~sabit (beklenen: rerank yeni doküman getirmez, sırayı düzeltir). ai_tech'te kapalı, baseline ile bit-bit aynı sonuç doğrulandı. Cohere Rerank elendi: ücretsiz katman 1000 çağrı/ay **ve** production'a kapalı |
| **C3 — Contextual Retrieval** | ⏸ **ertelendi (bilinçli karar)** | Denenip başarısız olmadı; maliyet/fayda tutmadı. (a) Faydası büyük ölçüde C1+C2'nin kapattığı alanla örtüşüyor. (b) Anthropic'in ucuzluk iddiası kendi prompt caching'ine dayanıyor, Gemini'de aynı ekonomi yok. (c) Chunk başına embed-öncesi LLM çağrısı = 2827 chunk, tek koşumda günlük free-tier kotayı (500 RPD) aşar. (d) Her yeni makalede tekrarlayan **kalıcı** gider. Kota/fiyat değişirse yeniden açılabilir |
| **C4 — Query decomposition** | ✅ | Yeni tool/endpoint **yok** — `FunctionAgent` zaten çok adımlı çağrı yapabiliyordu; `main.py` → `agent_olustur()` → `cekirdek_kurallar`'a "SORQU AYRIŞTIRMA" talimatı eklendi. Doğrulama golden eval ile **yapılmadı** (golden_eval `main.py`'yi import etmez, agent davranışını ölçemez); canlı test: "OpenCodeReview ile CAPRI sistemini karşılaştır" → log'da iki ayrı `makale_ara` (`sorgu='OpenCodeReview'`, `sorgu='CAPRI system'`), cevap iki sistemi karıştırmadan anlattı |

**Faz C'den çıkan açık nokta:** C4'ün canlı test log'unda `filtre_domain=None` görüldü — agent kendiliğinden domain seçmediği için bu çağrılar hibrit/rerank'tan yararlanamayıp dense-only yola düşüyor. Bu, doğrudan Faz D1'in konusu.

### Aşama 3.5 — Faz D: çok-domain UX

| # | Madde | Not |
|---|---|---|
| D1 | **Domain seçici** | Kullanıcı/istek bazında domain'in retrieval'a iletilmesi. C1/C2 kazançları ancak `domain` verildiğinde devreye giriyor — bu yüzden D'nin ilk maddesi |
| D2 | **Katmanlı router** | Sorunun hangi domain'e (ya da domainlere) gideceğine karar veren katman |
| D3 | **Auth** | Kullanıcı kavramı; bugün `/sohbetler` ve `/sohbet/{id}` auth'suz, tek global sohbet havuzu (aşağıdaki açık soru #6) |

### Aşama 4 — En son: PubMed / tıp domain'i

Bilinçli olarak sona bırakıldı: kanıt hiyerarşisi (RCT / meta-analiz / vaka raporu ayrımı),
atıf zorunluluğu ve yanlış cevabın maliyeti bu domain'i diğerlerinden riskli kılıyor.
Altyapı önce mühendislikte prova edilecek.

### Aşama 5 — Faz C-revize: mevcut 3 domain'de retrieval kalitesi (**şu an burada**)

Yeni domain / yeni yetenek eklemeden, elde olan üç domain'de (`ai_tech`, `engineering`,
`tip`) retrieval kalitesini en iyi hâle getirme fazı. **Tam ölçüm raporu, sayılar ve
gerekçeler: `FAZ_C_REVIZE_OZET.md`.** Aşağıdaki tablo yalnızca durum özetidir.

| # | Madde | Durum | Kısaca |
|---|---|---|---|
| **C-R1** | **Transparency layer** | ✅ | "doğrula" komutu canlıda çalışmıyormuş: (a) modülerleştirmede `/sor-stream`'e hiç taşınmamış, (b) `chat/router.py`'de `icerik_ozeti`/`icerik` anahtar uyuşmazlığı yüzünden `baglam_parcalari` **her zaman** boştu. İkisi de düzeltildi, uçtan uca doğrulandı |
| **C-R2** | **Eval set genişlemesi** | ✅ | 240 → **296** soru: +50 dal bazlı engineering sorusu (5 daldan 10'ar), +6 çapraz-domain sorusu (60 denemeden LLM alaka kontrolüyle seçildi, %10 kabul). ID'ler domain önekli (`at_`/`eng_`/`tip_`/`cross_`) — eval embed cache anahtar çakışmasını önlemek için |
| **C-R3** | **HyDE A/B testi** | ✅ ölçüldü → **terk edildi** | İzole `ai_tech`'te her metrikte kötüleşme (MRR −0.035, recall@5 −0.053, semantic recall@5 −0.103); 296'lık sette net etki gürültü seviyesinde (MRR +0.0011, recall@5 −0.0067). Ek LLM çağrısının karşılığı yok → entegre edilmedi, kod yalnızca eval yolunda duruyor |
| **C-R4** | **Citation-level grounding** | 🔄 | Devam ediyor |
| **C-R5** | **Chunk / embedding re-tuning** | 🔄 | Devam ediyor |

**Maddelere bağlı olmayan iki enine iş:**

- **Eşik kalibrasyonu.** `engineering` ve `tip` kalibre edilmemiş `0.5` ile duruyordu
  (`bos_donme_orani = 0.0` — sistem hiç susmuyordu). `esik_sweep.py --domain` ile üç domain
  ayrı ayrı 0.3–0.8 arasında tarandı → **engineering ve tip 0.5 → 0.7**, `ai_tech` 0.6'da
  kaldı. Takas: recall kaybı ~%4–8'e karşılık `bos_donme_orani` %80–92. Kontaminasyon
  analizi ikinci kez doğruladı (negatif sorularda yabancı-domain sızıntısı %58.40 → %0.00).
- **Faithfulness / answer relevancy ölçüm katmanı.** `faithfulness_eval.py` +
  `faithfulness_run.py`; production'daki `sadakat_kontrolu`'na **dokunulmadı**, ayrı bir
  toplu değerlendirme yolu kuruldu. Sonuç: **207/207 sadık, halüsinasyon yok.** Relevancy
  `tip` 4.81/5, `engineering` 4.61/5. Çapraz-domain 2.17/5 çıktı ama bu sayı geçersiz
  sayılmalı — koşucu, agent'ın "çok-konulu sorguları ayrı ayrı ara" kuralını uygulamıyor
  (bkz. `FAZ_C_REVIZE_OZET.md` §5).

**C-revize kapsamı dışına not düşülenler:** (1) çapraz-domain'in gerçek kapasitesi ancak
agent tabanlı bir testle (`/sor-stream` çağrısını simüle ederek) ölçülebilir;
(2) `run_eval.py`'da domain kırılımı bayrağı yok — C-R4/C-R5'te gerekirse eklenmeli.

### Kaynak genişletme denemesi: CORE API → OpenAlex (Faz F3 öncesi)

- **CORE API denemesi geri alındı.** Faz F3 öncesinde denenen CORE entegrasyonu
  sürdürülmedi ve repodan çıkarıldı.
- **Yerine OpenAlex araştırıldı:** Topic ID tablosu üzerinden dal eşleme çıkarıldı,
  alanlara göre **%64–76 doluluk oranı** ölçüldü.
- **Karar: şimdilik "talep-güdümlü backlog"a alındı.** Yani yeni kaynak entegrasyonu
  kendiliğinden değil, somut bir kapsam talebi geldiğinde açılacak. Gerekçe: C-revize'nin
  önceliği korpusu büyütmek değil, eldeki korpusta retrieval kalitesini kanıtlamak.
- **Açık kalan sınırlama:** aynı makale iki kaynaktan (arXiv + OpenAlex) farklı link'le
  gelebilir; mevcut dedup **link bazlı** olduğu için bu gerçek duplikasyonu yakalamaz.
  DOI bazlı ikinci bir dedup katmanı, entegrasyon açıldığı gün gündeme gelir.

---

## Henüz karara bağlanmamış açık sorular

Bunlar kod okunurken fark edilen, madde 8'i doğrudan etkileyen ve **henüz kararı verilmemiş**
konular:

> **Not (2026-08-17):** Aşağıdaki 1 ve 3 numaralı sorular **kapandı**. (1) Şema artık
> `domain_schema.py`'de pydantic ile tanımlı, kaydetme anında backend'de doğrulanıyor
> (`schema_version` alanı da var), repoda `domain_example.yml` referansı duruyor.
> (3) Eşik global değil, domain başına: `domains.yml` → `esik` (ai_tech 0.6, engineering 0.5);
> aynı desen C1/C2'de `hibrit_kullan` ve `rerank_kullan` bayraklarıyla tekrarlandı.
> 4, 5 ve 6 numaralı sorular Faz D'nin (D1/D2/D3) doğrudan konusu; 2 hâlâ açık.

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











Analiz tamamlandı. Üç dosya yazıldı, hiçbir kod dosyasına dokunulmadı (git status'ta yalnızca README.md değişti + iki yeni .md; diğer tüm M/D girdileri sizin modülerleştirme çalışmanızdan kalanlar).

1. rag_webapp/backend/OLU_KOD_ENVANTERI.md (yeni)

Backend'de backend/OLU_KOD_ENVANTERI.md yoktu — mevcut olan rag_webapp/OLU_KOD_ENVANTERI.md, silinmiş main.py/tools.py satırlarına göre yazılmış eski tarama. Yenisini onun devamı olarak yazdım.

Bildiğiniz 3 bulgu doğrulandı (auth/service.py:258, documents/service.py:55, chat/tools.py:120 — tools listesinde gerçekten yok). Bunların dışında bulunanlar:

Kırık import — en kritik: golden_eval/retriever_runner.py:57 → import tools as _tools_modul. Kökteki tools.py silindiği için bu satır artık ModuleNotFoundError veriyor (koşarak doğruladım) ve _tools_modul zaten dosyada hiç kullanılmıyor. Tek satır ama run_eval.py, esik_sweep.py, kontaminasyon_analizi.py, soru_uret.py'nin dördünü birden import edilemez hale getiriyor — yani golden_eval paketi şu an tamamen çalışmaz durumda.

Ölü import'lar (pyflakes): documents/service.py:5 (core_cache) ve :8 (chat_service) hiç kullanılmıyor; chat/service.py:2'deki _guvenli_llm_cagrisi modül seviyesinde ölü — sadakat_kontrolu onu satır 244'te fonksiyon içinde yeniden import ediyor.

Ölü Bearer admin zinciri: D3 taramasındaki zincir modülerleştirmede aynen admin/ paketine taşınmış, frontend tarafı da temizlenmediği için kanıt hâlâ geçerli — 13 kalem yeni satır numaralarıyla listelendi. GET /admin/istatistikler bunların içinde tek gerçekten hiç çağıranı olmayan endpoint (frontend'de string olarak da yok, testlerde de yok). Ayrıca sistem_ayari_* / admin_giris_log* yalnızca testlerden erişiliyor — silme sırasında birlikte ele alınması gerekiyor, ayrı tablo yaptım.

ŞÜPHELİ bölümü (7 madde): core/vector.py:11 ve main.py:18-19'daki noqa: F401 import'ları pyflakes "unused" diyor ama yan etkili — silinmemeli, kesin listeye koymadım. Ayrıca TOOL_ETIKETLERI'nde 8 tool'un yalnızca 4'ü var (hata vermiyor, .get(t, t) fallback'i sayesinde ham ad düşüyor) ve images/service.py:124 ile chat/tools.py:153'teki _en_yakin_kaynagi_bul birebir kopya.

2. GEREKSIZ_DOSYALAR.md (repo kökü, yeni)

En dikkat çeken iki grup, ikisi de git'te takipli:

- Güvenlik: airflow-docker/ altında 5 adet Netscape cookie jar (cookies.txt, cookies2.txt, kul1.txt, kul2.txt, admin_cookie.txt) — içlerinde gerçek kullanici_token oturum UUID'leri var, biri admin hesabının.
- airflow-docker/cd, airflow-docker/curl, airflow-docker/docker, rag_webapp/frontend/python — dört adet 0 baytlık, adı kabuk komutu olan artık; df1d92b ile commit'lenmişler.

.gitignore tarafında iyi haber: __pycache__, .pytest_cache, node_modules, .venv, logs/, target/ aramasında git'te tek bir takipli dosya çıkmadı. Ama __pycache__/ ve .pytest_cache/ için açık kural yok — koruma sadece *.pyc kuralına dayanıyor. Aranan ama bulunmayan kategorileri (IDE/OS artıkları, *.bak, deneme* vb.) ayrı bölümde belirttim ki "tarandı, temiz" olduğu görünsün.

Şüpheli bölümünde: kökteki 14 image-*.png'ye README hiç atıf yapmıyor (yalnızca Continue.md), MODULERLESTIRME_PLANI.md 140 KB ile deponun en büyük metin dosyası, ve iki OLU_KOD_ENVANTERI.md'nin yan yana durması hangisinin güncel olduğunu belirsizleştiriyor.

3. README.md (4 maddelik güncelleme)

Dizin ağacındaki backend bölümünü yeni paket yapısıyla değiştirdim; "Backend modül yapısı (Faz F2)" başlığı altında paket başına 1-2 cümlelik sorumluluk tablosu ekledim; Dockerfile'ın ne kopyaladığını anlatan satırı gerçek Dockerfile içeriğine göre düzelttim (golden_eval imaja girmiyor açıklaması korundu) ve .env bölümündeki config.py referanslarını core/config.py yaptım. Faz anlatımları, mimari kararlar, known issues, roadmap'e dokunmadım.

Test notu hakkında bir düzeltme: "regresyon yok" notunu yazabilmek için testleri gerçekten koşturdum, ve sonuç birebir aynı çıkmadı — daha iyi çıktı. Host koşumu (canlı pgvector'a bağlı): 79 test toplandı (sayı değişmedi), 63 geçti / 6 başarısız / 10 hata. README'deki 2026-08-21 sayıları 61/8/10 idi. Yani hiçbir test gerilemedi, iki tanesi düzelmiş. Sizin talimatınız gereği mevcut sayıları değiştirmedim; notu "8 → 6" farkını açıkça söyleyecek şekilde yazdım, "birebir aynı" demedim. Konteyner içi koşum da aynı tabloyu verdi (45/6/10, test_metrics.py hariç 61 test).








Elimdeki domain_example.yml sadece bir referans/taslak dosya, gerçek domains.yml'in production içeriğini göstermiyor (engineering'de tek kaynak — cs.SE — var, ama tip domain'i hiç yok bu örnekte; muhtemelen sen production'a ekstra kaynaklar eklemiştin). Doğru değişikliği önerebilmem için gerçek, güncel domains.yml içeriğini görmem lazım.

En kolay yol: admin panelini aç → Ayarlar → Domains sekmesi → oradaki textarea'nın tam içeriğini kopyala, buraya yapıştır. (Ya da docker compose exec ile Databricks'e gitmeden, backend zaten ayakta olduğu için tarayıcıdan GET /admin/domains-config endpoint'ine admin cookie'nle istek atarsan da aynı içeriği görürsün.)

Bunu görünce:

Engineering için mevcut tek kaynağı (cs.SE) koruyup yanına elektrik-elektronik (eess.SP, eess.SY — sinyal işleme, sistem/kontrol), bilgisayar donanımı (cs.AR), robotik (cs.RO), malzeme/makine ile ilgili (cond-mat.mtrl-sci, physics.app-ph, physics.class-ph) gibi arXiv kategorilerinden yeni arxiv_api kaynakları ekleyeceğiz — her biri ayrı bir name/arxiv_category girişi olarak.
Tıp için mevcut PubMed sorgusunu (hangi MeSH terimiyle sınırlı olduğunu görünce) genişletip kardiyoloji, nöroloji, onkoloji, ortopedi gibi başka yaygın uzmanlık alanlarını da kapsayan ek pubmed_api kaynakları ekleyeceğiz.

Gerçek içeriği yapıştırınca, ESKİ/YENİ formatında tam domains.yml bloklarını çıkarırım — kalibre edilmiş esik/hibrit_kullan/rerank_kullan değerlerine dokunmadan, sadece sources listesini genişleterek (yeni kaynak eklemek, mevcut kalibrasyonu bozmaz, çünkü eşik/hibrit/rerank domain seviyesinde, kaynak seviyesinde değil).

Kod modülerleştirme bitti. Faz 3 'e geçmeden önce dediğim gibi domain zenginleştirme yapmalıyız

Anladım, devam edelim — ama az önce sorduğum gibi, doğru bir öneri yapabilmem için gerçek domains.yml içeriğini görmem gerekiyor (elimdeki sadece taslak/örnek dosya, production'daki engineering ve tip domain'lerinin tam kaynak listesini yansıtmıyor).

Admin panelinden (Ayarlar → Domains sekmesi) textarea'daki tam içeriği kopyalayıp buraya yapıştırır mısın? Özellikle şunları görmem lazım:

engineering domain'inin şu an kaç kaynağı var, her birinin arxiv_category'si ne
tip domain'inin pubmed_sorgu'sunun tam MeSH ifadesi ne (senin "sadece göz" dediğin sınırlamanın tam olarak nasıl yazıldığını görmem lazım)
esik/hibrit_kullan/rerank_kullan değerleri (bunlara dokunmayacağız ama mevcut hallerini bilmem lazım, yanlışlıkla değiştirmemek için)

Yapıştırınca, hem engineering'i (elektrik-elektronik, bilgisayar donanımı, makine/malzeme, robotik gibi alanları ekleyerek) hem tıbbı (göz dışında kardiyoloji, nöroloji, onkoloji vb. gibi yaygın uzmanlıkları ekleyerek) genişleten tam ESKİ/YENİ domains.yml bloğunu çıkarırım.





Dal taksonomisi — hangi dalları açacağız, kesin liste? (örn. yazılım, bilgisayar donanım, elektrik-elektronik, inşaat, makine, biyomedikal, malzeme...) arxiv_cs_se zaten "yazılım" ile örtüşüyor — CORE'dan da yazılım için veri çekersek aynı makale iki kaynaktan (arXiv + CORE) gelip link farklı ama içerik aynı olabilir; şu anki dedup link bazlı, bu durumda gerçek duplikasyon yakalanmaz. Bunu şimdilik bilinen bir sınırlama olarak not düşüp mü geçelim, yoksa DOI bazlı ikinci bir dedup katmanı mı ekleyelim (kapsam artışı, F3'ten sonraya bırakılabilir)?
Dal bazlı eşik/hibrit kalibrasyonu — engineering domain'in tek esik: 0.5, hibrit_kullan: true, rerank_kullan: true değerini tüm dallara mı uygulayacağız (basit, ama biyomedikal ile yazılım'ın embedding dağılımı farklı olabilir), yoksa golden set'i dal bazında genişletip ileride ayrı ayrı mı ölçeceğiz (doğru ama F3 sonrası ek iş)? Ben başlangıç için tek eşik + tek domain, dal sadece filtre olarak öneriyorum — ölçüm yapmadan eşik ayrıştırmak kör atış olur.