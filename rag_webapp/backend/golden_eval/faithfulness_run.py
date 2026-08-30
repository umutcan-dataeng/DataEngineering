"""
Faithfulness'ı golden set üzerinde TOPLU çalıştırır. run_eval.py'nin
retrieval metriklerinden AYRI tutuluyor - farklı maliyet profili (LLM
çağrısı gerektiriyor), farklı sıklıkta koşulacak (her retrieval
değişikliğinde değil, üretim/prompt değişikliklerinde).

Kullanım:
    python -m golden_eval.faithfulness_run --n 20
    python -m golden_eval.faithfulness_run --domain engineering --n 10
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from golden_eval.retriever_runner import golden_set_yukle, retrieve_et
from golden_eval import faithfulness_eval as fe
from core.domains import domain_hibrit_ayarini_getir, domain_rerank_ayarini_getir, domain_esiklerini_yukle

BURASI = os.path.dirname(os.path.abspath(__file__))
GOLDEN_SET = os.path.join(BURASI, "golden_set.jsonl")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--golden-set", default=GOLDEN_SET)
    p.add_argument("--n", type=int, default=20, help="Kaç soru işlensin (maliyet kontrolü için sınırlı varsayılan)")
    p.add_argument("--domain", default=None, help="Sadece bu domain'den sorular (örn. engineering)")
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--cikti", default=None,
                   help="Sonuç JSON dosya adı. Verilmezse varsayılan "
                        "'faithfulness_sonuclari.json' kullanılır ve HER KOŞUDA "
                        "ÜZERİNE YAZILIR - farklı domain'leri ayrı ayrı saklamak "
                        "için her koşuya farklı bir isim ver (örn. "
                        "--cikti faithfulness_engineering.json).")
    args = p.parse_args()

    domain_esiklerini_yukle()

    kayitlar = golden_set_yukle(args.golden_set)
    kayitlar = [k for k in kayitlar if k.get("tip") != "negative"]
    if args.domain == "null":
        # çapraz-domain sorular (domain=None, iki alanı birden kapsıyor) -
        # normal --domain filtresiyle hedeflenemiyordu, özel bir değer gerekiyordu.
        kayitlar = [k for k in kayitlar if k.get("domain") is None]
    elif args.domain:
        kayitlar = [k for k in kayitlar if k.get("domain") == args.domain]
    kayitlar = kayitlar[:args.n]

    print(f"{len(kayitlar)} soru için faithfulness değerlendirilecek "
          f"(her biri 2 LLM çağrısı = {len(kayitlar)*2} toplam çağrı, ~{len(kayitlar)*2*4.5/60:.1f} dakika)\n")

    sonuclar = []
    for i, kayit in enumerate(kayitlar, start=1):
        domain = kayit.get("domain")
        hibrit = domain_hibrit_ayarini_getir(domain)
        rerank = domain_rerank_ayarini_getir(domain)

        _, _, metinler = retrieve_et(
            soru_id=kayit["id"], soru=kayit["soru"], domain=domain,
            dal=kayit.get("dal"), top_k=args.top_k,
            hibrit=hibrit, rerank=rerank, metin_de_dondur=True,
        )
        baglam = "\n\n---\n\n".join(metinler)

        cevap = fe.cevap_uret(kayit["soru"], baglam)
        degerlendirme = fe.sadakat_degerlendir(kayit["soru"], cevap, baglam)
        relevancy = fe.relevancy_degerlendir(kayit["soru"], cevap)

        sonuclar.append({
            "id": kayit["id"], "domain": domain,
            **degerlendirme,
            "relevancy_puani": relevancy["puan"],
            "relevancy_aciklama": relevancy["aciklama"],
        })
        durum = "✓ sadık" if degerlendirme["sadik"] else ("✗ SADIK DEĞİL" if degerlendirme["sadik"] is False else "? belirsiz")
        print(f"  [{i}/{len(kayitlar)}] {kayit['id']} ({domain}) -> {durum} | relevancy={relevancy['puan']}/5")
        if degerlendirme["sadik"] is False:
            print(f"      gerekçe: {degerlendirme['aciklama']}")

    degerlendirilenler = [s for s in sonuclar if s["sadik"] is not None]
    sadik_sayisi = sum(1 for s in degerlendirilenler if s["sadik"])
    oran = sadik_sayisi / len(degerlendirilenler) if degerlendirilenler else 0.0

    print(f"\n=== FAITHFULNESS ORANI: {oran:.2%} ({sadik_sayisi}/{len(degerlendirilenler)}) ===")
    belirsiz = len(sonuclar) - len(degerlendirilenler)
    if belirsiz:
        print(f"({belirsiz} soru parse hatası nedeniyle belirsiz kaldı)")

    relevancy_puanlari = [s["relevancy_puani"] for s in sonuclar if s.get("relevancy_puani") is not None]
    if relevancy_puanlari:
        ortalama_relevancy = sum(relevancy_puanlari) / len(relevancy_puanlari)
        print(f"=== ORTALAMA ANSWER RELEVANCY: {ortalama_relevancy:.2f}/5 ({len(relevancy_puanlari)} soru) ===")

    cikti_dosya_adi = args.cikti or "faithfulness_sonuclari.json"
    cikti_yolu = os.path.join(BURASI, cikti_dosya_adi)
    with open(cikti_yolu, "w", encoding="utf-8") as f:
        json.dump(sonuclar, f, ensure_ascii=False, indent=2)
    print(f"Detaylar: {cikti_yolu}")


if __name__ == "__main__":
    main()