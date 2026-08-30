# CLI: rapor üretir + baseline yazar


"""
Golden set'i koşturur, metrikleri raporlar, baseline yazar/karşılaştırır.

Kullanım:
    python -m golden_eval.run_eval
    python -m golden_eval.run_eval --esik 0.4 --top-k 20
    python -m golden_eval.run_eval --baseline-kaydet
    python -m golden_eval.run_eval --karsilastir eval/baselines/2026-08-11_baseline.json
    python -m golden_eval.run_eval --gate 0.75
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
from core import config
from golden_eval import metrics
from golden_eval.retriever_runner import golden_set_yukle, golden_set_kostur

BURASI = os.path.dirname(os.path.abspath(__file__))
GOLDEN_SET = os.path.join(BURASI, "golden_set.jsonl")
BASELINE_DIZIN = os.path.join(BURASI, "baselines")

K_LISTESI = (3, 5, 10)
ANA_METRIK = "recall@5"


def rapor_uret(sonuclar: list[dict]) -> tuple[pd.DataFrame, dict]:
    """
    Her soru için metrik satırı üretir, sonra tip bazında ortalar.
    Faz 1'deki groupby + mean, SQL'deki GROUP BY + AVG'nin karşılığı.
    """
    satirlar = [metrics.soru_metrikleri(s, K_LISTESI) for s in sonuclar]
    df = pd.DataFrame(satirlar)

    metrik_kolonlari = [c for c in df.columns if c not in ("id", "tip", "beklenen_sayisi", "donen_sayisi")]

    # Negatif örnekler recall/ndcg ortalamasını yapay olarak şişirir (hep 1.0
    # dönüyorlar), MRR'yi ise yapay olarak düşürür (hep 0.0). Bu yüzden genel
    # ortalamayı SADECE pozitif örnekler üzerinden alıyoruz.
    pozitif = df[df["tip"] != "negative"]

    ozet = {m: round(float(pozitif[m].mean()), 4) for m in metrik_kolonlari}
    ozet["bos_donme_orani"] = round(metrics.bos_donme_orani(sonuclar), 4)
    ozet["soru_sayisi"] = len(df)
    ozet["pozitif_soru_sayisi"] = len(pozitif)

    tip_bazli = df.groupby("tip")[metrik_kolonlari].mean().round(4)
    return tip_bazli, ozet


def baseline_yaz(ozet: dict, konfig: dict, etiket: str = None) -> str: 
    os.makedirs(BASELINE_DIZIN, exist_ok=True)
    tarih = datetime.date.today().isoformat()
    dosya_adi = f"{tarih}_{etiket}_baseline.json" if etiket else f"{tarih}_baseline.json"
    yol = os.path.join(BASELINE_DIZIN, dosya_adi)
    icerik = {
        "tarih": datetime.datetime.now().isoformat(timespec="seconds"),
        "konfigurasyon": konfig,
        "metrikler": ozet,
    }
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(icerik, f, ensure_ascii=False, indent=2)
    return yol


def karsilastir(ozet: dict, baseline_yolu: str):
    with open(baseline_yolu, "r", encoding="utf-8") as f:
        eski = json.load(f)

    print(f"\n--- KARŞILAŞTIRMA: {os.path.basename(baseline_yolu)} ---")
    print(f"{'metrik':<22}{'eski':>10}{'yeni':>10}{'delta':>10}")
    for m, yeni_deger in ozet.items():
        if m.endswith("_sayisi"):
            continue
        eski_deger = eski["metrikler"].get(m)
        if eski_deger is None:
            continue
        delta = yeni_deger - eski_deger
        isaret = "+" if delta >= 0 else ""
        print(f"{m:<22}{eski_deger:>10.4f}{yeni_deger:>10.4f}{isaret + f'{delta:.4f}':>10}")

    print("\nEski konfigürasyon:", json.dumps(eski["konfigurasyon"], ensure_ascii=False))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--golden-set", default=GOLDEN_SET)
    p.add_argument("--top-k", type=int, default=10)
    p.add_argument("--esik", type=float, default=None,
                   help="Belirtilmezse domain-özel kalibre eşik kullanılır (domains.yml). "
                        "Elle bir değer verirsen TÜM domain'lere ZORLA aynı eşik uygulanır "
                        "(manuel deneyler için).")
    p.add_argument("--baseline-kaydet", action="store_true")
    p.add_argument("--karsilastir", default=None)
    p.add_argument("--domain-filtresiz", action="store_true",
                   help="Golden set kayıtlarındaki domain etiketini yok sayar, "
                        "filtresiz/karma korpus retrieval yapar (B4-0, B4-1 için)")
    p.add_argument("--etiket", default=None,
                   help="Baseline dosya adına eklenir (örn. b4-0)")
    p.add_argument("--hibrit-mod", choices=["dense", "hibrit", "otomatik"], default="dense",
                   help="C1: 'dense' = dense-only (varsayılan), 'hibrit' = tüm sorularda ZORLA "
                        "dense+BM25/RRF, 'otomatik' = production'daki gibi domains.yml'deki "
                        "hibrit_kullan bayrağına göre domain başına karar (karma set testleri için).")
    p.add_argument("--rerank-mod", choices=["kapali", "acik", "otomatik"], default="kapali",
                   help="C2: 'kapali' = rerank yok (varsayılan), 'acik' = tüm sorularda ZORLA "
                        "cross-encoder rerank, 'otomatik' = domains.yml'deki rerank_kullan "
                        "bayrağına göre domain başına karar.")
    p.add_argument("--hyde", action="store_true",
                   help="Deneysel: dense embedding'i hipotetik-cevap (HyDE) üzerinden üretir. "
                        "domains.yml'de bir bayrağı YOK, sadece A/B test için CLI'dan açılır.")
    p.add_argument("--gate", type=float, default=None,
                   help=f"{ANA_METRIK} bu değerin altındaysa exit code 1")
    p.add_argument("--detay", action="store_true", help="Başarısız soruları listele")
    args = p.parse_args()

    kayitlar = golden_set_yukle(args.golden_set)
    print(f"{len(kayitlar)} soru yüklendi. top_k={args.top_k}, eşik={args.esik}\n")

    _hibrit_map = {"dense": False, "hibrit": True, "otomatik": None}
    _rerank_map = {"kapali": False, "acik": True, "otomatik": None}
    sonuclar = golden_set_kostur(
        kayitlar, top_k=args.top_k, esik=args.esik,
        domain_filtresi_uygula=not args.domain_filtresiz,
        hibrit=_hibrit_map[args.hibrit_mod],
        rerank=_rerank_map[args.rerank_mod],
        hyde=args.hyde,
    )
    tip_bazli, ozet = rapor_uret(sonuclar)

    print("\n=== TİP BAZINDA ===")
    print(tip_bazli.to_string())

    print("\n=== GENEL (negatif örnekler hariç) ===")
    for m, v in ozet.items():
        print(f"  {m:<22} {v}")

    if args.detay:
        print("\n=== BAŞARISIZ SORULAR (recall@5 = 0) ===")
        for s in sonuclar:
            if s["tip"] == "negative":
                continue
            if metrics.recall_at_k(s["donen_linkler"], s["beklenen_linkler"], 5) == 0:
                print(f"  [{s['id']}] {s['soru']}")
                print(f"      beklenen: {s['beklenen_linkler']}")
                print(f"      dönen   : {metrics.tekille(s['donen_linkler'])[:5]}")
                print(f"      skorlar : {s['skorlar'][:5]}")

    konfig = {
        "embed_model": config.GEMINI_EMBED_MODEL,
        "embed_dim": config.GEMINI_EMBED_DIM,
        "vector_table": config.VECTOR_TABLE_NAME,
        "top_k": args.top_k,
        "esik": args.esik,
        "domain_filtresi_uygula": not args.domain_filtresiz,
        "chunking": "SentenceSplitter(1024/2048, 200) - karma (news/full_paper)",
        "retrieval": {
            "dense": "dense-only",
            "hibrit": "hybrid (dense+BM25, RRF k=60) - ZORLA tüm sorularda",
            "otomatik": "otomatik (domains.yml hibrit_kullan bayrağına göre domain başına)",
        }[args.hibrit_mod],
        "rerank": {
            "kapali": "kapali",
            "acik": "bge-reranker-v2-m3 - ZORLA tüm sorularda",
            "otomatik": "otomatik (domains.yml rerank_kullan bayrağına göre domain başına)",
        }[args.rerank_mod],
        "golden_set_soru_sayisi": len(kayitlar),
        "hyde": args.hyde,
    }

    if args.baseline_kaydet:
        yol = baseline_yaz(ozet, konfig, etiket=args.etiket)
        print(f"\nBaseline kaydedildi: {yol}")

    if args.karsilastir:
        karsilastir(ozet, args.karsilastir)

    if args.gate is not None:
        if ozet[ANA_METRIK] < args.gate:
            print(f"\nGATE BAŞARISIZ: {ANA_METRIK}={ozet[ANA_METRIK]} < {args.gate}")
            sys.exit(1)
        print(f"\nGATE GEÇTİ: {ANA_METRIK}={ozet[ANA_METRIK]} >= {args.gate}")


if __name__ == "__main__":
    main()