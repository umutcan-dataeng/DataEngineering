import io
import json as json_lib

from core import db
from core import cache as core_cache
from core import config
from core import state as core_state
from chat import service as chat_service


PDF_MAX_BOYUT_MB = 20
PDF_MAX_SAYFA = 200


def belge_metin_cikar(pdf_bytes: bytes) -> str:
    """
    F1: pdfplumber ile PDF'ten düz metin çıkarır - 03_arxiv_pdf_parse.py'deki
    ile AYNI kütüphane/yaklaşım (x_tolerance=1, LaTeX/PDF üretimi metinlerde
    kelime yapışmasını önlüyor). Boyut/sayfa sınırı burada, gerçek parse
    işleminden ÖNCE kontrol edilir - kötü niyetli/aşırı büyük dosyalar
    işlenmeden reddedilir.
    """
    import pdfplumber

    boyut_mb = len(pdf_bytes) / (1024 * 1024)
    if boyut_mb > PDF_MAX_BOYUT_MB:
        raise ValueError(f"Dosya çok büyük ({boyut_mb:.1f}MB). Sınır: {PDF_MAX_BOYUT_MB}MB.")

    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        if len(pdf.pages) > PDF_MAX_SAYFA:
            raise ValueError(f"Dosya çok uzun ({len(pdf.pages)} sayfa). Sınır: {PDF_MAX_SAYFA} sayfa.")
        sayfalar = [sayfa.extract_text(x_tolerance=1) or "" for sayfa in pdf.pages]

    tam_metin = "\n".join(sayfalar).strip().replace("\x00", "")
    if not tam_metin:
        raise ValueError("PDF'ten metin çıkarılamadı (taranmış görüntü/boş dosya olabilir).")
    return tam_metin


def belge_kaydet(kullanici_id: str, conversation_id: str | None, dosya_adi: str, tam_metin: str) -> str:
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO yuklenen_belgeler (kullanici_id, conversation_id, dosya_adi, tam_metin) "
        "VALUES (%s, %s, %s, %s) RETURNING id",
        (kullanici_id, conversation_id, dosya_adi, tam_metin),
    )
    yeni_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(yeni_id)


def belge_getir(belge_id: str, kullanici_id: str) -> dict | None:
    """Sahiplik kontrolü SQL seviyesinde - sohbet_mesajlarini_getir ile AYNI desen.
    Ölü kod: hiçbir yerden çağrılmıyor (bkz. MODULERLESTIRME_PLANI.md Bölüm 5),
    davranışı bozmama kuralı gereği aynen taşınıyor."""
    satirlar = db.pgvector_sorgula(
        "SELECT dosya_adi, tam_metin, konu_analizi, embed_edildi_mi "
        "FROM yuklenen_belgeler WHERE id = %s AND kullanici_id = %s",
        (belge_id, kullanici_id),
    )
    if not satirlar:
        return None
    dosya_adi, tam_metin, konu_analizi, embed_edildi_mi = satirlar[0]
    return {
        "dosya_adi": dosya_adi, "tam_metin": tam_metin,
        "konu_analizi": konu_analizi, "embed_edildi_mi": embed_edildi_mi,
    }


def sohbetin_son_belgesini_getir(conversation_id: str) -> dict | None:
    """
    F1/Senaryo B: oncul_kaynagi_ozetle'nin 'son kaynak' desenine paralel -
    kullanıcı 'bu belgeye...' dediğinde hangi belgeden bahsettiğini kod
    seviyesinde çözer, LLM'e sormaya gerek bırakmaz. Bir sohbette birden
    fazla belge yüklenmişse EN SON yüklenen esas alınır.
    """
    satirlar = db.pgvector_sorgula(
        "SELECT id, dosya_adi, tam_metin, konu_analizi FROM yuklenen_belgeler "
        "WHERE conversation_id = %s ORDER BY created_at DESC LIMIT 1",
        (conversation_id,),
    )
    if not satirlar:
        return None
    belge_id, dosya_adi, tam_metin, konu_analizi = satirlar[0]
    return {
        "belge_id": str(belge_id), "dosya_adi": dosya_adi,
        "tam_metin": tam_metin, "konu_analizi": konu_analizi or {},
    }


KONU_ANALIZI_PROMPT = """Aşağıda bir kullanıcının yüklediği belgenin metni var. Bu belgeyi analiz et.

GÖREV:
1. Belgenin ne tür bir belge olduğunu belirle (akademik makale/tez, dava dosyası, rapor, vb.)
2. Belgenin ele aldığı 3-6 ana konuyu/iddiayı/soruyu çıkar - her biri, ilgili literatür/emsal
   aramasında kullanılabilecek KISA, ARAMA SORGUSU gibi bir ifade olsun (tam cümle değil,
   spesifik terim/kavram içersin).
3. Belgenin kısa (2-3 cümle) bir özetini çıkar.

SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:
{{"belge_turu": "...", "ozet": "...", "alt_konular": ["...", "...", ...]}}

BELGE METNİ (ilk kısım):
{metin}"""


async def belge_konu_analizi_yap(tam_metin: str, llm) -> dict:
    """
    F1: Senaryo B'nin (literatür/emsal karşılaştırma) arama sorgularını
    besleyecek yapılandırılmış analiz. Metnin tamamı değil ilk ~8000 karakteri
    veriliyor - çoğu akademik/hukuki belgede konu/amaç/iddia girişte netleşir,
    tamamını göndermek hem token maliyetini hem gecikmeyi gereksiz artırır.
    """
    from core.llm import _guvenli_llm_cagrisi

    prompt = KONU_ANALIZI_PROMPT.format(metin=tam_metin[:8000])
    yanit = await _guvenli_llm_cagrisi(llm, prompt)
    temiz = yanit.strip().replace("```json", "").replace("```", "").strip()
    try:
        return json_lib.loads(temiz)
    except json_lib.JSONDecodeError:
        return {"belge_turu": "bilinmiyor", "ozet": "", "alt_konular": []}


def belge_konu_analizini_guncelle(belge_id: str, konu_analizi: dict):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "UPDATE yuklenen_belgeler SET konu_analizi = %s WHERE id = %s",
        (json_lib.dumps(konu_analizi), belge_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def belge_embed_edildi_isaretle(belge_id: str):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("UPDATE yuklenen_belgeler SET embed_edildi_mi = TRUE WHERE id = %s", (belge_id,))
    conn.commit()
    cur.close()
    conn.close()


KARSILASTIRMA_PROMPT = """Aşağıda kullanıcının yüklediği bir belgeden alıntı ve, belgenin
"{tetikleyen_konu}" konusuyla eşleştiği için bulunmuş bir kaynağın (makale/karar) metni var.
Bu kaynağın kullanıcının belgesiyle NASIL ilişkili olduğunu değerlendir.

GÖREV: Şunlardan hangisi olduğuna karar ver ve açıkla:
- "destekliyor": Kaynak, kullanıcının belgesindeki bir iddiayı/yaklaşımı destekliyor veya güçlendiriyor
- "celisiyor": Kaynak, kullanıcının belgesiyle çelişen veya farklı bir sonuca varan bir bulgu içeriyor
- "ilgili_ek_bilgi": Kaynak doğrudan destekleme/çelişme değil ama konuya dair faydalı ek bağlam sunuyor
- "alakasiz": Kaynak, ilk bakışta ilgili görünse de gerçekte kullanıcının belgesiyle anlamlı bir bağlantısı yok

GEREKÇE KURALI (ÖNEMLİ): Gerekçende kaynağın SOMUT bir bulgusuna, yöntemine, sayısal
sonucuna veya spesifik bir tekniğine değin - kendi cümlelerinle özetle, aynen kopyalama.
"Bağlam sunuyor", "ilgili bir perspektif sağlıyor", "teorik bir çerçeve oluşturuyor" gibi
GENEL/SOYUT ifadelerden KAÇIN - kullanıcı gerekçeyi okuyunca kaynağın içeriğine dair somut
bir fikir edinebilmeli, sadece "alakalı" olduğunu değil.

SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:
{{"iliski": "...", "gerekce": "..."}}

KULLANICININ BELGESİNDEN ALINTI:
{belge_ozet}

BU KAYNAK "{tetikleyen_konu}" ARAMASIYLA BULUNDU. DEĞERLENDİRİLECEK KAYNAK:
Başlık: {kaynak_baslik}
İçerik: {kaynak_icerik}"""


async def _kaynak_degerlendir(llm, belge_ozet: str, kaynak: dict) -> dict:
    from core.llm import _guvenli_llm_cagrisi

    prompt = KARSILASTIRMA_PROMPT.format(
        belge_ozet=belge_ozet[:3000],
        tetikleyen_konu=kaynak.get("_tetikleyen_konu", "genel konu"),
        kaynak_baslik=kaynak.get("title", ""),
        kaynak_icerik=kaynak.get("icerik_ozeti", "")[:2000],
    )
    yanit = await _guvenli_llm_cagrisi(llm, prompt)
    temiz = yanit.strip().replace("```json", "").replace("```", "").strip()
    try:
        degerlendirme = json_lib.loads(temiz)
    except json_lib.JSONDecodeError:
        degerlendirme = {"iliski": "ilgili_ek_bilgi", "gerekce": ""}
    return {**kaynak, **degerlendirme}


async def belgeyi_literatur_ile_karsilastir_async(domain: str = None, source: str = None) -> dict:
    """
    F1/Senaryo B: Sohbette en son yüklenen belgenin alt konularının her biri
    için AYRI ARAMA yapar (cekirdek_kurallar'daki 'çok konulu sorguları ayır'
    ilkesinin belgeden türetilmiş hâli), her bulunan kaynağı belgeyle
    KARŞILAŞTIRMALI olarak değerlendirir - tek bir özet blob değil, her
    kaynak için ayrı gerekçe.
    """
    from core.llm import Settings
    from chat import retrieval as chat_retrieval  # döngüsel import'u kırmak için fonksiyon-içi (R5)

    conversation_id = core_state._aktif_conversation_id.get()
    if not conversation_id:
        return {"hata": "Aktif sohbet bulunamadı."}

    belge = sohbetin_son_belgesini_getir(conversation_id)
    if not belge:
        return {"hata": "Bu sohbette henüz yüklenmiş bir belge yok."}

    alt_konular = (belge["konu_analizi"] or {}).get("alt_konular", [])
    if not alt_konular:
        return {"hata": "Belgeden aranabilir alt konu çıkarılamadı."}

    belge_ozet = (belge["konu_analizi"] or {}).get("ozet", "") or belge["tam_metin"][:2000]

    # Free tier RPM sınırı (15/dk) çok dar - agent'ın kendi ReAct döngüsü
    # (her tool çağrısı arası da LLM harcıyor) zaten bu kotayı paylaşıyor.
    # alt_konuları en fazla 3'e indiriyoruz, aday sayısını da 6'ya sınırlıyoruz.
    MAX_KONU = 3
    MAX_ADAY = 6

    tum_adaylar = {}
    for konu in alt_konular[:MAX_KONU]:
        sonuclar = chat_retrieval.makale_ara(konu, domain=domain, source=source)
        for s in sonuclar:
            if s.get("link") and s["link"] not in tum_adaylar:
                s["_tetikleyen_konu"] = konu
                tum_adaylar[s["link"]] = s

    if not tum_adaylar:
        return {
            "belge_adi": belge["dosya_adi"],
            "degerlendirmeler": [],
            "mesaj": "Belgenin konularıyla eşleşen kaynak bulunamadı.",
        }

    adaylar_siniirli = list(tum_adaylar.values())[:MAX_ADAY]

    # SIRAYLA değerlendiriyoruz (gather DEĞİL) - eşzamanlı patlama yerine
    # her çağrı arası _guvenli_llm_cagrisi'nin zaten koyduğu 1.5sn bekleme
    # payını gerçekten işlevsel kılıyoruz, RPM'i yumuşak dağıtıyoruz.
    degerlendirmeler = []
    for aday in adaylar_siniirli:
        sonuc = await _kaynak_degerlendir(Settings.llm, belge_ozet, aday)
        degerlendirmeler.append(sonuc)

    anlamli = [d for d in degerlendirmeler if d.get("iliski") != "alakasiz"]

    return {
        "belge_adi": belge["dosya_adi"],
        "aranan_konular": alt_konular,
        "degerlendirmeler": anlamli,
    }


def _kisisel_belgeyi_embed_et(belge_id: str, dosya_adi: str, tam_metin: str, kullanici_id: str):
    """
    F1/Senaryo A: Belge ilk kez sorgulandığında (yükleme anında DEĞİL) chunk'layıp
    mevcut article_embeddings tablosuna yazar. owner_user_id VE kisisel_belge_id
    metadata'sı - izolasyonun iki katmanı: biri "kime ait", diğeri "hangi belgeye
    ait" (aynı kullanıcının birden fazla belgesi karışmasın diye).
    """
    from core.vector import vector_store
    from llama_index.core import Document, VectorStoreIndex, StorageContext
    from llama_index.core.node_parser import SentenceSplitter

    splitter = SentenceSplitter(chunk_size=1024, chunk_overlap=200)
    doc = Document(
        text=tam_metin,
        metadata={
            "title": dosya_adi,
            "link": f"kisisel:{belge_id}",
            "domain": config.KISISEL_BELGE_DOMAIN_ISARETI,
            "source": "kullanici_yuklemesi",
            "owner_user_id": kullanici_id,
            "kisisel_belge_id": belge_id,
        },
        doc_id=f"kisisel:{belge_id}",
    )
    nodes = splitter.get_nodes_from_documents([doc])
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    VectorStoreIndex(nodes=nodes, storage_context=storage_context)
    belge_embed_edildi_isaretle(belge_id)


async def kisisel_belgede_ara_async(sorgu: str) -> list[dict]:
    """
    F1/Senaryo A: Kullanıcının sohbette EN SON YÜKLEDİĞİ belgenin içeriğinde
    anlam bazlı arama yapar. owner_user_id filtresi _aktif_kullanici_id'den
    ZORLANIR (LLM'in verebileceği hiçbir parametre bunu değiştiremez) -
    makale_ara'daki domain zorlamasıyla BİREBİR aynı güvenlik deseni.

    Dönüş formatı makale_ara ile AYNI (list[dict], link/title/icerik_ozeti) -
    endpoint'lerin mevcut "isinstance(tool_output, list)" işleme mantığı
    ekstra kod gerekmeden bunu da kapsıyor.
    """
    from core.vector import index
    from llama_index.core.vector_stores.types import (
        MetadataFilters, MetadataFilter, FilterOperator, FilterCondition,
    )

    kullanici_id = core_state._aktif_kullanici_id.get()
    conversation_id = core_state._aktif_conversation_id.get()
    if not kullanici_id or not conversation_id:
        return []

    belge = sohbetin_son_belgesini_getir(conversation_id)
    if not belge:
        return []

    if not db.pgvector_sorgula(
        "SELECT embed_edildi_mi FROM yuklenen_belgeler WHERE id = %s", (belge["belge_id"],)
    )[0][0]:
        _kisisel_belgeyi_embed_et(belge["belge_id"], belge["dosya_adi"], belge["tam_metin"], kullanici_id)

    filtreler = [
        MetadataFilter(key="owner_user_id", value=kullanici_id, operator=FilterOperator.EQ),
        MetadataFilter(key="kisisel_belge_id", value=belge["belge_id"], operator=FilterOperator.EQ),
    ]
    metadata_filters = MetadataFilters(filters=filtreler, condition=FilterCondition.AND)

    retriever = index.as_retriever(similarity_top_k=8, filters=metadata_filters)
    nodes = retriever.retrieve(sorgu)

    return [
        {
            "title": belge["dosya_adi"],
            "link": f"kisisel:{belge['belge_id']}",
            "icerik_ozeti": n.text[:1500],
        }
        for n in nodes
    ]