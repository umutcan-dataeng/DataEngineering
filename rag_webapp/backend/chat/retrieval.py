import re
import logging

from core import db

_logger = logging.getLogger(__name__)


def _tsquery_or_olustur(sorgu: str) -> str | None:
    """
    C1 canlı testinde bulundu: plainto_tsquery TÜM kelimeleri AND ile
    birleştirir. Sistem Türkçe sorgu + İngilizce korpus (to_tsvector('english',
    ...)) kombinasyonu kullanıyor - sorgudaki HERHANGİ bir Türkçe kelime
    ("davranış", "yöntem") korpusta hiç geçmediği için AND koşulu SESSİZCE
    sıfır sonuç döndürüyordu (canlıda doğrulandı: "OpenCodeReview deterministik
    davranış yö..." sorgusunda sparse=0, oysa "opencodereview" tek başına
    kesin eşleşirdi).

    Çözüm: kelimeleri OR (|) ile birleştiriyoruz. Sadece gerçekten eşleşen
    kelimeler (teknik terim, İngilizce) katkı sağlıyor; eşleşmeyen Türkçe
    kelimeler sorguyu bozmadan sessizce yok sayılıyor. ts_rank_cd zaten daha
    fazla kelime eşleşen dokümanı daha yüksek puanlıyor, OR'a geçmek ayrım
    gücünü kaybettirmiyor.

    \\w+ ile YALNIZCA alfanümerik kelimeler çıkarılıyor - tsquery özel
    operatör karakterleri (&, |, !, (, ), :, *) kullanıcı girdisinden asla
    sızmaz, syntax hatası riski yok.
    """
    kelimeler = re.findall(r"\w+", sorgu, flags=re.UNICODE)
    if not kelimeler:
        return None
    return " | ".join(kelimeler)

# Faz C-revize: golden_eval/retriever_runner.py (eval harness) bu sabiti
# import ediyor - production ile eval'in AYNI eşiği kullanması gerekiyor,
# iki ayrı dosyada kopya tanımlı kalırsa biri değişip diğeri unutulabilirdi.
RERANK_ESIK = 0.3

_reranker = None



def _reranker_yukle():
    """
    C2: bge-reranker-v2-m3'ü İLK kullanımda yükler (lazy), sonra bellekte
    tutar - tıpkı Settings.embed_model gibi tekrar tekrar yüklenmesin diye.
    Modül import edilir edilmez yüklenmiyor: pytest gibi context'lerde
    chat.retrieval import edilince gereksiz 1.1GB model yüklenmesin.

    device: CrossEncoder(device=None) zaten torch.cuda.is_available()'a göre
    OTOMATİK seçim yapıyor - burada elle kontrol edip LOGLUYORUZ ki hangi
    device'ta çalıştığı production log'larında tahmin değil, gözle görülür
    olsun (Faz C-revize'de CPU'da ~1dk/soru gecikme ölçülmüştü).
    """
    global _reranker
    if _reranker is None:
        import torch
        from sentence_transformers import CrossEncoder
        device = "cuda" if torch.cuda.is_available() else "cpu"
        print(f"[RERANKER] bge-reranker-v2-m3 yükleniyor (device={device})...")
        _reranker = CrossEncoder("BAAI/bge-reranker-v2-m3", max_length=512, device=device)
        print("[RERANKER] Yüklendi.")
    return _reranker


def _rerank_ile_sirala(sorgu: str, adaylar: list[dict]) -> list[dict]:
    """
    C2: adaylar listesini ([{'node_id':..., 'text':...}, ...]) cross-encoder
    skoruna göre yeniden sıralar. compute_score, (soru, metin) çiftleri alır,
    normalize=True ile 0-1 aralığında sigmoid skoru döner - RRF/cosine
    skorlarıyla KARIŞTIRILMAZ, sadece bu fonksiyonun kendi içinde sıralamak
    için kullanılır.

    max_length=512 (token): chunk metni bundan uzunsa CrossEncoder kendi
    içinde kırpar - B4'te full_paper chunk_size=1024 idi, bu üstünde bir
    miktar bilgi kaybı olabilir ama reranking için genelde ilk birkaç
    cümle yeterli sinyal verir (literatürdeki genel gözlem).
    """
    if not adaylar:
        return adaylar
    reranker = _reranker_yukle()
    ciftler = [[sorgu, a["text"][:2000]] for a in adaylar]
    skorlar = reranker.predict(ciftler)
    for aday, skor in zip(adaylar, skorlar):
        aday["rerank_skoru"] = float(skor)
    return sorted(adaylar, key=lambda a: a["rerank_skoru"], reverse=True)


def _extra_ayristir(meta: dict) -> dict:
    """
    Node metadata'sındaki 'extra' JSON string'ini güvenle sözlüğe çevirir -
    RSS/arXiv kaynaklı satırlarda extra farklı alanlar taşıyabilir ya da hiç
    yoktur, bozuk/eksik veri sessizce boş sözlük döner, hata fırlatmaz.
    """
    import json as json_lib
    ham = meta.get("extra")
    if not ham:
        return {}
    try:
        return json_lib.loads(ham)
    except (json_lib.JSONDecodeError, TypeError):
        return {}


def _sparse_ara(sorgu: str, top_k: int, domain: str = None, source: str = None, dal: str = None) -> list:
    """
    C1: BM25 tabanlı (tsvector) arama. Dense (embedding) aramanın kaçırdığı
    özel isim/nadir terim eşleşmelerini yakalamak için var.
    """
    tsquery_str = _tsquery_or_olustur(sorgu)
    if not tsquery_str:
        return []

    sql = """
        SELECT id, node_id, ts_rank_cd(text_search, to_tsquery('english', %s)) AS skor
        FROM data_article_embeddings
        WHERE text_search @@ to_tsquery('english', %s)
    """
    params = [tsquery_str, tsquery_str]

    if domain:
        sql += " AND metadata_->>'domain' = %s"
        params.append(domain)
    if source:
        sql += " AND metadata_->>'source' ILIKE %s"
        params.append(f"%{source}%")
    if dal:
        sql += " AND metadata_->>'dal' = %s"
        params.append(dal)

    sql += " ORDER BY skor DESC LIMIT %s"
    params.append(top_k)

    satirlar = db.pgvector_sorgula(sql, tuple(params))
    # RRF birleştirmesi node_id (UUID string) üzerinden yapılacak - dense
    # tarafın (LlamaIndex retriever) NodeWithScore.node_id ile aynı anahtar
    # uzayında olması gerekiyor. bigint id sadece SQL sorgusu içinde ara
    # değer, dışarıya sızmıyor.
    return [node_id for _, node_id, _ in satirlar]


def _rrf_birlestir(
    dense_id_sirali: list,
    sparse_id_sirali: list,
    k: int = 60,
) -> dict:
    """
    C1: Reciprocal Rank Fusion. İki ayrı SIRALI id listesini (dense'in
    node.id'leri, sparse'ın id'leri) tek bir RRF skoruna indirger.

    k=60: araştırma literatüründe standartlaşmış sabit (RRF orijinal makalesi).
    Skorları DEĞİL, SIRALARI kullanıyoruz - dense'in cosine skoru (0-1) ile
    sparse'ın ts_rank_cd skoru (farklı, sınırsız ölçek) doğrudan toplanamaz.

    Dönüş: {id: rrf_skoru} - id bazında toplam RRF puanı, DESC sıralı değil
    (çağıran taraf sort eder).
    """
    rrf_skorlari: dict = {}

    for sira, item_id in enumerate(dense_id_sirali, start=1):
        rrf_skorlari[item_id] = rrf_skorlari.get(item_id, 0.0) + 1.0 / (k + sira)

    for sira, item_id in enumerate(sparse_id_sirali, start=1):
        rrf_skorlari[item_id] = rrf_skorlari.get(item_id, 0.0) + 1.0 / (k + sira)

    return rrf_skorlari


def makale_ara(sorgu: str, domain: str = None, source: str = None, dal: str = None) -> list[dict]:
    """
    Kullanıcı bir KONU sorduğunda kullanılır ("X hakkında ne var", "Y ile ilgili haber var mı").
    Tarih veya sayı bazlı listeleme için DEĞİL, konu bazlı arama için kullanılır.

    C1: Artık HYBRID (dense + sparse/BM25, RRF ile birleştirilmiş). B4-4'te
    ölçüldü: dense-only, özel isim/nadir terim içeren sorularda (engineering
    domain) recall@5 ~0.067'ye düşüyordu - embedding "genel tema" yakalıyor
    ama "OpenCodeReview", "N2NMatcher" gibi tam terimleri ayırt edemiyordu.
    BM25/tsvector bu terimleri KESİN eşleştirir, RRF ikisini birleştirir.

    sorgu: aranacak konu/soru (Türkçe veya İngilizce olabilir)
    domain: opsiyonel, belirli bir alana filtrelemek için (örn. "ai_tech")
    source: opsiyonel, belirli bir kaynağa filtrelemek için (örn. "techcrunch", "arstechnica")
    dal: opsiyonel, mühendislik alt-dalına filtrelemek için (örn. "insaat",
    "biyomedikal", "yazilim"). Şu an yalnızca domain="engineering"
    makalelerinde doludur; diğer domain'lerde boş/None'dır.
    """
    from core.vector import index
    from llama_index.core.vector_stores.types import (
        MetadataFilters, MetadataFilter, FilterOperator, FilterCondition,
    )
    from core import state as core_state
    from core import domains as core_domains
    from core import config

    # D1: kullanıcının seçtiği domain, agent'ın verdiği domain parametresinin
    # ÜSTÜNE yazılır - agent'ın kararına güvenilmez, kod seviyesinde zorlanır.
    _zorlanan_domain = core_state._aktif_domain.get()
    if _zorlanan_domain:
        domain = _zorlanan_domain

    filtreler = [
        # GÜVENLİK: kişisel belgeler makale_ara'ya (genel arama) HİÇBİR ZAMAN
        # girmez - domain seçili olsun olmasın koşulsuz uygulanır.
        MetadataFilter(key="domain", value=config.KISISEL_BELGE_DOMAIN_ISARETI, operator=FilterOperator.NE),
    ]
    if domain:
        filtreler.append(MetadataFilter(key="domain", value=domain, operator=FilterOperator.EQ))
    if source:
        filtreler.append(MetadataFilter(key="source", value=source, operator=FilterOperator.CONTAINS))
    if dal:
        filtreler.append(MetadataFilter(key="dal", value=dal, operator=FilterOperator.EQ))

    metadata_filters = MetadataFilters(filters=filtreler, condition=FilterCondition.AND)

    TOP_K = 8
    RRF_ADAY_SAYISI = 20
    # RERANK_ESIK artık modül seviyesinde tanımlı (dosyanın başında) - burada
    # tekrar tanımlanmıyor, Python scoping ile fonksiyon içinden görünür.

    # C1 kalibrasyonu: hibrit HER domain'de iyileşme getirmiyor. Karar artık
    # domains.yml'deki hibrit_kullan bayrağından okunuyor - domain
    # verilmemişse GÜVENLİ tarafa (dense-only) düşülür.
    hibrit_uygula = core_domains.domain_hibrit_ayarini_getir(domain) if domain else False

    retriever = index.as_retriever(similarity_top_k=RRF_ADAY_SAYISI, filters=metadata_filters)
    dense_nodes = retriever.retrieve(sorgu)
    dense_node_id_sirali = [n.node_id for n in dense_nodes]
    dense_node_haritasi = {n.node_id: n for n in dense_nodes}

    if not hibrit_uygula:
        rrf_skorlari = None
        rrf_sirali_id_ler = dense_node_id_sirali[:RRF_ADAY_SAYISI]
        ek_node_verileri = {}
        sparse_node_id_sirali = []
    else:
        sparse_node_id_sirali = _sparse_ara(sorgu, top_k=RRF_ADAY_SAYISI, domain=domain, source=source, dal=dal)

        if not dense_node_id_sirali and not sparse_node_id_sirali:
            _logger.info("sorgu=%r filtre_domain=%s filtre_source=%s dense=0 sparse=0 -> hiç sonuç yok",
                          sorgu[:40], domain, source)
            return []

        rrf_skorlari = _rrf_birlestir(dense_node_id_sirali, sparse_node_id_sirali)
        rrf_sirali_id_ler = sorted(rrf_skorlari, key=lambda nid: rrf_skorlari[nid], reverse=True)

        eksik_node_idler = [nid for nid in rrf_sirali_id_ler if nid not in dense_node_haritasi]
        ek_node_verileri = {}
        if eksik_node_idler:
            satirlar = db.pgvector_sorgula(
                "SELECT node_id, text, metadata_ FROM data_article_embeddings WHERE node_id = ANY(%s)",
                (eksik_node_idler,),
            )
            for node_id, text, metadata in satirlar:
                ek_node_verileri[node_id] = {"text": text, "metadata": metadata}

    if not dense_node_id_sirali and not sparse_node_id_sirali:
        _logger.info("sorgu=%r filtre_domain=%s filtre_source=%s dense=0 sparse=0 -> hiç sonuç yok",
                      sorgu[:40], domain, source)
        return []

    # --- C2: Rerank (opsiyonel, domain bazlı) ---
    rerank_uygula = core_domains.domain_rerank_ayarini_getir(domain) if domain else False
    if rerank_uygula:
        aday_listesi = []
        for node_id in rrf_sirali_id_ler:
            if node_id in dense_node_haritasi:
                n = dense_node_haritasi[node_id]
                aday_listesi.append({"node_id": node_id, "text": n.text})
            elif node_id in ek_node_verileri:
                aday_listesi.append({"node_id": node_id, "text": ek_node_verileri[node_id]["text"]})
        siralanmis = _rerank_ile_sirala(sorgu, aday_listesi)
        rrf_sirali_id_ler = [a["node_id"] for a in siralanmis]

        for a in siralanmis:
            if a["node_id"] in ek_node_verileri:
                ek_node_verileri[a["node_id"]]["rerank_skoru"] = a["rerank_skoru"]

    _esik_cache = {}
    sonuclar = []
    elenen = 0

    for node_id in rrf_sirali_id_ler[:TOP_K]:
        if node_id in dense_node_haritasi:
            node = dense_node_haritasi[node_id]
            meta = node.metadata
            node_domain = meta.get("domain") or domain
            if node_domain not in _esik_cache:
                _esik_cache[node_domain] = core_domains.domain_esigini_getir(node_domain)
            esik = _esik_cache[node_domain]

            if node.score is None or node.score < esik:
                elenen += 1
                continue

            extra_verisi = _extra_ayristir(meta)
            if extra_verisi.get("geri_cekildi_mi") is True:
                elenen += 1
                continue

            kanit_notu = ""
            study_type = extra_verisi.get("study_type")
            if study_type and study_type != "bilinmiyor":
                kanit_notu = f"[Kanıt türü: {study_type}] "

            sonuclar.append({
                "title": meta.get("title"),
                "link": meta.get("link"),
                "published_at": meta.get("published_at"),
                "domain": meta.get("domain"),
                "source": meta.get("source"),
                "dal": meta.get("dal"),
                "icerik_ozeti": kanit_notu + node.text[:1500],
            })
        else:
            veri = ek_node_verileri.get(node_id)
            if not veri:
                continue
            if rerank_uygula:
                rerank_skoru = veri.get("rerank_skoru")
                if rerank_skoru is None or rerank_skoru < RERANK_ESIK:
                    elenen += 1
                    continue
            else:
                elenen += 1
                continue

            meta = veri["metadata"] or {}

            extra_verisi = _extra_ayristir(meta)
            if extra_verisi.get("geri_cekildi_mi") is True:
                elenen += 1
                continue

            kanit_notu = ""
            study_type = extra_verisi.get("study_type")
            if study_type and study_type != "bilinmiyor":
                kanit_notu = f"[Kanıt türü: {study_type}] "

            sonuclar.append({
                "title": meta.get("title"),
                "link": meta.get("link"),
                "published_at": meta.get("published_at"),
                "domain": meta.get("domain"),
                "source": meta.get("source"),
                "dal": meta.get("dal"),
                "icerik_ozeti": kanit_notu + veri["text"][:1500],
            })

    rrf_toplam = len(rrf_skorlari) if rrf_skorlari is not None else len(dense_node_id_sirali)
    _logger.info(
        "sorgu=%r filtre_domain=%s hibrit=%s rerank=%s dense=%d sparse=%d "
        "rrf_toplam=%d geçen=%d elenen=%d eşikler=%s",
        sorgu[:40], domain, hibrit_uygula, rerank_uygula,
        len(dense_node_id_sirali), len(sparse_node_id_sirali),
        rrf_toplam, len(sonuclar), elenen, _esik_cache,
    )
    return sonuclar


def makaleleri_listele(
    n: int = None,
    tarih_baslangic: str = None,
    tarih_bitis: str = None,
    domain: str = None,
    source: str = None,
) -> list[dict]:
    """
    Makaleleri kronolojik olarak listeler. "Son N makale", belirli tarih/tarih aralığı,
    veya belirli kaynak/domain filtresi için kullanılır. Konu bazlı arama için DEĞİL.

    GÜVENLİK SINIRI: n hiç verilmezse MAKS_SONUC'a zorlanır - tarih aralığı
    verilmiş olsa bile. C-test Retrieval 4 bulgusu: agent yanlış/geniş bir
    tarih_baslangic verdiğinde (örn. yanlışlıkla 1 yıl geriye giden bir
    "son 1 ay" yorumu) eski kod sınırsız sonuç dönüyordu - canlıda 342
    makale / ~225K token tek seferde LLM'e gitti. Artık tarih verilmiş olsa
    bile n üst sınırı HER ZAMAN uygulanıyor.
    """
    from core import state as core_state
    _zorlanan_domain = core_state._aktif_domain.get()
    if _zorlanan_domain:
        domain = _zorlanan_domain

    MAKS_SONUC = 50
    if n is None:
        n = MAKS_SONUC
    else:
        n = min(n, MAKS_SONUC)

    sql = """
        SELECT DISTINCT ON (metadata_->>'link')
            metadata_->>'title', metadata_->>'link', metadata_->>'published_at',
            metadata_->>'domain', metadata_->>'source', text
        FROM data_article_embeddings
        WHERE 1=1
    """
    params = []

    if tarih_baslangic:
        sql += " AND (metadata_->>'published_at')::date >= %s"
        params.append(tarih_baslangic)
    if tarih_bitis:
        sql += " AND (metadata_->>'published_at')::date <= %s"
        params.append(tarih_bitis)
    if domain:
        sql += " AND metadata_->>'domain' ILIKE %s"
        params.append(domain)
    if source:
        sql += " AND metadata_->>'source' ILIKE %s"
        params.append(f"%{source}%")

    sql += " ORDER BY metadata_->>'link', metadata_->>'published_at' DESC"

    satirlar = db.pgvector_sorgula(sql, tuple(params))
    satirlar.sort(key=lambda r: r[2] or "", reverse=True)

    if n:
        satirlar = satirlar[:n]

    print(f"[MAKALELERİ_LİSTELE] filtre_domain={domain} filtre_source={source} n={n} sonuc_sayisi={len(satirlar)}")

    return [
        {
            "title": t, "link": l, "published_at": p,
            "domain": d, "source": s, "icerik": metin,
        }
        for t, l, p, d, s, metin in satirlar
    ]


def makale_sayisi(
    tarih_baslangic: str = None,
    tarih_bitis: str = None,
    domain: str = None,
    source: str = None,
    konu: str = None,
) -> int:
    """
    Belirtilen kriterlere uyan makale SAYISINI döndürür (liste değil, tek bir sayı).
    Kullanıcı "kaç makale", "kaç tane haber" gibi sayım soruları sorduğunda kullanılır.
    """
    from core import state as core_state
    _zorlanan_domain = core_state._aktif_domain.get()
    if _zorlanan_domain:
        domain = _zorlanan_domain

    sql = """
        SELECT COUNT(DISTINCT metadata_->>'link')
        FROM data_article_embeddings
        WHERE 1=1
    """
    params = []

    if tarih_baslangic:
        sql += " AND (metadata_->>'published_at')::date >= %s"
        params.append(tarih_baslangic)
    if tarih_bitis:
        sql += " AND (metadata_->>'published_at')::date <= %s"
        params.append(tarih_bitis)
    if domain:
        sql += " AND metadata_->>'domain' ILIKE %s"
        params.append(domain)
    if source:
        sql += " AND metadata_->>'source' ILIKE %s"
        params.append(f"%{source}%")
    if konu:
        sql += " AND metadata_->>'title' ILIKE %s"
        params.append(f"%{konu}%")

    sonuc = db.pgvector_sorgula(sql, tuple(params))
    return sonuc[0][0] if sonuc else 0