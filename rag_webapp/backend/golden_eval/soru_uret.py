"""
Golden set TASLAĞI üretir. Çıktı doğrudan kullanılmaz - elle gözden geçirilir.

Kullanım:
    python -m golden_eval.soru_uret --makale-sayisi 40 --cikti eval/golden_set_taslak.jsonl
"""

import argparse
import json
import os
import sys
import random
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from golden_eval.retriever_runner import _PG_BAGLANTI
from llama_index.llms.google_genai import GoogleGenAI

llm = GoogleGenAI(model=config.GEMINI_MODEL, api_key=config.GEMINI_API_KEY, temperature=0.7)

import psycopg2


def makaleleri_ornekle(n: int) -> list[dict]:
    """Korpustan rastgele n makale çeker (her makalenin ilk chunk'ı yeterli)."""
    conn = psycopg2.connect(**_PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT DISTINCT ON (metadata_->>'link')
               metadata_->>'title', metadata_->>'link',
               metadata_->>'domain', text
        FROM data_article_embeddings
        ORDER BY metadata_->>'link', metadata_->>'chunk_index'
        """
    )
    satirlar = cur.fetchall()
    cur.close()
    conn.close()

    random.seed(42)  # tekrarlanabilirlik
    secilen = random.sample(satirlar, min(n, len(satirlar)))
    return [
        {"title": t, "link": l, "domain": d, "metin": m[:2000]}
        for t, l, d, m in secilen
    ]


PROMPT = """Aşağıda bir makalenin başlığı ve metni var. Bu makaleyi arayan bir kullanıcının sorabileceği 2 soru üret.

KURALLAR:
1. Birinci soru "lexical" tipinde olsun: makaledeki özel isimleri/terimleri (şirket, ürün, teknoloji adı) kullanabilir.
2. İkinci soru "semantic" tipinde olsun: başlıktaki kelimeleri KULLANMA, konuyu parafraz et, eş anlamlı ifadeler kullan. Bir insan bu makaleyi ararken nasıl sorardı?
3. Sorular TÜRKÇE olsun.
4. Cevabı bu makalede bulunabilmeli, genel kültür sorusu olmamalı.
5. SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:

{{"lexical": "...", "semantic": "..."}}

BAŞLIK: {title}

METİN: {metin}"""


#API DOLUNCA BEKLİYOR VE TEKRAR DEVAM EDİYOR
def sorular_uret(makale: dict, max_deneme: int = 3) -> dict | None:
    for deneme in range(1, max_deneme + 1):
        try:
            yanit = str(llm.complete(PROMPT.format(title=makale["title"], metin=makale["metin"])))
            temiz = yanit.strip().replace("```json", "").replace("```", "").strip()
            try:
                return json.loads(temiz)
            except json.JSONDecodeError:
                print(f"  ! JSON parse edilemedi, atlanıyor: {makale['title'][:50]}")
                return None
        except Exception as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                bekleme = 20 * deneme
                print(f"  ! RPM limiti (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
                time.sleep(bekleme)
            else:
                raise
    print(f"  ! {max_deneme} denemeden sonra vazgeçildi: {makale['title'][:50]}")
    return None

#Her API çağrısı arası 4.5sn
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--makale-sayisi", type=int, default=40)
    p.add_argument("--cikti", default="golden_eval/golden_set_taslak.jsonl")
    p.add_argument("--baslangic", type=int, default=0,
                   help="Bu index'ten itibaren devam et (0-tabanlı, önceki kesintiden sonra kullan)")
    p.add_argument("--bekleme-saniye", type=float, default=4.5,
                   help="Her makale arası bekleme (RPM 15 limiti için varsayılan güvenli)")
    args = p.parse_args()

    makaleler = makaleleri_ornekle(args.makale_sayisi)
    print(f"{len(makaleler)} makale örneklendi (seed sabit, aynı liste), sorular üretiliyor...")
    if args.baslangic:
        print(f"[{args.baslangic}]'den devam ediliyor.")

    dosya_modu = "a" if args.baslangic else "w"
    sayac = args.baslangic * 2  # her makale 2 soru ürettiği için id sayacını da kaydırıyoruz

    with open(args.cikti, dosya_modu, encoding="utf-8") as f:
        for i, m in enumerate(makaleler[args.baslangic:], start=args.baslangic + 1):
            print(f"[{i}/{len(makaleler)}] {m['title'][:60]}")
            sorular = sorular_uret(m)
            if sorular:
                for tip in ("lexical", "semantic"):
                    if not sorular.get(tip):
                        continue
                    sayac += 1
                    kayit = {
                        "id": f"q{sayac:03d}",
                        "soru": sorular[tip],
                        "beklenen_linkler": [m["link"]],
                        "tip": tip,
                        "domain": m["domain"],
                    }
                    f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
                    f.flush()  # her satırda diske yaz, kesinti olursa kayıp olmasın
            time.sleep(args.bekleme_saniye)

    print(f"\nToplam {sayac} soru satırı -> {args.cikti}")
    print("ŞİMDİ ELLE YAP:")
    print("  1. semantic soruları oku, başlıktaki kelimeleri tekrar edenleri düzelt")
    print("  2. 15 adet multi_doc sorusu ekle (beklenen_linkler'de 2-3 link)")
    print("  3. 15 adet negative sorusu ekle (beklenen_linkler: [])")
    print("  4. Dosyayı golden_eval/golden_set.jsonl olarak kaydet ve git'e ekle")


if __name__ == "__main__":
    main()