"""
Tek bir sorgunun, filtre uygulanmadan ÖNCEKİ ham aday listesini (skor +
başlık) döker. Eşik tartışmalarında "elenenler gerçekten alakasız mıydı"
sorusuna hızlı cevap için - golden set'e ya da production'a dokunmadan.

Kullanım:
    python -m golden_eval.tekil_sorgu_incele "robotik kodlama" --domain engineering --dal robotik_mekatronik
"""
import argparse
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from golden_eval.retriever_runner import _index, soru_embed, golden_set_yukle

GOLDEN_SET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_set.jsonl")
from llama_index.core.schema import QueryBundle
from llama_index.core.vector_stores.types import MetadataFilters, MetadataFilter, FilterOperator, FilterCondition


def _tek_sorguyu_incele(sorgu: str, domain: str, dal: str, top_k: int, beklenen_linkler: list[str] = None):
    filtreler = []
    if domain:
        filtreler.append(MetadataFilter(key="domain", value=domain, operator=FilterOperator.EQ))
    if dal:
        filtreler.append(MetadataFilter(key="dal", value=dal, operator=FilterOperator.EQ))
    mf = MetadataFilters(filters=filtreler, condition=FilterCondition.AND) if filtreler else None

    retriever = _index.as_retriever(similarity_top_k=top_k, filters=mf)
    bundle = QueryBundle(query_str=sorgu, embedding=soru_embed("tekil_" + sorgu[:20], sorgu))
    nodes = retriever.retrieve(bundle)

    print(f"\n'{sorgu[:80]}' için {len(nodes)} aday (skora göre sıralı):\n")
    beklenen_linkler = beklenen_linkler or []
    for n in sorted(nodes, key=lambda x: x.score or 0, reverse=True):
        isaret = " <-- BEKLENEN" if n.metadata.get("link") in beklenen_linkler else ""
        print(f"  {n.score:.4f}  {(n.metadata.get('title') or '')[:65]}{isaret}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("sorgu", nargs="?", default=None,
                    help="Serbest metin sorgu. --ids verilirse YOK SAYILIR.")
    p.add_argument("--domain", default=None)
    p.add_argument("--dal", default=None)
    p.add_argument("--top-k", type=int, default=20)
    p.add_argument("--ids", default=None,
                    help="Virgülle ayrılmış golden set ID'leri (örn. eng_q018,eng_q028) - "
                         "soru/domain/dal golden_set.jsonl'den OTOMATİK okunur, elle "
                         "kopyalama hatasını (placeholder yanlış yapıştırma gibi) önler. "
                         "beklenen_linkler'daki makale sonuçlarda <-- BEKLENEN ile işaretlenir.")
    p.add_argument("--golden-set", default=GOLDEN_SET)
    args = p.parse_args()

    if args.ids:
        kayitlar = {k["id"]: k for k in golden_set_yukle(args.golden_set)}
        for id_ in [i.strip() for i in args.ids.split(",")]:
            kayit = kayitlar.get(id_)
            if not kayit:
                print(f"UYARI: '{id_}' golden set'te bulunamadı, atlanıyor.")
                continue
            _tek_sorguyu_incele(
                kayit["soru"], kayit.get("domain"), kayit.get("dal"),
                args.top_k, kayit.get("beklenen_linkler"),
            )
    else:
        if not args.sorgu:
            print("Hata: ya bir sorgu metni ya da --ids ver.")
            return
        _tek_sorguyu_incele(args.sorgu, args.domain, args.dal, args.top_k)


if __name__ == "__main__":
    main()