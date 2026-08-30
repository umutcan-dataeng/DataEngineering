 # golden set'i pgvector'da koşturur

"""
Golden set sorularını gerçek pgvector index'i üzerinde koşturur.

TASARIM NOTU: Bu modül main.py'yi import ETMEZ. Sebep: main.py import edildiği
anda FastAPI app, agent ve tüm tool'lar ayağa kalkar - eval'in hiçbirine
ihtiyacı yok. Burada sadece embed model + vector store + retriever kuruluyor.
Bu ayrım, ileride retrieval katmanını ayrı bir modüle taşırken de işe yarayacak.
"""

import json
import os
import sys
import psycopg2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import config

from llama_index.core import VectorStoreIndex, Settings


def _pg_baglanti_belirle() -> dict:
    """
    config.PG_BAGLANTI, main.py'nin konteyner-içi production varsayımıyla
    (host=pgvector) geliyor - bu doğru, dokunmuyoruz. Ama golden_eval genelde
    host makineden (pytest, elle script) çalıştırılır. /.dockerenv konteyner
    içinde olduğumuzu kesin olarak gösterir; yoksa host'tan çalışıyoruzdur ve
    Docker Compose'un dışa açtığı portu (5433) kullanmamız gerekir.

    TEST_DB_* değil, kasıtlı olarak ayrı EVAL_DB_* env değişkenleri kullanıyoruz:
    bu prod veritabanına (articles_vectordb) bağlanıyor, test şemasına değil.
    """
    if os.path.exists("/.dockerenv"):
        return dict(config.PG_BAGLANTI)

    override = dict(config.PG_BAGLANTI)
    override["host"] = os.getenv("EVAL_DB_HOST", "localhost")
    override["port"] = int(os.getenv("EVAL_DB_PORT", "5433"))
    return override


_PG_BAGLANTI = _pg_baglanti_belirle()

from llama_index.core.schema import QueryBundle
from llama_index.core.vector_stores.types import (
    MetadataFilters, MetadataFilter, FilterOperator, FilterCondition,
)
from llama_index.vector_stores.postgres import PGVectorStore
from llama_index.embeddings.google_genai import GoogleGenAIEmbedding

# C1: production'daki (tools.py) hybrid arama mantığını BİREBİR taklit etmek
# için doğrudan import ediyoruz - kopya kod tutmuyoruz, ikisi senkron kalsın
# diye. Dosyanın başındaki sys.path.insert zaten backend/ kökünü path'e
# eklemişti, tools.py oradan görünür.


from chat.retrieval import _sparse_ara, _rrf_birlestir, _rerank_ile_sirala, RERANK_ESIK
from core.domains import (
    domain_hibrit_ayarini_getir, domain_rerank_ayarini_getir, domain_esigini_getir,
    domain_esiklerini_yukle,
)
from core import db as _db_modul
_db_modul.PG_BAGLANTI = _PG_BAGLANTI


# main.py'nin startup event'i domain_esiklerini_yukle()'yi çağırıp
# _domain_hibrit_cache/_domain_esikleri_cache'i doldurur - bu script main.py'yi
# import ETMEDİĞİ için (tasarım gereği) o cache boş kalır. Burada MANUEL olarak
# bir kez çağırıyoruz ki domain_hibrit_ayarini_getir() production'daki gerçek
# domains.yml değerlerini (hibrit_kullan) görsün, VARSAYILAN_HIBRIT'e düşmesin.
domain_esiklerini_yukle()


# --- Tekil kurulum (modül seviyesinde, her soruda tekrar kurulmasın) ---

Settings.embed_model = GoogleGenAIEmbedding(
    model_name=config.GEMINI_EMBED_MODEL,
    api_key=config.GEMINI_API_KEY,
)

_vector_store = PGVectorStore.from_params(
    host=_PG_BAGLANTI["host"],
    port=_PG_BAGLANTI["port"],
    database=_PG_BAGLANTI["dbname"],
    user=_PG_BAGLANTI["user"],
    password=_PG_BAGLANTI["password"],
    table_name=config.VECTOR_TABLE_NAME,
    embed_dim=config.GEMINI_EMBED_DIM,
)
_index = VectorStoreIndex.from_vector_store(_vector_store)

EMBED_CACHE_VERSIYON = config.GEMINI_EMBED_MODEL


# --- Embedding cache ---

def _cache_getir(anahtar: str):
    """
    genel_cache tablosundan embedding okur. tools.py'deki cache_ile_calistir
    ile aynı tabloyu kullanıyoruz ama o async olduğu için burada sync
    bir eşdeğerini yazıyoruz.
    """
    conn = psycopg2.connect(**_PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("SELECT deger FROM genel_cache WHERE anahtar = %s", (anahtar,))
    satir = cur.fetchone()
    cur.close()
    conn.close()
    return json.loads(satir[0]) if satir else None


def _cache_kaydet(anahtar: str, embedding: list[float]):
    conn = psycopg2.connect(**_PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO genel_cache (anahtar, deger) VALUES (%s, %s) "
        "ON CONFLICT (anahtar) DO NOTHING",
        (anahtar, json.dumps(embedding)),
    )
    conn.commit()
    cur.close()
    conn.close()


def soru_embed(soru_id: str, soru: str) -> list[float]:
    """
    Soru embedding'ini cache'ler.

    NEDEN: golden set soruları SABİT. Cache olmadan her eval koşumu 80 embedding
    çağrısı yer; günde 5 koşum = 400 çağrı, Gemini RPD'nin neredeyse tamamı.
    Cache anahtarına model adını koyuyoruz ki model değişince otomatik
    invalidate olsun (A1'deki embed_model_version ile aynı mantık).
    """
    anahtar = f"eval_embed:{EMBED_CACHE_VERSIYON}:{soru_id}"
    mevcut = _cache_getir(anahtar)
    if mevcut is not None:
        return mevcut

    vektor = Settings.embed_model.get_query_embedding(soru)
    _cache_kaydet(anahtar, vektor)
    return vektor



_hyde_llm = None


def _hyde_hipotetik_cevap_uret(soru: str) -> str:
    """
    HyDE (Gao et al., 2022): sorunun kendi embedding'i yerine, LLM'in ürettiği
    HİPOTETİK bir cevabın embedding'i kullanılır. Amaç soru-cümlesi ile
    cevap-paragrafı arasındaki biçim farkını kapatmak - embedding modelleri
    genelde "cevaba benzer metin" ile "gerçek cevap" arasında, "soru" ile
    "gerçek cevap" arasındakinden daha güçlü bir benzerlik sinyali üretiyor.

    Cevabın DOĞRU olması ÖNEMLİ DEĞİL (orijinal makalenin kendi vurgusu) -
    önemli olan biçim/terminoloji benzerliği. temperature=0.3 (0 değil) bilerek
    seçildi - modelin "bilmiyorum" deyip kısa geçmesini önlemek için hafif
    çeşitlilik veriyor.
    """
    from llama_index.llms.google_genai import GoogleGenAI
    global _hyde_llm
    if _hyde_llm is None:
        _hyde_llm = GoogleGenAI(model=config.GEMINI_MODEL, api_key=config.GEMINI_API_KEY, temperature=0.3)
    prompt = (
        "Aşağıdaki soruya, bu konuda bir akademik makale ya da haber metninde "
        "geçebilecek şekilde, bilgilendirici bir paragraf yaz (2-4 cümle). "
        "Cevabın kesin doğru olması gerekmiyor, önemli olan gerçek bir kaynak "
        "metninin biçimine ve terminolojisine benzemesi.\n\nSoru: " + soru
    )
    return str(_hyde_llm.complete(prompt)).strip()

# --- Retrieval ---

def retrieve_et(
    soru_id: str,
    soru: str,
    domain: str = None,
    source: str = None,
    dal: str = None,
    top_k: int = 10,
    esik: float | None = None,
    hibrit: bool | None = False,
    rerank: bool | None = False,
    hyde: bool = False,
    rrf_aday_sayisi: int = 20,
    metin_de_dondur: bool = False,
) -> tuple[list[str], list[float]] | tuple[list[str], list[float], list[str]]:
    """
    tools.py'deki makale_ara ile AYNI mantığı uygular, parametreleri dışarıdan
    alır (eşik/top_k sweep'i mümkün olsun diye).

    hibrit/rerank=False: kapalı (tüm sorularda).
    hibrit/rerank=True: açık, ZORLA (tüm sorularda).
    hibrit/rerank=None: OTOMATİK - domains.yml'deki hibrit_kullan/rerank_kullan
    bayrağına göre domain başına karar (tools.py'deki makale_ara ile BİREBİR
    aynı mantık, C1 ve C2 kalibrasyonu).

    Rerank, hem dense-only hem hibrit YOLUNDA da uygulanabilir - tools.py'deki
    makale_ara ile aynı sırada: adaylar toplanır (dense veya dense+RRF), SONRA
    top_k'ya kırpmadan ÖNCE rerank uygulanır, EN SON top_k'ya kırpılır.

    Döndürür: (link_listesi, skor_listesi) - sıralı, chunk seviyesinde.
    """
    if hibrit is None:
        hibrit = domain_hibrit_ayarini_getir(domain) if domain else False
    if rerank is None:
        rerank = domain_rerank_ayarini_getir(domain) if domain else False
    # DÜZELTME (bos_donme_orani=0.0 bulgusu): esik ÖNCEDEN sabit 0.5
    # varsayılandı, domain fark etmeksizin - production'daki gerçek
    # domain_esigini_getir çağrısı hiç yapılmıyordu (ai_tech'in kalibre
    # edilmiş 0.6'sı yerine hep 0.5 kullanılıyordu). None -> domain-özel
    # otomatik çözümleme; esik_sweep.py'nin ESIK=0.0 (ham skor toplama)
    # kullanımı BOZULMUYOR çünkü 0.0, None değil, olduğu gibi kalıyor.
    if esik is None:
        esik = domain_esigini_getir(domain)

    filtreler = []
    if domain:
        filtreler.append(MetadataFilter(key="domain", value=domain, operator=FilterOperator.EQ))
    if source:
        filtreler.append(MetadataFilter(key="source", value=source, operator=FilterOperator.CONTAINS))
    if dal:
        filtreler.append(MetadataFilter(key="dal", value=dal, operator=FilterOperator.EQ))
    metadata_filters = (
        MetadataFilters(filters=filtreler, condition=FilterCondition.AND)
        if filtreler else None
    )

        # HyDE aktifse dense embedding hipotetik cevaptan üretilir, ama sparse/BM25
    # arama (_sparse_ara) hâlâ ORİJİNAL soru metnini kullanır - HyDE sadece
    # dense tarafı etkiler, RRF birleşimi bozulmaz.
    embed_metni = _hyde_hipotetik_cevap_uret(soru) if hyde else soru
    embed_cache_id = f"{soru_id}:hyde" if hyde else soru_id
    bundle = QueryBundle(query_str=soru, embedding=soru_embed(embed_cache_id, embed_metni))
    aday_sayisi = rrf_aday_sayisi if (hibrit or rerank) else top_k

    retriever = _index.as_retriever(similarity_top_k=aday_sayisi, filters=metadata_filters)
    dense_nodes = retriever.retrieve(bundle)
    dense_node_id_sirali = [n.node_id for n in dense_nodes]
    dense_node_haritasi = {n.node_id: n for n in dense_nodes}

    if not hibrit:
        # --- Dense-only aday havuzu ---
        if not dense_node_id_sirali:
            return [], []
        en_iyi_skor = max(n.score for n in dense_nodes)
        if en_iyi_skor < esik:
            return [], []
        rrf_skorlari = None
        rrf_sirali_id_ler = dense_node_id_sirali
        ek_node_verileri = {}
    else:
        # --- Hibrit aday havuzu (C1) ---
        sparse_node_id_sirali = _sparse_ara(soru, top_k=rrf_aday_sayisi, domain=domain, source=source, dal=dal)
        if not dense_node_id_sirali and not sparse_node_id_sirali:
            return [], []

        rrf_skorlari = _rrf_birlestir(dense_node_id_sirali, sparse_node_id_sirali)
        rrf_sirali_id_ler = sorted(rrf_skorlari, key=lambda nid: rrf_skorlari[nid], reverse=True)

        eksik_node_idler = [nid for nid in rrf_sirali_id_ler if nid not in dense_node_haritasi]
        ek_node_verileri = {}
        if eksik_node_idler:
            conn = psycopg2.connect(**_PG_BAGLANTI)
            cur = conn.cursor()
            cur.execute(
                "SELECT node_id, text, metadata_ FROM data_article_embeddings WHERE node_id = ANY(%s)",
                (eksik_node_idler,),
            )
            satirlar = cur.fetchall()
            cur.close()
            conn.close()
            for node_id, text, metadata in satirlar:
                ek_node_verileri[node_id] = {"text": text, "metadata": metadata}

    # --- C2: Rerank (opsiyonel) ---
        # --- C2: Rerank (opsiyonel) ---
    if rerank:
        aday_listesi = []
        for node_id in rrf_sirali_id_ler:
            if node_id in dense_node_haritasi:
                n = dense_node_haritasi[node_id]
                aday_listesi.append({"node_id": node_id, "text": n.text})
            elif node_id in ek_node_verileri:
                aday_listesi.append({"node_id": node_id, "text": ek_node_verileri[node_id]["text"]})
        siralanmis = _rerank_ile_sirala(soru, aday_listesi)
        rrf_sirali_id_ler = [a["node_id"] for a in siralanmis]

        # tools.py'deki makale_ara ile AYNI düzeltme: sparse-only node'ların
        # rerank_skoru'nu ek_node_verileri'ne geri yazıyoruz.
        for a in siralanmis:
            if a["node_id"] in ek_node_verileri:
                ek_node_verileri[a["node_id"]]["rerank_skoru"] = a["rerank_skoru"]


    linkler, skorlar, metinler = [], [], []
    for node_id in rrf_sirali_id_ler[:top_k]:
        if node_id in dense_node_haritasi:
            node = dense_node_haritasi[node_id]
            if node.score is None or node.score < esik:
                continue
            linkler.append(node.metadata.get("link"))
            # DÜZELTME (esik_sweep bulgusu): production'daki (makale_ara) esik
            # GATE'i HER ZAMAN dense cosine skoruna (node.score) karşı çalışıyor -
            # hibrit modda bile; rrf_skorlari SADECE sıralama için var, eşik
            # kıyaslaması için değil. Önceden buraya rrf_skorlari yazılıyordu -
            # hibrit domain'lerde (engineering/tip) dışarı sızan "skorlar" RRF
            # ölçeğinde (çok küçük) geliyordu, esik_sweep.py bunu 0.3-0.8
            # cosine-ölçekli adaylarla karşılaştırınca anlamsız sonuç üretiyordu.
            # Artık HER ZAMAN node.score (cosine) dönüyor - production'ın
            # GERÇEKTEN filtrelediği değerle tutarlı.
            skorlar.append(round(float(node.score), 6))
            metinler.append(node.text)
        else:
            veri = ek_node_verileri.get(node_id) or {}
            # DÜZELTME: tools.py'deki makale_ara ile AYNI - sparse-only node'lar
            # artık eşiksiz geçmiyor.
            if rerank:
                rerank_skoru = veri.get("rerank_skoru")
                if rerank_skoru is None or rerank_skoru < RERANK_ESIK:
                    continue
            else:
                continue
            meta = veri.get("metadata") or {}
            linkler.append(meta.get("link"))
            skor_kaynagi = rrf_skorlari[node_id] if rrf_skorlari is not None else 0.0
            skorlar.append(round(float(skor_kaynagi), 6))
            metinler.append(veri.get("text", ""))

    # metin_de_dondur=True: faithfulness_run.py cevap ÜRETMEK için gerçek
    # chunk metnine ihtiyaç duyuyor - mevcut (linkler, skorlar) çağıranları
    # (run_eval.py, esik_sweep.py) BOZMAMAK için varsayılan hâlâ 2-tuple,
    # sadece bu bayrak açıkken 3-tuple dönüyor.
    if metin_de_dondur:
        return linkler, skorlar, metinler
    return linkler, skorlar


def golden_set_yukle(yol: str) -> list[dict]:
    """JSONL okur. Boş satırları ve # ile başlayan yorum satırlarını atlar."""
    kayitlar = []
    with open(yol, "r", encoding="utf-8") as f:
        for satir_no, satir in enumerate(f, start=1):
            satir = satir.strip()
            if not satir or satir.startswith("#"):
                continue
            try:
                kayitlar.append(json.loads(satir))
            except json.JSONDecodeError as e:
                raise ValueError(f"{yol}:{satir_no} geçersiz JSON -> {e}")
    return kayitlar


def golden_set_kostur(
    kayitlar: list[dict],
    top_k: int = 10,
    esik: float | None = None,
    ilerleme: bool = True,
    domain_filtresi_uygula: bool = True,
    hibrit: bool | None = False,
    rerank: bool | None = False,
    hyde: bool = False,
) -> list[dict]:
    """
    Her soruyu retrieve edip sonucu metrics.py'nin beklediği şekle getirir.

    domain_filtresi_uygula=False: golden set kayıtlarındaki 'domain' alanı
    YOK SAYILIR, filtresiz (karma korpus) retrieval yapılır.

    hibrit=True (C1): dense + BM25/RRF. B4-4'te dense-only'nin özel terim
    içeren sorularda çöktüğü ölçüldü (engineering recall@5 ~0.067) - bu
    bayrak, aynı golden set'leri hibrit modda koşup öncesi/sonrasını
    karşılaştırmayı sağlıyor.
    """
    sonuclar = []
    toplam = len(kayitlar)
    for i, kayit in enumerate(kayitlar, start=1):
        linkler, skorlar = retrieve_et(
            soru_id=kayit["id"],
            soru=kayit["soru"],
            domain=(kayit.get("domain") if domain_filtresi_uygula else None),
            dal=(kayit.get("dal") if domain_filtresi_uygula else None),
            top_k=top_k,
            esik=esik,
            hibrit=hibrit,
            rerank=rerank,
            hyde=hyde,
        )
        sonuclar.append({
            "id": kayit["id"],
            "soru": kayit["soru"],
            "tip": kayit.get("tip", "semantic"),
            "beklenen_linkler": kayit.get("beklenen_linkler", []),
            "donen_linkler": linkler,
            "skorlar": skorlar,
        })
        if ilerleme:
            print(f"  [{i}/{toplam}] {kayit['id']} -> {len(linkler)} sonuç", flush=True)
    return sonuclar