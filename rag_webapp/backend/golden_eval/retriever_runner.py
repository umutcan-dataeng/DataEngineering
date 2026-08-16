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

import config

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
import tools as _tools_modul

from tools import _sparse_ara, _rrf_birlestir

# _sparse_ara, tools.py'nin KENDİ pgvector_sorgula'sını (dolayısıyla tools.py'nin
# PG_BAGLANTI'sını, host="pgvector") kullanıyor. Bu, container-içi doğru ama
# host'tan (bu script'in genelde çalıştığı yer) "pgvector" hostname'i çözülemez.
# _PG_BAGLANTI zaten host/container ayrımını doğru yapıyor (yukarıda tanımlı) -
# tools modülünün bağlantısını bu process içinde SÜREÇ-YEREL olarak override
# ediyoruz. Bu, sadece bu Python process'ini etkiler - production'daki
# rag-backend container'ı kendi ayrı process'inde çalışır, dokunulmaz.
_tools_modul.PG_BAGLANTI = _PG_BAGLANTI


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


# --- Retrieval ---

def retrieve_et(
    soru_id: str,
    soru: str,
    domain: str = None,
    source: str = None,
    top_k: int = 10,
    esik: float = 0.5,
    hibrit: bool = False,
    rrf_aday_sayisi: int = 20,
) -> tuple[list[str], list[float]]:
    """
    tools.py'deki makale_ara ile AYNI mantığı uygular, parametreleri dışarıdan
    alır (eşik/top_k sweep'i mümkün olsun diye).

    hibrit=False (varsayılan): eski davranış, dense-only + max-skor eşiği.
    hibrit=True: C1 - dense + BM25(tsvector), RRF ile birleştirilir, sıralama
    RRF'ye göre yapılır ama ELEME hâlâ dense'in kendi cosine skoruna göre
    (tools.py'deki makale_ara ile AYNI mantık - RRF skoru ile domains.yml
    eşikleri FARKLI ölçekte, eşik RRF'ye uygulanamaz).

    Döndürür: (link_listesi, skor_listesi) - sıralı, chunk seviyesinde.
    hibrit=True iken skor_listesi RRF skorlarını taşır (loglama/detay amaçlı,
    eşik karşılaştırmasında kullanılmaz).
    """
    filtreler = []
    if domain:
        filtreler.append(MetadataFilter(key="domain", value=domain, operator=FilterOperator.EQ))
    if source:
        filtreler.append(MetadataFilter(key="source", value=source, operator=FilterOperator.CONTAINS))
    metadata_filters = (
        MetadataFilters(filters=filtreler, condition=FilterCondition.AND)
        if filtreler else None
    )

    bundle = QueryBundle(query_str=soru, embedding=soru_embed(soru_id, soru))

    if not hibrit:
        retriever = _index.as_retriever(similarity_top_k=top_k, filters=metadata_filters)
        nodes = retriever.retrieve(bundle)

        if not nodes:
            return [], []

        en_iyi_skor = max(n.score for n in nodes)
        if en_iyi_skor < esik:
            return [], []

        linkler, skorlar = [], []
        for n in nodes:
            if n.score < esik:
                continue
            linkler.append(n.metadata.get("link"))
            skorlar.append(round(float(n.score), 4))
        return linkler, skorlar

    # --- Hibrit yol (C1) ---
    retriever = _index.as_retriever(similarity_top_k=rrf_aday_sayisi, filters=metadata_filters)
    dense_nodes = retriever.retrieve(bundle)
    dense_node_id_sirali = [n.node_id for n in dense_nodes]
    dense_node_haritasi = {n.node_id: n for n in dense_nodes}

    sparse_node_id_sirali = _sparse_ara(soru, top_k=rrf_aday_sayisi, domain=domain, source=source)

    if not dense_node_id_sirali and not sparse_node_id_sirali:
        return [], []

    rrf_skorlari = _rrf_birlestir(dense_node_id_sirali, sparse_node_id_sirali)
    rrf_sirali_id_ler = sorted(rrf_skorlari, key=lambda nid: rrf_skorlari[nid], reverse=True)

    # Sparse-only node'lar için metadata DB'den ayrıca çekilmeli
    eksik_node_idler = [nid for nid in rrf_sirali_id_ler if nid not in dense_node_haritasi]
    ek_node_verileri = {}
    if eksik_node_idler:
        conn = psycopg2.connect(**_PG_BAGLANTI)
        cur = conn.cursor()
        cur.execute(
            "SELECT node_id, metadata_ FROM data_article_embeddings WHERE node_id = ANY(%s)",
            (eksik_node_idler,),
        )
        satirlar = cur.fetchall()
        cur.close()
        conn.close()
        for node_id, metadata in satirlar:
            ek_node_verileri[node_id] = metadata

    linkler, skorlar = [], []
    for node_id in rrf_sirali_id_ler[:top_k]:
        if node_id in dense_node_haritasi:
            node = dense_node_haritasi[node_id]
            # tools.py'deki makale_ara ile AYNI mantık: skor None İSE de ele.
            # Önceki hali (None ise geçir) production'la ters yönde çalışıyordu.
            if node.score is None or node.score < esik:
                continue
            linkler.append(node.metadata.get("link"))
            skorlar.append(round(float(rrf_skorlari[node_id]), 6))
        else:
            meta = ek_node_verileri.get(node_id) or {}
            linkler.append(meta.get("link"))
            skorlar.append(round(float(rrf_skorlari[node_id]), 6))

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
    esik: float = 0.5,
    ilerleme: bool = True,
    domain_filtresi_uygula: bool = True,
    hibrit: bool = False,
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
            top_k=top_k,
            esik=esik,
            hibrit=hibrit,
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