# Konfigürasyon Analizi — "Bu pipeline gerçekten ne kadar genel?"

_Tarih: 2026-08-10 · Branch: `umutcanokumus-patch-1` · Yöntem: kod okuma, tahmin yok._

Bu belge, madde 8 (domain/kaynak genişletme) öncesinde sistemin **bugünkü** genellik
seviyesini ölçer. Her boyut için biçim aynı: **Şu an: X** → **Yeni domain eklemek için
gereken: Y**. Değerlendirilen kod, yukarıdaki tarihteki çalışma kopyasıdır.

**Özet tablo**

| # | Boyut | Durum | Darboğaz nerede |
|---|---|---|---|
| 1 | Ingestion esnekliği | 🔴 | Kaynak türü kavramı hiç yok; ingestion repo dışında |
| 2 | Şema esnekliği | 🔴 | 5 sabit alan, 4 katmanda zincirlenmiş; akademik metadata için yer yok |
| 3 | Chunking stratejisi | 🔴 | Tek splitter, tüm içerik için aynı |
| 4 | Retrieval eşiği | 🔴 | Tek global sabit, domain'ler arası karşılaştırılamaz |
| 5 | Domain-aware agent | 🔴 | Prompt ve tool seti sabit; agent domain'i bilmiyor |
| 6 | Frontend domain seçimi | 🔴 | Rozet ve başlık hardcoded, seçici yok |
| 7 | MetadataFilters / filtreleme | 🟢 / 🟡 | Altyapı hazır ve şemasız çalışıyor; **ama** agent değerleri bilmiyor ve iki farklı filtreleme semantiği var |

---

## 1. Ingestion esnekliği

**Şu an:** Sistemde **kaynak türü (`type`) diye bir kavram yok** — ne `domains.yml` şemasında
(çünkü şema hiçbir yerde tanımlı değil), ne backend'de, ne DAG'de. Toplama mantığının tamamı
repo dışında, sabit bir Databricks job id'sinin arkasında:

```python
# airflow-docker/dags/fetch_articles_dagProject.py:174-178
fetch_articles = DatabricksRunNowOperator(
    task_id="fetch_articles",
    databricks_conn_id="databricks_default",
    job_id=998396375289778,
)
```

Repo tarafının kaynaklarla tek teması, `domains.yml` dosyasını **ham metin olarak** okuyup
yazmak. Backend dosyanın içeriğini yorumlamaz, sadece YAML sözdizimini doğrular:

```python
# rag_webapp/backend/tools.py:122-127
def domains_yaml_kaydet(icerik: str):
    try:
        yaml.safe_load(icerik)          # yalnızca sözdizimi kontrolü
    except yaml.YAMLError as e:
        raise ValueError(f"Geçersiz YAML: {e}")
    databricks_dosya_yaz(DOMAINS_YML_YOLU, icerik)
```

`domains.yml`'ın kendisi Databricks Volume'de (`config.DOMAINS_YML_YOLU`, varsayılan
`/Volumes/workspace/default/config_domain/domains.yml`); **repoda kopyası yok** ve şeması
repodaki hiçbir dosyadan doğrulanamıyor. Dosyanın ne ürettiği hakkında kesin olarak bilinen
tek şey, `raw_articles`'a yazdığı kolonlar (bkz. §2). Yani "şu an sadece RSS + CSS-class
scraping destekleniyor mu?" sorusunun repo üzerinden **doğrulanabilir** cevabı yok; kesin olan,
repoda bir dallanma olmadığı ve dallanmanın Databricks job'ında yaşadığı/yaşayacağıdır.

**Yeni domain eklemek için gereken:** İşin ağırlığı repo dışında. Repo tarafında dokunulacaklar:

| Dosya | Neden |
|---|---|
| Databricks job (repo dışı) | `type` alanına göre dallanan toplama mantığı; arXiv Atom API istemcisi |
| `domains.yml` (Volume) | `type` alanının eklenmesi |
| — | Backend'de kod değişikliği **gerekmez**: dosya ham metin olarak taşınır |

Repo'da hiçbir satır değişmeden yeni bir kaynak türü eklenebilmesi, kâğıt üzerinde esneklik gibi
görünse de aslında bunun sebebi **repoda o sözleşmenin hiç temsil edilmemesi**. Sözleşme
doğrulaması (`type` geçerli mi, zorunlu alanlar var mı) bugün hiçbir katmanda yok.

---

## 2. Şema esnekliği

**Şu an:** Şema baştan sona haber-odaklı ve **beş alan** üzerinde dört katman boyunca zincirlenmiş.

Zincirin başı, DAG'in `raw_articles`'tan çektiği kolonlar:

```sql
-- fetch_articles_dagProject.py:88-92
SELECT link, title, domain, source, published_ts, full_text
FROM workspace.default.raw_articles
WHERE full_text IS NOT NULL
```

dbt katmanı aynı alanları taşır (`stg_articles.sql`: `domain, source, title, link,
published_at, summary`; dedup anahtarı `PARTITION BY link`), `daily_article_counts.sql`
bunlardan `domain / source / DATE(published_at)` ile gruplar.

Embedding adımında metadata sözlüğü **isim isim** kurulur:

```python
# fetch_articles_dagProject.py:140-150
Document(
    text=full_text,
    metadata={
        "link": link, "title": title, "domain": domain,
        "source": source, "published_at": str(published_ts),
    },
    doc_id=link,
)
```

Bunun üstüne `ChunkSirasiEkle` transform'u `chunk_index` / `toplam_chunk` ekler
(`fetch_articles_dagProject.py:67-79`). Sorgu katmanı da aynı beş alanı sabit okur:
`makaleleri_listele` (`tools.py:626-631`), `makale_sayisi` (`tools.py:676-698`),
`makale_ara`'nın sonuç sözlüğü (`tools.py:604-611`). En uçta `main.py:427-437` (ve stream
karşılığı `:531-542`) kaynak çıkarımını `item["link"]` üzerinden yapar — yani **"link" alanı sistemin zorunlu birincil
anahtarı**; linki olmayan bir kayıt kaynak listesine hiç giremez.

**DOI, yazarlar, dergi, atıf sayısı için yer var mı?** `raw_articles` ve dbt katmanında **yok**.
Tek serbest alan, pgvector tarafındaki `metadata_` sütunu: o zaten JSONB (`conftest.py:74-78`
test şemasında da `metadata_ JSONB`) ve `metadata_->>'alan'` ile herhangi bir anahtar okunabilir.
Yani **vektör katmanı esnek, kaynak katmanı değil** — DAG'in `Document(metadata={...})` sözlüğü
beş alana sabitlendiği için o esneklik bugün kullanılmıyor.

**Yeni domain eklemek için gereken:**

1. `raw_articles`'a JSONB bir metadata sütunu (örn. `extra`) — kaynağa özgü alanlar burada taşınır.
2. `stg_articles.sql` — yeni sütunun geçirilmesi; `link` yerine kaynak-türüne göre değişen bir
   dedup anahtarı gerekiyorsa (arXiv için `arxiv_id`, PubMed için `pmid`) `ROW_NUMBER` bloğunun
   genelleştirilmesi.
3. `fetch_articles_dagProject.py:88-92` — `SELECT`'e yeni sütun; `:140-150` — metadata sözlüğünün
   sabit beş alan yerine JSONB'yi açarak kurulması.
4. `tools.py` — üç SQL'in ve `makale_ara` sonuç sözlüğünün yeni alanları da döndürmesi
   (aksi halde alan DB'de var ama agent'a hiç ulaşmaz).
5. `main.py:427-437` / `:531-542` — kaynak çıkarımının `link` dışındaki bir kimlikle de çalışabilmesi
   (veya her kayıt için sentetik bir `link` üretilmesi).

---

## 3. Chunking stratejisi

**Şu an:** Tek strateji, tüm içerik için aynı. Splitter tek bir yerde, sabit parametrelerle kurulur:

```python
# fetch_articles_dagProject.py:133
splitter = SentenceSplitter(chunk_size=1024, chunk_overlap=200)
```

Bu splitter, `raw_articles`'tan gelen **her** makaleye uygulanır (`:152-156`) — `domain` veya
`source` değerine bakan hiçbir dallanma yok. Parametreler env/config'ten de gelmiyor;
`config.py` embedding modeli ve boyutunu tanır ama chunk ayarlarını **tanımaz**.

Chunking varsayımı özetleme tarafına da sızmış durumda: `_chunk_ozetle`, parçanın sırasına
bakıp ona bir **anlatı rolü** atar —

```python
# tools.py:726-733
konum = "giriş" if sira == 0 else ("sonuç" if sira == toplam - 1 else "gelişme")
```

Bu, düz akan bir haber metni için makul; yapılandırılmış bir akademik makale (abstract /
yöntem / bulgular / tartışma) için yanlış bir varsayım.

**Yeni domain eklemek için gereken:** Chunking'in kaynak türüne göre seçilebilmesi — pratikte
splitter'ın tek bir sabit yerine `type` → strateji eşlemesinden gelmesi (`fetch_articles_dagProject.py:133`
ve `:152-156`), ve `_chunk_ozetle`'deki giriş/gelişme/sonuç varsayımının kaynak türüne göre
değişebilmesi. arXiv abstract'ları için ayrı bir soru: 1024 token'lık chunk, çoğu abstract'ı
tek parçaya sığdıracağı için `toplam_chunk = 1` olur ve hiyerarşik özetleme yolu (`_makale_ozetle`,
`tools.py:737-760`) fiilen devre dışı kalır — bozulmaz ama kazancı da kalmaz.

---

## 4. Retrieval eşiği

**Şu an:** Tek bir global sabit, modül seviyesinde:

```python
# main.py:102
EŞİK_DEĞERİ = 0.5
```

`config.py`'de **yok** — merkezileştirme bu değeri kapsamamış; env ile ezilemez, değiştirmek için
kod değişikliği + konteyner yeniden başlatma gerekir. `makale_ara` bunu iki kez uygular: önce
"en iyi skor eşiğin altındaysa hiç sonuç dönme" kapısı, sonra kayıt bazlı eleme:

```python
# tools.py:595-602
en_iyi_skor = max(node.score for node in nodes)
if en_iyi_skor < EŞİK_DEĞERİ:
    return []
for node in nodes:
    if node.score < EŞİK_DEĞERİ:
        continue
```

**Domain'ler arası karşılaştırılabilir mi?** Hayır. Eşik tek bir korpus dağılımına göre elle
ayarlanmış bir sayı; embedding benzerlik skorlarının dağılımı içerik türüne göre kayar. Haber
metinleri ile akademik abstract'lar aynı korpusa karıştığında, 0.5 bir domain için fazla gevşek
diğeri için fazla sıkı olur — ve bu **sessizce** olur: tek belirtisi "Toplanan kaynaklarda bu
konuda yeterli bilgi bulunamadı" cevabının sıklığının değişmesidir. Bugün bu sıklığı ölçen
hiçbir metrik yok.

**Yeni domain eklemek için gereken:** En azından eşiğin `config.py`'ye taşınması; doğrusu,
eşiğin domain başına tanımlanabilmesi (`domains.yml`'dan gelen bir alan) veya skorların
normalize edilmesi. Her iki yol da ancak Aşama 0'daki golden eval set varken kalibre edilebilir —
eşiği ölçüsüz değiştirmek kör bir müdahaledir.

---

## 5. Domain-aware agent davranışı

**Şu an:** Agent hangi domain'de olduğunu **bilmiyor**. Sistem prompt'u sabit metinle başlar:

```python
# main.py:159-160
cekirdek_kurallar = (
    "Sen bir makale araştırma asistanısın. SADECE tool'lardan gelen verileri kullanarak ..."
```

`agent_olustur` her istekte yeniden agent kurar (`main.py:157`, çağrısı `:412` ve `:515`) — ama
prompt'ta değişen tek şey `kullanici_talimati`'dır (`:183-192`), domain değil. Tool listesi de
sabit: modül seviyesinde bir kez tanımlanır (`main.py:104-155`) ve her agent aynı beş tool'u alır.

Daha kritik olan, tool açıklamalarına **gömülmüş veri örnekleri**:

```python
# main.py:111, 121, 130 (üç ayrı tool description'ında)
"source parametresi için örnek değerler: 'techcrunch_ai', 'arstechnica_ai'. "
```

Aynı sabitler `tools.py:570-571` docstring'lerinde de var (`"ai_tech"`, `"techcrunch"`,
`"arstechnica"`). Agent'ın `domain` / `source` parametresine ne yazacağını öğrendiği tek yer
bu metinler — yani **korpusta hangi domain'lerin var olduğu bilgisi prompt'ta hardcoded**.
Yeni bir domain eklendiğinde bu satırlar güncellenmezse agent yeni domain'in adını tahmin
edemez; filtreyi ya hiç kullanmaz ya da uydurur. Bu, hata vermeyen, sessizce yanlış filtreleyen
bir bağımlılıktır.

**Yeni domain eklemek için gereken:** Mevcut domain/source listesinin runtime'da üretilip
prompt'a veya tool açıklamalarına enjekte edilmesi (`SELECT DISTINCT metadata_->>'domain'`
zaten mümkün, `pgvector_sorgula` ile). İleri adım: domain'e göre değişen sistem prompt'u ve
tool seti — örn. tıp domain'inde atıf zorunluluğu ve kanıt hiyerarşisi kuralları, mühendislikte
farklı özetleme talimatı. Bugünkü mimaride bunun yeri hazır (`agent_olustur` zaten istek başına
çağrılıyor), eksik olan yalnızca domain bilgisinin fonksiyona ulaşması.

---

## 6. Frontend domain seçimi

**Şu an:** Domain seçici **yok**; başlık ve rozet sabit metin:

```html
<!-- rag_webapp/frontend/index.html:365-366 -->
<h1>Makale Araştırma Asistanı</h1>
<span class="badge">AI &amp; Teknoloji</span>
```

Aynı sabitlik giriş ekranındaki metinlerde ve input placeholder'ında da var
(`:375-381` — "Bir konu veya teknoloji hakkında sor..."). Kullanıcının domain'e dair
yapabildiği tek şey, sorusunun içinde domain adını geçirmek ve agent'ın bunu `domain`
parametresine çevirmesini ummak.

Arayüzde `domain` kelimesinin geçtiği tek yer, **admin panelindeki ham YAML editörü**
(`:574-585`, `domainsYamlYenile` / `domainsYamlKaydet`, `:1514-1541`). Bu bir domain
**seçimi** değil, konfigürasyon dosyası düzenleyicisidir — son kullanıcı akışının parçası değil.

**Yeni domain eklemek için gereken:** Header'da domain seçici (veya "tümü" seçeneği),
seçimin `/sor-stream` isteğine taşınması ve backend'de agent'a aktarılması — bugün `SoruIstegi`
(`main.py:217-221`) yalnızca `soru`, `gecmis`, `conversation_id`, `kullanici_talimati` alanlarını
taşır; **domain alanı yok**. Ayrıca sabit metinlerin (başlık, rozet, placeholder, boş ekran
mesajı) domain'e göre değişebilmesi.

---

## 7. MetadataFilters / filtreleme altyapısı

**Şu an:** Sistemdeki en hazır boyut bu. `makale_ara` filtreleri retrieval'dan **sonra** Python'da
elemek yerine retriever'a itiyor:

```python
# tools.py:578-590
filtreler = []
if domain:
    filtreler.append(MetadataFilter(key="domain", value=domain, operator=FilterOperator.CONTAINS))
if source:
    filtreler.append(MetadataFilter(key="source", value=source, operator=FilterOperator.CONTAINS))

metadata_filters = (
    MetadataFilters(filters=filtreler, condition=FilterCondition.AND) if filtreler else None
)
retriever = index.as_retriever(similarity_top_k=8, filters=metadata_filters)
```

**Yeni domain eklendiğinde otomatik çalışır mı? Evet** — ve bu kasıtlı bir tasarım sonucu:
filtre anahtarları (`domain`, `source`) serbest metin `metadata_` alanları üzerinde çalışır,
hiçbir yerde geçerli değerler listesi tanımlı değildir. Yeni bir domain'in kayıtları pgvector'a
yazıldığı anda filtrelenebilir hale gelir; **filtreleme katmanında kod değişikliği gerekmez.**

Üç çekince var:

1. **Agent değerleri bilmediği için altyapı boşta kalır.** §5'teki hardcoded örnek değerler
   güncellenmezse filtre teknik olarak çalışır ama agent onu doğru parametreyle çağırmaz.
2. **İki farklı filtreleme semantiği yan yana duruyor.** `makale_ara` `MetadataFilters` +
   `CONTAINS` kullanırken, `makaleleri_listele` ve `makale_sayisi` ham SQL `ILIKE` kullanır —
   ve ikisi aynı bile değil: `domain` için tam eşleşme kalıbı (`tools.py:641-643`,
   `params.append(domain)`), `source` için `%...%` kalıbı (`:644-646`, `:692-694`). Yani
   `domain="ai"` sorgusu `makale_ara`'da `ai_tech`'i **yakalar** (CONTAINS = substring),
   `makaleleri_listele`'de **yakalamaz**. Domain sayısı arttıkça bu tutarsızlık daha görünür
   hale gelecek.
3. **`CONTAINS` substring olduğu için domain adları birbirini kapsamamalı.** `ai` / `ai_tech`
   gibi ön ek ilişkisi olan adlar seçilirse filtre sessizce genişler. Yeni domain adları
   (`engineering`, `medicine` vb.) belirlenirken bu kısıt gözetilmeli.

**Yeni domain eklemek için gereken:** Filtreleme katmanında **hiçbir şey**. Gereken iş §5'te
(agent'ın değerleri bilmesi) ve yukarıdaki 2. maddede (üç tool'un filtreleme semantiğinin
birleştirilmesi).

---

## Yan bulgu: `VECTOR_TABLE_NAME` konfigürasyonu yarım

Madde 6'daki merkezileştirme sırasında tablo adı config'e alınmış:

```python
# config.py:52
VECTOR_TABLE_NAME = os.getenv("VECTOR_TABLE_NAME", "article_embeddings")
```

ve `main.py:97`'de `PGVectorStore.from_params(table_name=config.VECTOR_TABLE_NAME)` olarak
kullanılıyor. Ancak `tools.py`'daki **ham SQL'ler fiziksel tablo adını sabit yazıyor**:
`data_article_embeddings` (`tools.py:630, 678, 711, 815`; LlamaIndex `data_` ön eki ekler).
Yani `VECTOR_TABLE_NAME` değiştirilirse vektör yazma/okuma yeni tabloya gider ama listeleme,
sayım, chunk getirme ve link doğrulama eski tabloya bakmaya devam eder. Bu değişken bugün
**pratikte değiştirilemez** — ya `tools.py`'daki SQL'ler de config'ten türetilmeli ya da
değişkenin bu sınırı belgelenmeli.
