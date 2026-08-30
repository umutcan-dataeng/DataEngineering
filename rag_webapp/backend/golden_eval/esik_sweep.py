"""
Faz A3 — Eşik sweep'i. Farklı EŞİK_DEĞERİ adaylarını golden set üzerinde
karşılaştırıp recall@5 (pozitif sorularda) ile bos_donme_orani (negatif
sorularda) arasındaki dengeyi görünür kılar.

TASARIM: Her soru için pgvector'a SADECE BİR KERE gidilir (esik=0.0, yani
hiçbir sonuç elenmeden top_k skor alınır). Farklı eşik adayları bu ham
skorlar üzerinde Python'da filtrelenir - 8 eşik x 109 soru = 872 ayrı
retrieval yerine 109 retrieval + 8 Python filtrelemesi.

Kullanım:
    python -m golden_eval.esik_sweep
    python -m golden_eval.esik_sweep --esikler 0.40 0.45 0.50 0.55 0.60 0.65 0.70 0.75
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
from golden_eval import metrics
from golden_eval.retriever_runner import golden_set_yukle, retrieve_et

BURASI = os.path.dirname(os.path.abspath(__file__))
GOLDEN_SET = os.path.join(BURASI, "golden_set.jsonl")

VARSAYILAN_ESIKLER = (0.40, 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, 0.75)


def ham_skorlari_topla(kayitlar: list[dict], top_k: int = 10,
                        hibrit: bool | None = False, rerank: bool | None = False) -> list[dict]:
    """
    Her soru için TEK SEFER retrieval yapar (esik=0.0 -> hiçbir şey elenmez).
    Dönen link+skor çiftleri, sweep'in geri kalanında tekrar tekrar kullanılır.

    hibrit/rerank: run_eval.py'deki ile AYNI mantık - dense-only skor dağılımı
    (cosine similarity) ile hibrit/rerank sonrası skor dağılımı (RRF/rerank
    skoru) FARKLI ölçeklerde. Eşik kararı production'da GERÇEKTEN kullanılacak
    konfigürasyon üzerinden alınmalı.
    """
    sonuclar = []
    toplam = len(kayitlar)
    for i, kayit in enumerate(kayitlar, start=1):
        linkler, skorlar = retrieve_et(
            soru_id=kayit["id"],
            soru=kayit["soru"],
            domain=kayit.get("domain"),
            top_k=top_k,
            esik=0.0,
            hibrit=hibrit,
            rerank=rerank,
        )
        sonuclar.append({
            "id": kayit["id"],
            "tip": kayit.get("tip", "semantic"),
            "beklenen_linkler": kayit.get("beklenen_linkler", []),
            "ham_linkler": linkler,
            "ham_skorlar": skorlar,
        })
        if i % 5 == 0 or i == toplam:
            print(f"  [{i}/{toplam}] ham skorlar toplandı", flush=True)
    return sonuclar


def esige_gore_filtrele(ham_sonuc: dict, esik: float) -> dict:
    """
    Bir sorunun ham (linkler, skorlar) çiftini verilen eşiğe göre filtreler.
    tools.py'deki makale_ara mantığıyla AYNI: en iyi skor eşiğin altındaysa
    TÜM sonuçlar boş sayılır (max-skor eşiği, tek tek değil).
    """
    linkler = ham_sonuc["ham_linkler"]
    skorlar = ham_sonuc["ham_skorlar"]

    if not skorlar or max(skorlar) < esik:
        donen_linkler = []
    else:
        donen_linkler = [l for l, s in zip(linkler, skorlar) if s >= esik]

    return {
        "id": ham_sonuc["id"],
        "tip": ham_sonuc["tip"],
        "beklenen_linkler": ham_sonuc["beklenen_linkler"],
        "donen_linkler": donen_linkler,
    }


def esik_sweep_calistir(ham_veriler: list[dict], esikler: tuple[float, ...]) -> pd.DataFrame:
    satirlar = []
    for esik in esikler:
        filtrelenmis = [esige_gore_filtrele(h, esik) for h in ham_veriler]

        pozitif = [f for f in filtrelenmis if f["tip"] != "negative"]
        recall_degerleri = [
            metrics.recall_at_k(f["donen_linkler"], f["beklenen_linkler"], 5)
            for f in pozitif
        ]
        mrr_degerleri = [
            metrics.mrr(f["donen_linkler"], f["beklenen_linkler"])
            for f in pozitif
        ]

        satirlar.append({
            "esik": esik,
            "recall@5": round(sum(recall_degerleri) / len(recall_degerleri), 4),
            "mrr": round(sum(mrr_degerleri) / len(mrr_degerleri), 4),
            "bos_donme_orani": round(metrics.bos_donme_orani(filtrelenmis), 4),
        })

    return pd.DataFrame(satirlar)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--golden-set", default=GOLDEN_SET)
    p.add_argument("--esikler", type=float, nargs="+", default=list(VARSAYILAN_ESIKLER))
    p.add_argument("--top-k", type=int, default=10)
    p.add_argument("--hibrit-mod", choices=["dense", "hibrit", "otomatik"], default="dense",
                   help="run_eval.py ile AYNI anlam - C1 açık/kapalı/domains.yml'e göre.")
    p.add_argument("--rerank-mod", choices=["kapali", "acik", "otomatik"], default="kapali",
                   help="run_eval.py ile AYNI anlam - C2 açık/kapalı/domains.yml'e göre.")
    p.add_argument("--domain", default=None,
                   help="Sadece bu domain'in sorularıyla sweep yap - karma (tüm domain'ler "
                        "birlikte) sonuç, ai_tech'in zaten kalibre olmasının engineering/tip'in "
                        "kendi eğrisini gizlemesine yol açabilir (bkz. C-revize bulgusu).")
    args = p.parse_args()

    _hibrit_map = {"dense": False, "hibrit": True, "otomatik": None}
    _rerank_map = {"kapali": False, "acik": True, "otomatik": None}

    kayitlar = golden_set_yukle(args.golden_set)
    if args.domain:
        kayitlar = [k for k in kayitlar if k.get("domain") == args.domain]
    print(f"{len(kayitlar)} soru için ham skorlar toplanıyor (tek geçiş)...\n")

    ham_veriler = ham_skorlari_topla(
        kayitlar, top_k=args.top_k,
        hibrit=_hibrit_map[args.hibrit_mod],
        rerank=_rerank_map[args.rerank_mod],
    )

    print(f"\n{len(args.esikler)} eşik değeri deneniyor: {args.esikler}\n")
    tablo = esik_sweep_calistir(ham_veriler, tuple(args.esikler))

    print("=== EŞİK SWEEP SONUÇLARI ===")
    print(tablo.to_string(index=False))

    print("\nYorum rehberi:")
    print("  recall@5 DÜŞTÜKÇE       -> eşik çok sıkı, doğru cevapları da eliyor")
    print("  bos_donme_orani DÜŞTÜKÇE -> eşik çok gevşek, alakasız sorulara cevap uyduruyor")
    print("  İkisi birden yüksek olan nokta = tatlı nokta (sweet spot)")


if __name__ == "__main__":
    main()