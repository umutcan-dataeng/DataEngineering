"""
Faz C-R5: chunk_overlap re-tuning deneyi.

Canlı pgvector'a DOKUNMUYOR - production korpusunu bozma riski yok. Etkilenen
makalelerin (C-R5 bulgusundaki 4 vaka) MEVCUT chunk'larını pgvector'dan sırayla
çekip birleştirerek yaklaşık orijinal metni yeniden kuruyor (chunk sınırlarında
küçük bir çakışma/tekrar olabilir - bu deney için ihmal edilebilir düzeyde),
ALTERNATİF chunk_overlap değerleriyle yeniden chunk'layıp, aynı golden set
sorusuyla hangi konfigürasyonun en yüksek skoru ürettiğini karşılaştırıyor.

NEDEN chunk_size DEĞİL chunk_overlap test ediliyor: B4-4 bulgusu chunk_size=2048'in
engineering'de recall@5'i 0.067'ye düşürdüğünü GÖSTERMİŞTİ (roadmap'te zaten
kayıtlı) - o yola kör bir dönüş yapmıyoruz. overlap, chunk_size'ı (ve dolayısıyla
C1/C2'nin recall kazanımını) DEĞİŞTİRMEDEN tekil chunk'ın bağlam zenginliğini
artırma ihtimali taşıyor.

Sonuç iyi çıkarsa GERÇEK re-embed (fetch_articles_dagProject.py'deki
splitter_full_paper/news değişikliği + tam DAG yeniden çalıştırma) ayrı,
bilinçli bir sonraki adım olur - bu script sadece KANIT topluyor.

Kullanım:
    python -m golden_eval.chunk_overlap_deneyi --ids tip_q004,tip_q017,eng_q018,eng_q028
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import db
from core.llm import Settings
from golden_eval.retriever_runner import golden_set_yukle
from llama_index.core.node_parser import SentenceSplitter

GOLDEN_SET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden_set.jsonl")


def _makale_metnini_yeniden_kur(link: str) -> str:
    """
    pgvector'daki mevcut chunk_index sıralı chunk'ları birleştirip yaklaşık
    orijinal metni kurar. overlap=200 karakterlik tekrarlar metinde birkaç
    kez görünebilir - yeniden chunk'lama sonucunu ÇOK az etkiler (kabul
    edilebilir), gerçek Databricks raw_text'ine erişim gerektirmez.
    """
    satirlar = db.pgvector_sorgula(
        """
        SELECT text, (metadata_->>'chunk_index')::int
        FROM data_article_embeddings
        WHERE metadata_->>'link' = %s
        ORDER BY (metadata_->>'chunk_index')::int
        """,
        (link,),
    )
    return "\n".join(text for text, _ in satirlar)


def _en_iyi_skoru_bul(chunklar: list[str], soru_embed_vektor: list[float]) -> float:
    en_iyi = -1.0
    for chunk_text in chunklar:
        chunk_vektor = Settings.embed_model.get_text_embedding(chunk_text)
        skor = sum(a * b for a, b in zip(soru_embed_vektor, chunk_vektor))
        en_iyi = max(en_iyi, skor)
    return en_iyi


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ids", required=True, help="Virgülle ayrılmış golden set ID'leri")
    p.add_argument("--golden-set", default=GOLDEN_SET)
    args = p.parse_args()

    kayitlar = {k["id"]: k for k in golden_set_yukle(args.golden_set)}

    # Mevcut (1024/200) + iki alternatif overlap - chunk_size SABİT tutuluyor.
    konfigurasyonlar = [
        ("mevcut (1024/200)", SentenceSplitter(chunk_size=1024, chunk_overlap=200)),
        ("overlap+300 (1024/300)", SentenceSplitter(chunk_size=1024, chunk_overlap=300)),
        ("overlap+400 (1024/400)", SentenceSplitter(chunk_size=1024, chunk_overlap=400)),
    ]

    for id_ in [i.strip() for i in args.ids.split(",")]:
        kayit = kayitlar.get(id_)
        if not kayit:
            print(f"UYARI: '{id_}' bulunamadı, atlanıyor.")
            continue

        link = kayit["beklenen_linkler"][0]
        print(f"\n=== {id_}: {kayit['soru'][:70]} ===")
        print(f"    Makale: {link}")

        tam_metin = _makale_metnini_yeniden_kur(link)
        if not tam_metin.strip():
            print("    UYARI: pgvector'da bu link için chunk bulunamadı, atlanıyor.")
            continue

        soru_vektor = Settings.embed_model.get_query_embedding(kayit["soru"])

        for etiket, splitter in konfigurasyonlar:
            from llama_index.core import Document
            dokuman = Document(text=tam_metin)
            yeni_chunklar = [n.text for n in splitter.get_nodes_from_documents([dokuman])]
            en_iyi_skor = _en_iyi_skoru_bul(yeni_chunklar, soru_vektor)
            gecti = "✓ 0.7 GEÇTİ" if en_iyi_skor >= 0.7 else "✗ eşik altında"
            print(f"    {etiket:28} -> {len(yeni_chunklar):3} chunk, en iyi skor={en_iyi_skor:.4f}  {gecti}")


if __name__ == "__main__":
    main()