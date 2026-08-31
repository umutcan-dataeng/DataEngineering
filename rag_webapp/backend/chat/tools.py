import asyncio
import logging

from llama_index.core.tools import FunctionTool

from core import db
from core import cache as core_cache
from chat import retrieval as chat_retrieval
from chat import service as chat_service
from chat.service import OZET_VERSIYON
from documents import service as documents_service
from images import service as images_service

_logger = logging.getLogger(__name__)


def makale_chunklarini_getir(link: str) -> list[str]:
    """
    Bir makalenin TÜM chunk'larını, doğru sırada (chunk_index'e göre) döndürür.
    Doğrudan agent tarafından çağrılan bir tool DEĞİL - makaleleri_ozetle
    fonksiyonu tarafından kullanılan bir yardımcı fonksiyon.
    """
    sql = """
        SELECT text, metadata_->>'chunk_index', id
        FROM data_article_embeddings
        WHERE metadata_->>'link' = %s
    """
    satirlar = db.pgvector_sorgula(sql, (link,))

    def sira_anahtari(satir):
        _, chunk_index, id_ = satir
        if chunk_index is not None:
            return (0, int(chunk_index))
        return (1, id_)

    satirlar.sort(key=sira_anahtari)
    return [text for text, _, _ in satirlar]


async def _chunk_ozetle(llm, chunk_metni: str, sira: int, toplam: int) -> str:
    from core.llm import _guvenli_llm_cagrisi

    konum = "giriş" if sira == 0 else ("sonuç" if sira == toplam - 1 else "gelişme")
    prompt = (
        f"Bu bir makalenin {konum} bölümü ({sira + 1}/{toplam}. parça). "
        "SADECE bu parçadaki bilgileri 2-3 cümlede özetle:\n\n"
        f"{chunk_metni}"
    )
    return await _guvenli_llm_cagrisi(llm, prompt)


async def _makale_ozetle(llm, title: str, link: str) -> dict:
    async def hesapla():
        chunklar = makale_chunklarini_getir(link)
        if not chunklar:
            return "İçerik bulunamadı."

        toplam = len(chunklar)
        _logger.info("özetleme: %r -> %d chunk işleniyor", title[:50], toplam)
        gorevler = [_chunk_ozetle(llm, c, i, toplam) for i, c in enumerate(chunklar)]
        parca_ozetleri = await asyncio.gather(*gorevler)

        if toplam == 1:
            return parca_ozetleri[0]

        birlesik = "\n".join(f"({i+1}) {o}" for i, o in enumerate(parca_ozetleri))
        reduce_prompt = (
            f"'{title}' başlıklı makalenin parça parça özetleri aşağıda, sırasıyla "
            f"giriş-gelişme-sonuç şeklinde. Bunları TEK, akıcı bir paragrafta birleştir:\n\n"
            f"{birlesik}"
        )
        from core.llm import _guvenli_llm_cagrisi
        return await _guvenli_llm_cagrisi(llm, reduce_prompt)

    ozet = await core_cache.cache_ile_calistir(f"ozet:{OZET_VERSIYON}:{link}", hesapla)
    return {"title": title, "link": link, "ozet": ozet}


async def _hafif_makale_ozetle(llm, title: str, icerik_ilk_chunk: str) -> dict:
    from core.llm import _guvenli_llm_cagrisi

    prompt = f"Şu makaleyi 2-3 cümlede özetle:\n\n{title}\n{icerik_ilk_chunk}"
    ozet = await _guvenli_llm_cagrisi(llm, prompt)
    return {"title": title, "ozet": ozet}


async def makaleleri_ozetle_async(
    n: int = None,
    tarih_baslangic: str = None,
    tarih_bitis: str = None,
    domain: str = None,
    source: str = None,
) -> dict:
    from core.llm import Settings

    makaleler = chat_retrieval.makaleleri_listele(n, tarih_baslangic, tarih_bitis, domain, source)

    if not makaleler:
        return {"ozet": "Özetlenecek makale bulunamadı.", "kaynaklar": []}

    if len(makaleler) <= 20:
        _logger.info("özetleme: %d makale TAM GÜÇ modunda (hiyerarşik, tüm chunk'lar)", len(makaleler))
        gorevler = [_makale_ozetle(Settings.llm, m["title"], m["link"]) for m in makaleler]
    else:
        _logger.info("özetleme: %d makale HAFİF modda (sadece ilk chunk)", len(makaleler))
        gorevler = [_hafif_makale_ozetle(Settings.llm, m["title"], m["icerik"]) for m in makaleler]

    makale_ozetleri = await asyncio.gather(*gorevler)

    # Nihai "birleştirme" LLM çağrısı KALDIRILDI - artık deterministik, Python'da formatlanıyor
    ozet_metni = "\n\n".join(
        f"**{mo['title']}**\n{mo['ozet']}" for mo in makale_ozetleri
    )

    return {
        "ozet": ozet_metni,
        "kaynaklar": [
            {"title": m["title"], "link": m["link"]} for m in makaleler
        ],
    }


async def belirli_makaleleri_ozetle_async(linkler: list[str]) -> dict:
    """
    Konuşma geçmişinde daha önce bahsedilmiş, KULLANICININ VERDİĞİ TAM LİNKLERİ
    özetler. Yeni bir listeleme/arama yapmaz - sadece verilen linkleri işler.
    """
    from core.llm import Settings

    if not linkler:
        return {"ozet": "Özetlenecek makale linki belirtilmedi.", "kaynaklar": []}

    bulunanlar = []
    for link in linkler:
        satirlar = db.pgvector_sorgula(
            "SELECT DISTINCT metadata_->>'title' FROM data_article_embeddings WHERE metadata_->>'link' = %s LIMIT 1",
            (link,),
        )
        if satirlar and satirlar[0][0]:
            bulunanlar.append({"title": satirlar[0][0], "link": link})

    if not bulunanlar:
        return {"ozet": "Belirtilen linklere ait makale veritabanında bulunamadı.", "kaynaklar": []}

    gorevler = [_makale_ozetle(Settings.llm, m["title"], m["link"]) for m in bulunanlar[:20]]
    makale_ozetleri = await asyncio.gather(*gorevler)

    ozet_metni = "\n\n".join(f"**{mo['title']}**\n{mo['ozet']}" for mo in makale_ozetleri)

    return {
        "ozet": ozet_metni,
        "kaynaklar": [{"title": m["title"], "link": m["link"]} for m in bulunanlar],
    }


def _en_yakin_kaynagi_bul(kaynaklar: list[dict], ipucu: str) -> dict | None:
    """
    Kaynaklar listesindeki başlıklar arasından ipucuyla en çok örtüşeni bulur.
    Önce basit alt-dize eşleşmesi (hızlı, deterministik - "Cypress" gibi bir
    ipucu başlıkta direkt geçiyorsa anında bulunur), bulunamazsa embedding
    benzerliği (agent farklı kelimelerle parafraz ettiyse yine de eşleşsin).
    """
    ipucu_lower = ipucu.lower()
    for k in kaynaklar:
        if k.get("title") and ipucu_lower in k["title"].lower():
            return k
    for k in kaynaklar:
        baslik = k.get("title") or ""
        if any(kelime in ipucu_lower for kelime in baslik.lower().split() if len(kelime) > 4):
            return k

    if not kaynaklar:
        return None
    from core.llm import Settings
    ipucu_vektor = Settings.embed_model.get_query_embedding(ipucu)
    en_iyi, en_iyi_skor = None, -1
    for k in kaynaklar:
        if not k.get("title"):
            continue
        baslik_vektor = Settings.embed_model.get_text_embedding(k["title"])
        skor = sum(a * b for a, b in zip(ipucu_vektor, baslik_vektor))
        if skor > en_iyi_skor:
            en_iyi_skor, en_iyi = skor, k
    return en_iyi


async def oncul_kaynagi_ozetle_async(makale_ipuclari: list[str]) -> dict:
    """
    Konuşma geçmişinde EN SON gösterilen kaynak listesinden, her ipucuyla eşleşen
    makale(ler)i özetler. İpucu, agent'ın KENDİ ÖNCEKİ CEVABINDA o makaleye atıfta
    bulunurken kullandığı ayırt edici kelime/başlık parçasıdır (backend'in kaynak
    listesi SIRASI değil) - _en_yakin_kaynagi_bul ile eşleştirilir.
    """
    from core.llm import Settings
    from core import state as core_state

    conversation_id = core_state._aktif_conversation_id.get()
    if not conversation_id:
        return {"ozet": "Aktif sohbet bulunamadı.", "kaynaklar": []}

    kaynaklar = chat_service.son_kaynaklari_getir(conversation_id)
    if not kaynaklar:
        return {"ozet": "Önceki bir kaynak listesi bulunamadı.", "kaynaklar": []}

    secilenler = []
    for ipucu in makale_ipuclari:
        hedef = _en_yakin_kaynagi_bul(kaynaklar, ipucu)
        if hedef and hedef not in secilenler:
            secilenler.append(hedef)

    if not secilenler:
        return {"ozet": "Belirtilen makaleler kaynaklar arasında bulunamadı.", "kaynaklar": []}

    gorevler = [_makale_ozetle(Settings.llm, m["title"], m["link"]) for m in secilenler[:20]]
    makale_ozetleri = await asyncio.gather(*gorevler)

    ozet_metni = "\n\n".join(f"**{mo['title']}**\n{mo['ozet']}" for mo in makale_ozetleri)

    return {
        "ozet": ozet_metni,
        "kaynaklar": [{"title": m["title"], "link": m["link"]} for m in secilenler],
    }


TOOL_ETIKETLERI = {
    "makale_ara": "🔎 Konu bazlı arama yapıldı",
    "makaleleri_listele": "📋 Makaleler listelendi",
    "makale_sayisi": "🔢 Sayım yapıldı",
    "makaleleri_ozetle": "📝 Özetleme yapıldı (hiyerarşik)",
    "oncul_kaynagi_ozetle": "📎 Önceki kaynak özetlendi",
    "belgeyi_literatur_ile_karsilastir": "📑 Belge literatürle karşılaştırıldı",
    "kisisel_belgede_ara": "🔍 Yüklenen belgede arandı",
    "gorseli_getir": "🖼️ Görsel getirildi",
}

tools = [
    FunctionTool.from_defaults(
        fn=chat_retrieval.makale_ara,
        name="makale_ara",
        description=(
            "Belirli bir konu, teknoloji veya olay hakkında makale arar (anlam bazlı arama). "
            "Kullanıcı bir KONU sorduğunda kullanılır (\"X hakkında ne var\", \"Y ile ilgili haber var mı\"). "
            "domain parametresi: sistem promptunda listelenen domain isimlerinden biri (varsa). "
            "source parametresi: o domain'in kaynak isimlerinden biri (sistem promptunda listelenir). "
            "dal parametresi: mühendislik domain'inin ALT DALLARINDAN biri (sistem promptunda, "
            "domain=\"engineering\" için varsa listelenir) - kullanıcı belirli bir mühendislik "
            "dalını sorduğunda (örn. \"inşaat\", \"biyomedikal\", \"yazılım tarafı\") doldur, "
            "aksi halde boş bırak; diğer domain'lerde anlamsızdır. "
            "Tarih veya sayı bazlı listeleme için DEĞİL, konu bazlı arama için kullanılır."
        ),
    ),
    FunctionTool.from_defaults(
        fn=chat_retrieval.makaleleri_listele,
        name="makaleleri_listele",
        description=(
            "Makaleleri kronolojik listeler. 'Son N makale', tarih aralığı, "
            "kaynak/domain filtresi için kullanılır. "
            "domain/source parametreleri: sistem promptunda listelenen domain/kaynak "
            "isimlerinden biri (varsa). Konu bazlı arama için DEĞİL."
        ),
    ),
    FunctionTool.from_defaults(
        fn=chat_retrieval.makale_sayisi,
        name="makale_sayisi",
        description=(
            "Belirtilen kriterlere uyan makale SAYISINI döndürür (liste değil, tek sayı). "
            "domain/source parametreleri: sistem promptunda listelenen domain/kaynak "
            "isimlerinden biri (varsa)."
        ),
    ),
    FunctionTool.from_defaults(
        async_fn=makaleleri_ozetle_async,
        name="makaleleri_ozetle",
        description=(
            "YENİ bir tarih/sayı/kaynak kriterine göre makaleleri veritabanından çekip özetler "
            "(örn. 'son 5 makaleyi özetle', 'bu haftaki makaleleri özetle'). "
            "Kullanıcı ÖNCEKİ bir cevaba referans veriyorsa ('ilkini', 'bahsettiğini' gibi) BU TOOL'U KULLANMA - "
            "onun yerine oncul_kaynagi_ozetle kullan."
        ),
    ),
    FunctionTool.from_defaults(
        async_fn=oncul_kaynagi_ozetle_async,
        name="oncul_kaynagi_ozetle",
        description=(
            "Konuşma geçmişinde EN SON gösterilen kaynaklardan, makale_ipuclari ile eşleşen "
            "makale(ler)i özetler. Kullanıcı 'ilkini özetle', 'ikinci makaleyi anlat', 'ilk "
            "ikisini özetle' gibi SAYI ile atıfta bulunursa, o sayı(lar) SENİN BİR ÖNCEKİ "
            "CEVABINDA o numarayla andığın makale(ler)e aittir. Kendi önceki mesajına bak, "
            "her numaraya karşılık gelen makalenin başlığından ayırt edici bir kelime/ifade "
            "çıkar ve makale_ipuclari listesine ekle (örn. ['Cypress', 'BreakGuard']). "
            "Kullanıcı makaleyi ismiyle/konusuyla andıysa doğrudan onu ipucu olarak kullan. "
            "Link/URL kopyalamaya ÇALIŞMA. Yeni bir arama veya tarih bazlı listeleme YAPMA."
        ),
    ),
    FunctionTool.from_defaults(
        async_fn=documents_service.belgeyi_literatur_ile_karsilastir_async,
        name="belgeyi_literatur_ile_karsilastir",
        description=(
            "Kullanıcının sohbette EN SON YÜKLEDİĞİ belgeyi (PDF) mevcut kaynaklarla (makale, "
            "karar, doküman) karşılaştırır - hangi belgeden bahsedildiğini SEN BELİRLEMEZSİN, "
            "sistem otomatik bulur, dosya adı/linki VERMENE gerek yok. "
            "Kullanıcı şunlara benzer bir şey sorduğunda kullan: 'bu tezi/belgeyi destekleyecek "
            "makaleler var mı', 'bu çalışmayla çelişen bir şey var mı', 'bu davaya benzer emsal "
            "kararlar var mı', 'bu belgede eksik gördüğün, ekleyebileceğim ne var'. "
            "CEVAP FORMATI ZORUNLU: Bulunan HER KAYNAK için AYRI bir madde aç, madde başlığında "
            "kaynağın adını VE ilişki türünü (Destekliyor / Çelişiyor / Ek Bilgi) belirt, altına "
            "SADECE o kaynağa ait somut gerekçeyi yaz. Kaynakları TEMATİK BAŞLIKLAR ALTINDA "
            "GRUPLAMA veya birbirine karıştırarak TEK BİR ANLATIYA dönüştürme - kullanıcı her "
            "kaynağı ayrı ayrı, hızlıca tarayıp hangisini önce inceleyeceğine karar verebilmeli."
        ),
    ),
    FunctionTool.from_defaults(
        async_fn=documents_service.kisisel_belgede_ara_async,
        name="kisisel_belgede_ara",
        description=(
            "Kullanıcının sohbette EN SON YÜKLEDİĞİ belgenin (PDF) İÇERİĞİNDE arama yapar - "
            "'bu belgede X ne diyor', 'belgenin Y bölümünde ne anlatılıyor', 'yüklediğim dosyada "
            "Z hakkında bilgi var mı' gibi sorularda kullanılır. "
            "makale_ara'dan FARKI: makale_ara mevcut kaynak veritabanında (makaleler/kararlar) "
            "arar, bu tool SADECE kullanıcının kendi yüklediği belgenin içinde arar - ikisini "
            "KARIŞTIRMA. Hangi belgeden bahsedildiğini SEN BELİRLEMEZSİN, sistem otomatik bulur."
        ),
    ),
    FunctionTool.from_defaults(
        async_fn=images_service.gorseli_getir_async,
        name="gorseli_getir",
        description=(
            "Sohbette EN SON GÖSTERİLEN kaynaklardan birinin içindeki bir görseli (tablo, "
            "grafik, tıbbi görüntü vb.) bulur ve döndürür. Kullanıcı 'bu makalede X ile ilgili "
            "görsel var mı', 'bu tablo/grafiği gösterir misin' gibi bir şey sorduğunda kullan. "
            "sorgu: aranan TEK BİR görselin konusu/açıklaması. "
            "ÇOKLU GÖRSEL KURALI: Kullanıcı birden fazla görsel istiyorsa (örn. 'Fig 5,6,7,8'i "
            "getir'), bu tool'u HER GÖRSEL İÇİN AYRI AYRI çağır - 'Fig 5, Fig 6, Fig 7, Fig 8' "
            "gibi birleştirilmiş TEK bir sorgu GÖNDERME, bu yanlış/alakasız bir görsele "
            "eşleşmeye yol açar. Fig 6 istendiyse sorgu='Fig 6', ayrı bir çağrıda Fig 7 "
            "istendiyse sorgu='Fig 7' şeklinde çağır. "
            "makale_ipucu (ÖNEMLİ): ..."
        ),
    ),
]