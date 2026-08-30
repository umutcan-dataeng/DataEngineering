"""
B4 ek analiz: [...] docstring [...]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from golden_eval.retriever_runner import golden_set_yukle, soru_embed, _index
from llama_index.core.schema import QueryBundle

BURASI = os.path.dirname(os.path.abspath(__file__))
GOLDEN_SET = os.path.join(BURASI, "golden_set.jsonl")


def main():
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--golden-set", default=GOLDEN_SET)
    p.add_argument("--esik", type=float, default=0.5,
                   help="B4-0 ile aynı davranış - dense-only skorlar için, hibrit/rerank "
                        "skorlarını YANSITMAZ (bkz. esik_sweep.py'deki AYNI uyarı).")
    args = p.parse_args()

    kayitlar = golden_set_yukle(args.golden_set)
    retriever = _index.as_retriever(similarity_top_k=10, filters=None)

    # DÜZELTME: "engineering" hardcoded değil - golden set'te GERÇEKTEN
    # görülen tüm domain'ler dinamik olarak toplanıyor. B4'te (ai_tech+
    # engineering, iki domain) yeterliydi; tip eklendiğinde script hiç
    # güncellenmemişti - "tip sızıyor mu" sorusuna hiçbir zaman cevap
    # veremiyordu. Artık 3 (ya da yarın kaç domain varsa o kadar) için
    # aynı anda çalışıyor.
    tum_domainler = sorted({k.get("domain") for k in kayitlar if k.get("domain")})
    print(f"Golden set'te bulunan domain'ler: {tum_domainler}\n")

    tip_bazli = {}
    for kayit in kayitlar:
        soru_domain = kayit.get("domain")
        bundle = QueryBundle(
            query_str=kayit["soru"],
            embedding=soru_embed(kayit["id"], kayit["soru"]),
        )
        nodes = retriever.retrieve(bundle)
        gecen = [n for n in nodes if n.score is not None and n.score >= args.esik]

        tip = kayit.get("tip", "semantic")
        if tip not in tip_bazli:
            tip_bazli[tip] = {
                "toplam_slot": 0, "soru_sayisi": 0,
                # domain başına ayrı sayaç - "yanlış_domain_slot" tek bir
                # sayı değil, HANGİ domain'den sızdığını da gösteriyor.
                "yanlis_domain_slot": {d: 0 for d in tum_domainler},
                "en_az_bir_yanlis": 0,
            }
        istatistik = tip_bazli[tip]
        istatistik["soru_sayisi"] += 1
        istatistik["toplam_slot"] += len(gecen)

        yanlis_var_mi = False
        for n in nodes:
            if n.score is None or n.score < args.esik:
                continue
            node_domain = n.metadata.get("domain")
            if node_domain != soru_domain and node_domain in istatistik["yanlis_domain_slot"]:
                istatistik["yanlis_domain_slot"][node_domain] += 1
                yanlis_var_mi = True
        if yanlis_var_mi:
            istatistik["en_az_bir_yanlis"] += 1

    for tip, s in tip_bazli.items():
        print(f"=== tip: {tip} ({s['soru_sayisi']} soru, {s['toplam_slot']} toplam slot) ===")
        toplam_yanlis = sum(s["yanlis_domain_slot"].values())
        oran = toplam_yanlis / s["toplam_slot"] if s["toplam_slot"] else 0.0
        print(f"  Toplam kontaminasyon oranı: {oran:.2%} ({s['en_az_bir_yanlis']} soruda en az 1 yanlış domain)")
        for domain, sayi in s["yanlis_domain_slot"].items():
            if sayi > 0:
                print(f"    -> {domain}'den sızan slot: {sayi}")
        print()


if __name__ == "__main__":
    main()