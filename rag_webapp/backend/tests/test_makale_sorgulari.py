import json
from core import db
from chat import retrieval as chat_retrieval


def _makale_ekle(link, title, domain, source, published_at, text="içerik metni"):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO data_article_embeddings (text, metadata_) VALUES (%s, %s)",
        (text, json.dumps({
            "link": link, "title": title, "domain": domain,
            "source": source, "published_at": published_at,
        })),
    )
    conn.commit()
    cur.close()
    conn.close()


def test_makaleleri_listele_tarih_siralar():
    _makale_ekle("http://a", "A", "ai_tech", "techcrunch_ai", "2026-08-01")
    _makale_ekle("http://b", "B", "ai_tech", "techcrunch_ai", "2026-08-03")
    sonuc = chat_retrieval.makaleleri_listele()
    assert [m["link"] for m in sonuc] == ["http://b", "http://a"]


def test_makaleleri_listele_n_siniri():
    for i in range(5):
        _makale_ekle(f"http://{i}", f"T{i}", "ai_tech", "techcrunch_ai", f"2026-08-0{i+1}")
    assert len(chat_retrieval.makaleleri_listele(n=2)) == 2


def test_makaleleri_listele_source_filtresi():
    _makale_ekle("http://a", "A", "ai_tech", "techcrunch_ai", "2026-08-01")
    _makale_ekle("http://b", "B", "ai_tech", "arstechnica_ai", "2026-08-02")
    sonuc = chat_retrieval.makaleleri_listele(source="arstechnica")
    assert [m["link"] for m in sonuc] == ["http://b"]


def test_makale_sayisi():
    _makale_ekle("http://a", "A", "ai_tech", "techcrunch_ai", "2026-08-01")
    _makale_ekle("http://b", "B", "ai_tech", "techcrunch_ai", "2026-08-02")
    assert chat_retrieval.makale_sayisi() == 2
    assert chat_retrieval.makale_sayisi(source="arstechnica") == 0


def test_makale_chunklarini_getir_sirali_doner():
    from chat import tools as chat_tools
    conn = db.baglanti_ac()
    cur = conn.cursor()
    for chunk_index in [2, 0, 1]:
        cur.execute(
            "INSERT INTO data_article_embeddings (text, metadata_) VALUES (%s, %s)",
            (f"parça-{chunk_index}", json.dumps({"link": "http://x", "chunk_index": str(chunk_index)})),
        )
    conn.commit()
    cur.close()
    conn.close()

    assert chat_tools.makale_chunklarini_getir("http://x") == ["parça-0", "parça-1", "parça-2"]


class SahteNode:
    def __init__(self, score, metadata, text, node_id=None):
        self.score = score
        self.metadata = metadata
        self.text = text
        # makale_ara artık [n.node_id for n in dense_nodes] yapıyor (RRF/hibrit
        # birleştirme node_id üzerinden çalışıyor) - gerçek pgvector node'ları
        # her zaman UUID node_id taşır, mock'ta da benzersiz bir değer lazım.
        # Metadata'daki 'link' zaten test içinde benzersiz olduğu için onu kullanıyoruz.
        self.node_id = node_id or metadata.get("link", str(id(self)))


class SahteRetriever:
    """
    Gerçek pgvector retriever'ının MetadataFilters davranışını taklit eder.
    Operatöre duyarlı: EQ/CONTAINS için substring eşleşmesi ("değer içeriyor mu"),
    NE için TERS mantık ("değer içermiyor mu") - makale_ara'daki kişisel belge
    dışlama filtresi (KISISEL_BELGE_DOMAIN_ISARETI, operator=FilterOperator.NE)
    bu ayrım olmadan her düğümü yanlışlıkla elerdi (NE'yi CONTAINS gibi işleyip
    "__kisisel__" hiçbir gerçek domain'de geçmediği için hep False dönerdi).
    """

    def __init__(self, nodes, filtreler=None):
        self._nodes = nodes
        self._filtreler = filtreler or []

    def retrieve(self, sorgu):
        from llama_index.core.vector_stores.types import FilterOperator

        if not self._filtreler:
            return self._nodes
        sonuc = []
        for node in self._nodes:
            uyuyor = True
            for f in self._filtreler:
                deger = str(node.metadata.get(f.key, ""))
                if f.operator == FilterOperator.NE:
                    # "değer İÇERMİYORSA" eşleş (dışlama filtresi)
                    if f.value in deger:
                        uyuyor = False
                        break
                else:
                    # EQ/CONTAINS: "değer İÇERİYORSA" eşleş
                    if f.value not in deger:
                        uyuyor = False
                        break
            if uyuyor:
                sonuc.append(node)
        return sonuc


class SahteIndex:
    def __init__(self, nodes):
        self._nodes = nodes

    def as_retriever(self, similarity_top_k=8, filters=None):
        filtre_listesi = filters.filters if filters is not None else []
        return SahteRetriever(self._nodes, filtre_listesi)


def test_makale_ara_esik_altindaki_sonuclari_eler():
    from core import vector as core_vector
    nodes = [
        SahteNode(0.8, {"title": "İlgili", "link": "http://ilgili", "domain": "ai_tech", "source": "techcrunch_ai"}, "metin"),
        SahteNode(0.2, {"title": "İlgisiz", "link": "http://ilgisiz", "domain": "ai_tech", "source": "techcrunch_ai"}, "metin"),
    ]
    core_vector.index = SahteIndex(nodes)
    sonuc = chat_retrieval.makale_ara("test sorgu")
    assert len(sonuc) == 1
    assert sonuc[0]["title"] == "İlgili"


def test_makale_ara_domain_filtreler():
    from core import vector as core_vector
    nodes = [
        SahteNode(0.9, {"title": "A", "link": "http://a", "domain": "ai_tech", "source": "x"}, "metin"),
        SahteNode(0.9, {"title": "B", "link": "http://b", "domain": "saglik", "source": "x"}, "metin"),
    ]
    core_vector.index = SahteIndex(nodes)
    sonuc = chat_retrieval.makale_ara("test", domain="saglik")
    assert len(sonuc) == 1
    assert sonuc[0]["title"] == "B"