# saf fonksiyonlar, DB bilmez

"""
Retrieval kalite metrikleri.

Bu modül BİLEREK saf tutulmuştur: veritabanı, LLM veya ağ bağlantısı yoktur.
Girdi liste, çıktı sayıdır. Böylece testleri mock gerektirmez ve saniyeler içinde çalışır.

Terminoloji:
  donen_linkler   : retriever'ın ürettiği SIRALI link listesi (0. eleman en alakalı)
  beklenen_linkler: golden set'te elle etiketlenmiş doğru cevap linkleri
"""

import math


def link_normalize(link: str) -> str:
    """
    Link karşılaştırmasını gürültüye dayanıklı hale getirir.
    RSS ile scrape edilen URL'ler bazen sondaki '/' veya büyük/küçük harf
    farkıyla geliyor; normalize etmezsek doğru makale 'yanlış' sayılır.
    """
    if not link:
        return ""
    temiz = link.strip().lower()
    if temiz.endswith("/"):
        temiz = temiz[:-1]
    return temiz


def tekille(linkler: list[str]) -> list[str]:
    """
    Sırayı KORUYARAK tekilleştirir.

    Neden gerekli: retriever chunk döndürür, makale değil. Bir makalenin
    4 chunk'ı top-8'e girerse 8 slotun yarısını tek makale yer ve k'ya göre
    ölçülen metrik anlamını yitirir. Burada makale seviyesine indiriyoruz
    (file-level hit rate). set() kullanmıyoruz çünkü set sırayı bozar,
    MRR ve nDCG sıraya bağlıdır.
    """
    gorulen = set()
    sonuc = []
    for link in linkler:
        n = link_normalize(link)
        if n and n not in gorulen:
            gorulen.add(n)
            sonuc.append(n)
    return sonuc


def recall_at_k(donen_linkler: list[str], beklenen_linkler: list[str], k: int) -> float:
    """
    Beklenen dokümanların kaçı ilk k sonuçta var?
    Birincil metrik. Hedef: 0.80+
    """
    beklenen = {link_normalize(l) for l in beklenen_linkler if l}
    if not beklenen:
        return 1.0  # negatif örnek: recall tanımsız, bos_donme_orani ile ölçülür

    ilk_k = tekille(donen_linkler)[:k]
    bulunan = set(ilk_k) & beklenen
    return len(bulunan) / len(beklenen)


def precision_at_k(donen_linkler: list[str], beklenen_linkler: list[str], k: int) -> float:
    """
    İlk k sonucun kaçı doğru? Recall'ın tersi bakış açısı.
    Reranking (Faz C2) buradan kazanç gösterir: aynı recall, daha yüksek precision.
    """
    beklenen = {link_normalize(l) for l in beklenen_linkler if l}
    ilk_k = tekille(donen_linkler)[:k]
    if not ilk_k:
        return 0.0
    if not beklenen:
        return 0.0
    return len(set(ilk_k) & beklenen) / len(ilk_k)


def hit_rate_at_k(donen_linkler: list[str], beklenen_linkler: list[str], k: int) -> float:
    """
    İlk k'da EN AZ BİR doğru sonuç var mı? 0.0 veya 1.0.
    Recall'ın kaba hali; tek doğru cevaplı sorularda ikisi özdeştir.
    """
    beklenen = {link_normalize(l) for l in beklenen_linkler if l}
    if not beklenen:
        return 1.0
    ilk_k = tekille(donen_linkler)[:k]
    return 1.0 if set(ilk_k) & beklenen else 0.0


def mrr(donen_linkler: list[str], beklenen_linkler: list[str]) -> float:
    """
    Mean Reciprocal Rank'in tek soruluk hali: ilk doğru sonucun sırasının tersi.
    1. sırada -> 1.0, 2. sırada -> 0.5, 3. sırada -> 0.333, hiç yoksa -> 0.0

    Not: negatif örnekte 0.0 dönüyoruz (recall'daki 1.0 mantığından FARKLI).
    Sebep: MRR bir sıralama metriğidir, sıralanacak doğru cevap yoksa
    "mükemmel sıralama" demek anlamsızdır. Bu yüzden run_eval.py'de MRR
    ortalaması alınırken negatif örnekler dışarıda bırakılır.
    """
    beklenen = {link_normalize(l) for l in beklenen_linkler if l}
    if not beklenen:
        return 0.0

    for sira, link in enumerate(tekille(donen_linkler), start=1):
        if link in beklenen:
            return 1.0 / sira
    return 0.0


def dcg(alaka_listesi: list[int]) -> float:
    """
    Discounted Cumulative Gain. rel_i / log2(i+1), i 1'den başlar.
    log2(i+1) payda: 1. sıra bölen 1.0, 2. sıra 1.585, 3. sıra 2.0 ...
    Yani aşağı indikçe kazanç logaritmik olarak cezalandırılır.
    """
    return sum(rel / math.log2(i + 1) for i, rel in enumerate(alaka_listesi, start=1))


def ndcg_at_k(donen_linkler: list[str], beklenen_linkler: list[str], k: int) -> float:
    """
    Normalized DCG, binary relevance ile (doküman ya alakalı=1 ya değil=0).
    nDCG = DCG(gerçek sıralama) / DCG(ideal sıralama)
    İdeal sıralama = tüm doğrular en başta.
    """
    beklenen = {link_normalize(l) for l in beklenen_linkler if l}
    if not beklenen:
        return 1.0

    ilk_k = tekille(donen_linkler)[:k]
    alaka = [1 if link in beklenen else 0 for link in ilk_k]

    ideal_uzunluk = min(k, len(beklenen))
    ideal = [1] * ideal_uzunluk

    idcg = dcg(ideal)
    if idcg == 0:
        return 0.0
    return dcg(alaka) / idcg


def bos_donme_orani(sonuclar: list[dict]) -> float:
    """
    SADECE tip == 'negative' sorular üzerinde çalışır.
    Retriever'ın (eşik uygulandıktan SONRA) hiç sonuç döndürmeme oranı.

    1.0 = mükemmel, sistem cevabı olmayan soruda susuyor.
    Düşükse EŞİK_DEĞERİ çok gevşek demektir -> halüsinasyon riski.

    Bu metrik recall ile TERS yönde hareket eder: eşiği düşürünce recall artar
    ama bu oran düşer. İkisini birlikte izlemezsen eşiği optimize edemezsin.
    """
    negatifler = [s for s in sonuclar if s.get("tip") == "negative"]
    if not negatifler:
        return 1.0
    bos_donenler = [s for s in negatifler if not s.get("donen_linkler")]
    return len(bos_donenler) / len(negatifler)


def soru_metrikleri(sonuc: dict, k_listesi: tuple[int, ...] = (3, 5, 10)) -> dict:
    """
    Tek bir soru için tüm metrikleri hesaplar.
    sonuc: {"id", "soru", "tip", "beklenen_linkler", "donen_linkler"}
    """
    donen = sonuc.get("donen_linkler", [])
    beklenen = sonuc.get("beklenen_linkler", [])

    cikti = {
        "id": sonuc.get("id"),
        "tip": sonuc.get("tip"),
        "beklenen_sayisi": len(beklenen),
        "donen_sayisi": len(tekille(donen)),
        "mrr": mrr(donen, beklenen),
    }
    for k in k_listesi:
        cikti[f"recall@{k}"] = recall_at_k(donen, beklenen, k)
        cikti[f"precision@{k}"] = precision_at_k(donen, beklenen, k)
        cikti[f"hit@{k}"] = hit_rate_at_k(donen, beklenen, k)
        cikti[f"ndcg@{k}"] = ndcg_at_k(donen, beklenen, k)
    return cikti