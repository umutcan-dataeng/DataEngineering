"""
Çapraz-domain (cross-domain) soru üretimi - Faz C-R2.

Amaç: golden set'teki mevcut multi_doc sorular hep TEK domain içinde
(örn. iki engineering makalesi). Bu script, İKİ FARKLI domain'den birer
makale seçip aralarında GERÇEK bir tematik köprü varsa (LLM karar verir,
yoksa atlar) bir karşılaştırma sorusu üretir - örn. ai_tech'teki bir AI
güvenlik haberi ile engineering'deki bir sızma-testi makalesi arasında.

NEDEN AYRI SCRIPT: soru_uret.py'nin PROMPT_HABER/PROMPT_AKADEMIK ayrımı TEK
makale varsayıyor; burada İKİ makale + "gerçekten alakalılar mı" ön-kontrolü
gerekiyor - farklı bir akış, mevcut fonksiyonlara zorla eklemek okunabilirliği
bozardı.

Kullanım:
    python -m golden_eval.capraz_domain_uret --n-cift 10 --cikti golden_eval/capraz_domain_taslak.jsonl
"""
import argparse
import json
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import config
from golden_eval.retriever_runner import _PG_BAGLANTI
from llama_index.llms.google_genai import GoogleGenAI

import psycopg2

llm = GoogleGenAI(model=config.GEMINI_MODEL, api_key=config.GEMINI_API_KEY, temperature=0.7)


def tum_domainleri_ornekle(domain_basina_n: int = 15) -> dict[str, list[dict]]:
    """Her domain'den ayrı ayrı örnekler - tek bir domain'in korpus büyüklüğü
    diğerini ezmesin diye (soru_uret.py'deki AYNI gerekçe)."""
    conn = psycopg2.connect(**_PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT metadata_->>'domain' FROM data_article_embeddings")
    domainler = [d for (d,) in cur.fetchall() if d]

    sonuc = {}
    for domain in domainler:
        cur.execute(
            """
            SELECT DISTINCT ON (metadata_->>'link')
                   metadata_->>'title', metadata_->>'link', text
            FROM data_article_embeddings
            WHERE metadata_->>'domain' = %s
            ORDER BY metadata_->>'link', metadata_->>'chunk_index'
            """,
            (domain,),
        )
        satirlar = cur.fetchall()
        random.seed(42)
        secilen = random.sample(satirlar, min(domain_basina_n, len(satirlar)))
        sonuc[domain] = [{"title": t, "link": l, "metin": m[:1500]} for t, l, m in secilen]

    cur.close()
    conn.close()
    return sonuc


ALAKA_KONTROLU_PROMPTU = """Aşağıda İKİ FARKLI alandan (domain) iki makale başlığı/özeti var.
Bu ikisi arasında GERÇEK, ANLAMLI bir tematik bağlantı var mı (aynı teknoloji,
benzer bir sorun, karşılaştırılabilir bir yöntem)? Zorlama/yüzeysel bir bağlantı
YETERSİZ - sadece ikisi de "yapay zeka" kelimesini geçiyor diye alakalı SAYMA.

SADECE "EVET" ya da "HAYIR" yaz, başka hiçbir şey yazma.

MAKALE 1 ({domain1}): {baslik1}
{ozet1}

MAKALE 2 ({domain2}): {baslik2}
{ozet2}"""


CAPRAZ_SORU_PROMPTU = """Aşağıda birbiriyle GERÇEKTEN alakalı olduğu doğrulanmış
İKİ FARKLI alandan iki makale var. Bu ikisini KARŞILAŞTIRAN, ikisine de atıfta
bulunması gereken TEK bir soru üret - bir araştırmacının/kullanıcının bu iki
konuyu birlikte merak edip sorabileceği türden.

KURALLAR:
1. Soru TÜRKÇE olsun.
2. Soru, HER İKİ makaleden de bilgi gerektirsin (tek makaleyle cevaplanamasın).
3. Başlıktaki kelimeleri birebir tekrarlama, konuyu parafraz et.
4. SADECE soruyu yaz, başka hiçbir şey yazma, tırnak işareti kullanma.

MAKALE 1 ({domain1}): {baslik1}
{ozet1}

MAKALE 2 ({domain2}): {baslik2}
{ozet2}"""


def _llm_cagir(prompt: str, max_deneme: int = 3, bekleme: float = 4.5) -> str:
    for deneme in range(1, max_deneme + 1):
        try:
            yanit = str(llm.complete(prompt)).strip()
            time.sleep(bekleme)
            return yanit
        except Exception as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                b = 20 * deneme
                print(f"  ! RPM limiti, {b}sn bekleniyor...")
                time.sleep(b)
            else:
                raise
    raise RuntimeError("LLM çağrısı başarısız.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n-cift", type=int, default=10, help="Denenecek domain-çifti sayısı (hepsi alakalı çıkmayabilir)")
    p.add_argument("--cikti", default="golden_eval/capraz_domain_taslak.jsonl")
    args = p.parse_args()

    domain_makaleleri = tum_domainleri_ornekle()
    domainler = list(domain_makaleleri.keys())
    if len(domainler) < 2:
        print("En az 2 domain gerekli, çapraz soru üretilemiyor.")
        return

    random.seed(7)
    uretilenler = 0
    sayac = 0

    with open(args.cikti, "w", encoding="utf-8") as f:
        for i in range(args.n_cift):
            d1, d2 = random.sample(domainler, 2)
            m1 = random.choice(domain_makaleleri[d1])
            m2 = random.choice(domain_makaleleri[d2])

            print(f"[{i+1}/{args.n_cift}] deneniyor: {d1}/{m1['title'][:40]} <-> {d2}/{m2['title'][:40]}")

            alaka = _llm_cagir(ALAKA_KONTROLU_PROMPTU.format(
                domain1=d1, baslik1=m1["title"], ozet1=m1["metin"],
                domain2=d2, baslik2=m2["title"], ozet2=m2["metin"],
            ))
            if "EVET" not in alaka.upper():
                print("    -> alakasız, atlanıyor")
                continue

            soru = _llm_cagir(CAPRAZ_SORU_PROMPTU.format(
                domain1=d1, baslik1=m1["title"], ozet1=m1["metin"],
                domain2=d2, baslik2=m2["title"], ozet2=m2["metin"],
            ))

            sayac += 1
            kayit = {
                "id": f"cross_q{sayac:03d}",
                "soru": soru,
                "beklenen_linkler": [m1["link"], m2["link"]],
                "tip": "multi_doc",
                "domain": None,  # BİLEREK None: iki domain'i de kapsıyor, tek bir domain filtresine sığmaz
                "domain_cifti": [d1, d2],
            }
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
            f.flush()
            uretilenler += 1
            print(f"    -> ✓ üretildi: {soru[:60]}...")

    print(f"\n{uretilenler}/{args.n_cift} çift alakalı çıktı, soru üretildi -> {args.cikti}")


if __name__ == "__main__":
    main()