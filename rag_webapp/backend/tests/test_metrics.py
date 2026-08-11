"""
metrics.py birim testleri. Elle hesaplanmış beklenen değerler.
"""

import math
import pytest
from golden_eval import metrics


DONEN = ["https://a.com/1", "https://b.com/2", "https://c.com/3", "https://d.com/4"]


# --- link_normalize ---

def test_link_normalize_sondaki_slash_ve_buyuk_harf():
    assert metrics.link_normalize("https://A.com/Yazi/") == "https://a.com/yazi"
    assert metrics.link_normalize("  https://a.com/x  ") == "https://a.com/x"
    assert metrics.link_normalize(None) == ""


# --- tekille ---

def test_tekille_sirayi_korur_ve_chunk_tekrarini_siler():
    girdi = ["https://a.com/1", "https://a.com/1", "https://b.com/2", "https://a.com/1"]
    assert metrics.tekille(girdi) == ["https://a.com/1", "https://b.com/2"]


# --- recall ---

def test_recall_kismi():
    # beklenen: b (2. sırada) ve d (4. sırada)
    beklenen = ["https://b.com/2", "https://d.com/4"]
    assert metrics.recall_at_k(DONEN, beklenen, 2) == 0.5
    assert metrics.recall_at_k(DONEN, beklenen, 4) == 1.0


def test_recall_hic_bulunmayinca_sifir():
    assert metrics.recall_at_k(DONEN, ["https://z.com/9"], 4) == 0.0


def test_recall_negatif_ornekte_bir_doner():
    assert metrics.recall_at_k(DONEN, [], 5) == 1.0


def test_recall_chunk_tekrari_bir_asmaz():
    donen = ["https://a.com/1"] * 5
    assert metrics.recall_at_k(donen, ["https://a.com/1"], 5) == 1.0


# --- precision ---

def test_precision_at_k():
    beklenen = ["https://b.com/2", "https://d.com/4"]
    assert metrics.precision_at_k(DONEN, beklenen, 2) == 0.5   # 2 sonuçtan 1'i doğru
    assert metrics.precision_at_k(DONEN, beklenen, 4) == 0.5   # 4 sonuçtan 2'si doğru


# --- hit rate ---

def test_hit_rate():
    assert metrics.hit_rate_at_k(DONEN, ["https://c.com/3"], 3) == 1.0
    assert metrics.hit_rate_at_k(DONEN, ["https://c.com/3"], 2) == 0.0


# --- mrr ---

def test_mrr_ilk_sirada():
    assert metrics.mrr(DONEN, ["https://a.com/1"]) == 1.0


def test_mrr_ucuncu_sirada():
    assert metrics.mrr(DONEN, ["https://c.com/3"]) == pytest.approx(1 / 3)


def test_mrr_ilk_dogruyu_alir():
    # b 2. sırada, d 4. sırada -> 1/2
    assert metrics.mrr(DONEN, ["https://d.com/4", "https://b.com/2"]) == 0.5


def test_mrr_bulunamayinca_sifir():
    assert metrics.mrr(DONEN, ["https://z.com/9"]) == 0.0


# --- ndcg ---

def test_ndcg_mukemmel_siralama():
    assert metrics.ndcg_at_k(DONEN, ["https://a.com/1"], 5) == 1.0


def test_ndcg_ikinci_sirada():
    # DCG = 1/log2(3) = 0.6309 ; IDCG = 1/log2(2) = 1.0
    beklenen_deger = (1 / math.log2(3)) / (1 / math.log2(2))
    assert metrics.ndcg_at_k(DONEN, ["https://b.com/2"], 5) == pytest.approx(beklenen_deger)


def test_ndcg_iki_dogru_2_ve_4_sirada():
    dcg = 1 / math.log2(3) + 1 / math.log2(5)
    idcg = 1 / math.log2(2) + 1 / math.log2(3)
    beklenen = ["https://b.com/2", "https://d.com/4"]
    assert metrics.ndcg_at_k(DONEN, beklenen, 4) == pytest.approx(dcg / idcg)


# --- bos donme orani ---

def test_bos_donme_orani():
    sonuclar = [
        {"tip": "negative", "donen_linkler": []},
        {"tip": "negative", "donen_linkler": ["https://a.com/1"]},
        {"tip": "lexical", "donen_linkler": ["https://a.com/1"]},
    ]
    assert metrics.bos_donme_orani(sonuclar) == 0.5


def test_bos_donme_orani_negatif_yoksa_bir():
    assert metrics.bos_donme_orani([{"tip": "lexical", "donen_linkler": []}]) == 1.0


# --- birlestirilmis ---

def test_soru_metrikleri_tum_alanlar():
    sonuc = {
        "id": "q001", "tip": "lexical",
        "beklenen_linkler": ["https://b.com/2"],
        "donen_linkler": DONEN,
    }
    m = metrics.soru_metrikleri(sonuc, (3, 5))
    assert m["id"] == "q001"
    assert m["donen_sayisi"] == 4
    assert m["mrr"] == 0.5
    assert m["recall@3"] == 1.0
    assert set(m.keys()) >= {"recall@3", "precision@3", "hit@3", "ndcg@3",
                             "recall@5", "precision@5", "hit@5", "ndcg@5"}