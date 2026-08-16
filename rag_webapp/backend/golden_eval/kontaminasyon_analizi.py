"""
B4 ek analiz: domain filtresi YOKKEN, top-k sonuçların ne kadarı 'yanlış'
domain'den geliyor? recall/precision bunu dolaylı gösteriyor, bu script
DOĞRUDAN sayıyor.

Mevcut retrieve_et/golden_set_kostur'a DOKUNMUYOR - kendi retrieval'ını
retriever_runner'ın _index'ini kullanarak ayrıca yapıyor.

Kullanım:
    python -m golden_eval.kontaminasyon_analizi
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from golden_eval.retriever_runner import golden_set_yukle, soru_embed, _index
from llama_index.core.schema import QueryBundle

BURASI = os.path.dirname(os.path.abspath(__file__))
GOLDEN_SET = os.path.join(BURASI, "golden_set.jsonl")


def main():
    kayitlar = golden_set_yukle(GOLDEN_SET)
    retriever = _index.as_retriever(similarity_top_k=10, filters=None)

    tip_bazli = {}
    for kayit in kayitlar:
        bundle = QueryBundle(
            query_str=kayit["soru"],
            embedding=soru_embed(kayit["id"], kayit["soru"]),
        )
        nodes = retriever.retrieve(bundle)
        # esik=0.5 (B4-0 ile aynı davranış)
        gecen = [n for n in nodes if n.score is not None and n.score >= 0.5]

        tip = kayit.get("tip", "semantic")
        if tip not in tip_bazli:
            tip_bazli[tip] = {"toplam_slot": 0, "engineering_slot": 0, "soru_sayisi": 0,
                               "en_az_bir_engineering": 0}
        istatistik = tip_bazli[tip]
        istatistik["soru_sayisi"] += 1
        istatistik["toplam_slot"] += len(gecen)
        eng_sayisi = sum(1 for n in gecen if n.metadata.get("domain") == "engineering")
        istatistik["engineering_slot"] += eng_sayisi
        if eng_sayisi > 0:
            istatistik["en_az_bir_engineering"] += 1

    print(f"{'tip':<12}{'soru':>6}{'toplam_slot':>14}{'eng_slot':>10}{'eng_oran':>10}{'en_az_1_eng_soru':>18}")
    for tip, s in tip_bazli.items():
        oran = s["engineering_slot"] / s["toplam_slot"] if s["toplam_slot"] else 0.0
        print(f"{tip:<12}{s['soru_sayisi']:>6}{s['toplam_slot']:>14}{s['engineering_slot']:>10}"
              f"{oran:>10.2%}{s['en_az_bir_engineering']:>18}")


if __name__ == "__main__":
    main()