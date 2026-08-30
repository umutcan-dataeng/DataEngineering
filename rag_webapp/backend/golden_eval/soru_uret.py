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

from core import config
from golden_eval.retriever_runner import _PG_BAGLANTI
from llama_index.llms.google_genai import GoogleGenAI

llm = GoogleGenAI(model=config.GEMINI_MODEL, api_key=config.GEMINI_API_KEY, temperature=0.7)

import psycopg2


def makaleleri_ornekle(n: int, domain: str = None, dal: str = None, metin_uzunluk: int = 2000) -> list[dict]:
    """
    Korpustan rastgele n makale çeker (her makalenin ilk chunk'ı yeterli).

    domain: verilirse SADECE o domain'den örnekler (B4: engineering için ayrı
    golden set üretirken, ai_tech ağırlıklı rastgele örneklemin engineering'i
    ezmesini önler - 276 vs 85 makale oranı düşünülürse filtresiz örnekleme
    neredeyse hep ai_tech seçerdi).

    dal: verilirse SADECE o alt-dal'dan örnekler (Faz C-R2: engineering'in
    6 arXiv dalı hacim bakımından çok dengesiz - cs.SE 145 makale,
    cs.AR 14 makale. domain filtresiyle rastgele örnekleme küçük dalları
    neredeyse hiç seçmezdi; dal filtresi HER dal için AYRI, kontrollü bir
    çağrıyla eşit temsil garantisi sağlıyor. dal, domain'DEN BAĞIMSIZ bir
    SQL koşulu - ikisi birlikte verilirse ikisi de uygulanır (AND).

    metin_uzunluk: akademik makalelerde ilk 2000 karakter çoğunlukla yazar/kurum
    bilgisiyle doluyor (bkz. korpus incelemesi); engineering için bu daha büyük
    tutulmalı ki gerçek içerik (abstract'ın devamı) LLM'e ulaşsın.
    """
    conn = psycopg2.connect(**_PG_BAGLANTI)
    cur = conn.cursor()

    kosullar, degerler = [], []
    if domain:
        kosullar.append("metadata_->>'domain' = %s")
        degerler.append(domain)
    if dal:
        kosullar.append("metadata_->>'dal' = %s")
        degerler.append(dal)
    where_blok = f"WHERE {' AND '.join(kosullar)}" if kosullar else ""

    cur.execute(
        f"""
        SELECT DISTINCT ON (metadata_->>'link')
               metadata_->>'title', metadata_->>'link',
               metadata_->>'domain', metadata_->>'dal', text
        FROM data_article_embeddings
        {where_blok}
        ORDER BY metadata_->>'link', metadata_->>'chunk_index'
        """,
        tuple(degerler),
    )
    satirlar = cur.fetchall()
    cur.close()
    conn.close()

    random.seed(42)  # tekrarlanabilirlik
    secilen = random.sample(satirlar, min(n, len(satirlar)))
    return [
        {"title": t, "link": l, "domain": d, "dal": dl, "metin": m[:metin_uzunluk]}
        for t, l, d, dl, m in secilen
    ]


PROMPT_HABER = """Aşağıda bir makalenin başlığı ve metni var. Bu makaleyi arayan bir kullanıcının sorabileceği 2 soru üret.

KURALLAR:
1. Birinci soru "lexical" tipinde olsun: makaledeki özel isimleri/terimleri (şirket, ürün, teknoloji adı) kullanabilir.
2. İkinci soru "semantic" tipinde olsun: başlıktaki kelimeleri KULLANMA, konuyu parafraz et, eş anlamlı ifadeler kullan. Bir insan bu makaleyi ararken nasıl sorardı?
3. Sorular TÜRKÇE olsun.
4. Cevabı bu makalede bulunabilmeli, genel kültür sorusu olmamalı.
5. SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:

{{"lexical": "...", "semantic": "..."}}

BAŞLIK: {title}

METİN: {metin}"""

# B4 öncesi eklendi: engineering domain'i akademik makale (full_paper) içeriyor.
# Metin yazar/kurum/e-posta bilgisiyle başlıyor (bkz. korpus incelemesi), PROMPT_HABER'in
# "kullanıcı bu haberi nasıl arar" çerçevesi burada uymuyor - araştırmacı bir makaleyi
# yöntem/teknik terim/problem tanımıyla arar, "olay" ile değil.
PROMPT_AKADEMIK = """Aşağıda akademik bir makalenin başlığı ve metni var (yazar/kurum bilgisi
metnin başında olabilir, bunu YOK SAY, asıl içeriğe - abstract/probleme - odaklan). Bu makaleyi
arayan bir araştırmacı/mühendisin sorabileceği 2 soru üret.

KURALLAR:
1. Birinci soru "lexical" tipinde olsun: makaledeki teknik terimi, yöntem/araç adını,
   ya da spesifik kavramı kullanabilir (örn. "symbolic execution", "agentic coding" gibi).
2. İkinci soru "semantic" tipinde olsun: başlıktaki kelimeleri KULLANMA, ele alınan problemi
   kendi cümleleriyle parafraz et. Bir araştırmacı bu makaleyi ararken nasıl sorardı?
3. Sorular TÜRKÇE olsun.
4. Cevabı bu makalede bulunabilmeli, genel kültür sorusu olmamalı.
5. Yazar adı, kurum adı, e-posta gibi bilgilerden SORU ÜRETME - bunlar makalenin konusu değil.
6. SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:

{{"lexical": "...", "semantic": "..."}}

BAŞLIK: {title}

METİN: {metin}"""


#API DOLUNCA BEKLİYOR VE TEKRAR DEVAM EDİYOR
def sorular_uret(makale: dict, max_deneme: int = 3) -> dict | None:
    # ai_tech tek haber-kaynaklı domain; engineering/tip ve gelecekteki
    # diğer domainler akademik/literatür kaynaklı - domain sayısı arttıkça
    # her birini tek tek eklemek yerine ai_tech'i istisna tutmak daha sağlam.
    prompt_sablonu = PROMPT_HABER if makale.get("domain") == "ai_tech" else PROMPT_AKADEMIK
    for deneme in range(1, max_deneme + 1):
        try:
            yanit = str(llm.complete(prompt_sablonu.format(title=makale["title"], metin=makale["metin"])))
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
    p.add_argument("--domain", default=None,
                   help="Sadece bu domain'den örnekle (örn. engineering). "
                        "Verilmezse tüm korpustan rastgele örnekler.")
    p.add_argument("--dal", default=None,
                   help="Sadece bu alt-dal'dan örnekle (örn. robotik_mekatronik). "
                        "--domain ile BİRLİKTE kullanılabilir (ikisi AND'lenir) - "
                        "her dal için AYRI bir çağrı yaparak dengeli bir eval seti kurmak içindir.")
    p.add_argument("--metin-uzunluk", type=int, default=2000,
                   help="Makale metninden LLM'e verilecek karakter sayısı. "
                        "Akademik makalelerde (engineering) yazar/kurum bilgisi başta "
                        "yer kapladığı için daha büyük tutulması önerilir (örn. 3500).")
    args = p.parse_args()

    makaleler = makaleleri_ornekle(args.makale_sayisi, domain=args.domain, dal=args.dal,
                                    metin_uzunluk=args.metin_uzunluk)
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
                    # Domain önekiyle üretiliyor - birden fazla domain'in golden
                    # set'i birleştirildiğinde (bkz. golden_set.jsonl) ID çakışması
                    # ve dolayısıyla eval_embed cache karışması YAŞANMASIN diye.
                    # Domain kodu üç harfe kısaltılıyor (ai_tech->at, tip->tip,
                    # engineering->eng) - yeni bir domain eklenirse bu haritaya
                    # bir satır eklemek yeterli.
                    domain_onekleri = {"ai_tech": "at", "engineering": "eng", "tip": "tip"}
                    onek = domain_onekleri.get(m["domain"], m["domain"][:3])
                    kayit = {
                        "id": f"{onek}_q{sayac:03d}",
                        "soru": sorular[tip],
                        "beklenen_linkler": [m["link"]],
                        "tip": tip,
                        "domain": m["domain"],
                        "dal": m.get("dal"),  # eval harness'in dal filtresi bunu okuyor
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