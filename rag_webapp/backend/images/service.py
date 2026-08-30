import base64
import json as json_lib
import logging

from core import db
from core import cache as core_cache
from core import state as core_state
from chat import service as chat_service

_logger = logging.getLogger(__name__)


def _makale_kaynak_bilgisini_getir(link: str) -> dict | None:
    """Bir makalenin source_type/extra'sını pgvector'daki (embed edilmiş)
    metadata'dan çeker - Databricks'e ayrıca gitmeye gerek yok, zaten yazılmıştı."""
    satirlar = db.pgvector_sorgula(
        "SELECT DISTINCT metadata_->>'source_type', metadata_->>'extra' "
        "FROM data_article_embeddings WHERE metadata_->>'link' = %s LIMIT 1",
        (link,),
    )
    if not satirlar:
        return None
    source_type, extra_ham = satirlar[0]
    extra = json_lib.loads(extra_ham) if extra_ham else {}
    return {"source_type": source_type, "extra": extra}


def _arxiv_gorselleri_cikar(pdf_url: str) -> list[dict]:
    """
    pdfplumber ile PDF'i indirip her sayfadaki görselleri kırpar. Caption
    (figür başlığı) TAM doğru tespit edilemiyor - MVP olarak o sayfanın
    tüm metnini bağlam olarak veriyoruz (Gemini Vision zaten caption'ı
    kendi bulup ayıklayabilir, tam hassas bounding box'a gerek yok).
    """
    import pdfplumber, io, requests

    response = requests.get(pdf_url, timeout=30)
    response.raise_for_status()

    gorseller = []
    with pdfplumber.open(io.BytesIO(response.content)) as pdf:
        for sayfa_no, sayfa in enumerate(pdf.pages):
            if not sayfa.images:
                continue
            for i, img in enumerate(sayfa.images):
                try:
                    kirpilan = sayfa.crop((img["x0"], img["top"], img["x1"], img["bottom"]))
                    resim = kirpilan.to_image(resolution=300)
                    buf = io.BytesIO()
                    resim.original.save(buf, format="PNG")

                    # Bağlam metni artık SAYFANIN TAMAMI değil, görselin HEMEN
                    # ALTINDAKİ dar bant (figür başlıkları genelde görselin
                    # altında kısa bir satırda olur - "Fig. 6: ..." gibi).
                    baslik_bandi_alt = min(img["bottom"] + 40, sayfa.height)
                    try:
                        baglam = sayfa.crop((0, img["bottom"], sayfa.width, baslik_bandi_alt)).extract_text() or ""
                    except Exception:
                        baglam = ""
                    if not baglam.strip():
                        baslik_bandi_ust = max(img["top"] - 40, 0)
                        try:
                            baglam = sayfa.crop((0, baslik_bandi_ust, sayfa.width, img["top"])).extract_text() or ""
                        except Exception:
                            baglam = ""

                    gorseller.append({
                        "index": len(gorseller),
                        "sayfa": sayfa_no + 1,
                        "baglam_metni": baglam[:500] or f"Sayfa {sayfa_no + 1}'deki görsel",
                        "base64": base64.b64encode(buf.getvalue()).decode(),
                        "mime": "image/png",
                    })
                except Exception as e:
                    _logger.warning("görsel kırpma hatası (sayfa %d, görsel %d): %s", sayfa_no + 1, i, e)
    return gorseller


def _pubmed_gorselleri_cikar(pmcid: str) -> list[dict]:
    """
    Europe PMC'nin fullTextXML'inden <fig> elemanlarını çıkarır. Görsel
    binary'sine erişim NCBI'nin bilinen 'bin' deseniyle deneniyor - bu
    desen CANLI DOĞRULANMADI, ilk kullanımda ayarlama gerekebilir.
    """
    import requests, xml.etree.ElementTree as ET

    HEADERS = {"User-Agent": "ArticlesPipeline/1.0 (mailto:umutcan.okumus23@gmail.com)"}
    ham = requests.get(
        f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML",
        headers=HEADERS, timeout=30,
    ).text
    kok = ET.fromstring(ham)

    gorseller = []
    for fig in kok.findall(".//fig"):
        label = fig.findtext("label") or ""
        caption_el = fig.find("caption")
        caption = "".join(caption_el.itertext()).strip() if caption_el is not None else ""
        graphic = fig.find("graphic")
        if graphic is None:
            continue
        href = graphic.get("{http://www.w3.org/1999/xlink}href") or graphic.get("href")
        if not href:
            continue
        if not href.lower().endswith((".jpg", ".png", ".jpeg", ".gif")):
            href_dosya = f"{href}.jpg"
        else:
            href_dosya = href

        gorsel_url = f"https://www.ncbi.nlm.nih.gov/pmc/articles/{pmcid}/bin/{href_dosya}"
        try:
            resim_yaniti = requests.get(gorsel_url, headers=HEADERS, timeout=20)
            if resim_yaniti.status_code != 200 or not resim_yaniti.content:
                # DEBUG: bu deseni docstring zaten "canlı doğrulanmadı, ilk
                # kullanımda ayarlama gerekebilir" diye işaretlemişti - 404
                # burada BEKLENEN bir durum olabilir (yanlış URL deseni),
                # WARNING yerine DEBUG ki normal akışta gürültü yapmasın.
                _logger.debug("pubmed görsel bulunamadı: %s", gorsel_url)
                continue
            gorseller.append({
                "index": len(gorseller),
                "baglam_metni": f"{label}: {caption}"[:1000],
                "base64": base64.b64encode(resim_yaniti.content).decode(),
                "mime": "image/jpeg",
            })
        except Exception as e:
            _logger.warning("pubmed görsel hatası (%s): %s", gorsel_url, e)
    return gorseller


def _en_yakin_kaynagi_bul(kaynaklar: list[dict], ipucu: str) -> dict | None:
    """
    Kaynaklar listesindeki başlıklar arasından ipucuyla en çok örtüşeni bulur.
    Önce basit alt-dize eşleşmesi (hızlı, deterministik), bulunamazsa
    embedding benzerliği (agent farklı kelimelerle parafraz ettiyse yine de
    eşleşsin).

    NOT: chat/tools.py'deki _en_yakin_kaynagi_bul ile AYNI mantık - orijinal
    tools.py'de de bu fonksiyon TEK bir yerde tanımlıydı ve hem
    oncul_kaynagi_ozetle_async (chat) hem gorseli_getir_async (images)
    tarafından kullanılıyordu. Modülerleştirirken tek dosyaya bağımlılık
    yaratmamak için buraya da kopyaladık (chat.tools'a bağımlı olmak yerine).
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


async def _gorselleri_getir_ve_cachele(link: str, source_type: str, extra: dict) -> list[dict]:
    anahtar = f"gorsel_liste:v1:{link}"

    async def hesapla():
        if source_type == "arxiv_api":
            pdf_url = extra.get("pdf_url")
            if not pdf_url:
                return json_lib.dumps([])
            return json_lib.dumps(_arxiv_gorselleri_cikar(pdf_url))
        elif source_type == "pubmed_api":
            pmcid = extra.get("pmcid")
            if not pmcid:
                return json_lib.dumps([])
            return json_lib.dumps(_pubmed_gorselleri_cikar(pmcid))
        else:
            return json_lib.dumps([])

    sonuc = await core_cache.cache_ile_calistir(anahtar, hesapla)
    return json_lib.loads(sonuc)


def _en_iyi_gorseli_bul(gorseller: list[dict], sorgu: str) -> dict | None:
    """Sorgu ile her görselin bağlam metni arasında embedding benzerliği -
    figür başlığı en çok örtüşen görsel seçilir."""
    if not gorseller:
        return None
    from core.llm import Settings
    sorgu_vektor = Settings.embed_model.get_query_embedding(sorgu)
    en_iyi, en_iyi_skor = None, -1
    for g in gorseller:
        baglam_vektor = Settings.embed_model.get_text_embedding(g["baglam_metni"] or "görsel")
        skor = sum(a * b for a, b in zip(sorgu_vektor, baglam_vektor))
        if skor > en_iyi_skor:
            en_iyi_skor, en_iyi = skor, g
    return en_iyi


GORSEL_ANALIZ_PROMPT = """Bu görüntüyü incele. Görüntünün makaledeki bağlamı (varsa figür
başlığı) şudur: "{baglam}"

Önce TÜRÜNÜ belirle:
- "tablo": satır/sütun yapılı veri tablosu
- "grafik_diyagram": çizgi/çubuk grafik, akış şeması, mimari diyagram
- "tibbi_gorsel": histoloji/mikroskopi kesiti, radyografi/MR/BT görüntüsü, klinik fotoğraf
- "diger": yukarıdakilere girmeyen herhangi bir görsel

SONRA türüne göre açıklama üret:
- tablo ise: hücre değerlerini BİREBİR markdown tabloya dök, yorum katma.
- grafik_diyagram ise: eksenleri, trendi, ana bulguyu betimle.
- tibbi_gorsel ise: SADECE GÖRÜNÜR özellikleri nötr, tanımlayıcı dille anlat. KESİN TANI
  KOYMA, "bu kanserdir/normaldir" gibi ifadeler KULLANMA - bağlam metninde (figür başlığı)
  açıkça yazan bir tanı/yapı varsa onu aktarabilirsin, ama kendi başına yorum katma.
- diger ise: genel, nötr bir açıklama yap.

SADECE aşağıdaki JSON'u döndür:
{{"tip": "tablo|grafik_diyagram|tibbi_gorsel|diger", "aciklama": "..."}}"""


async def _gorsel_analizini_getir_ve_cachele(link: str, gorsel: dict, llm) -> dict:
    anahtar = f"gorsel_analiz:v1:{link}:{gorsel['index']}"

    async def hesapla():
        from llama_index.core.llms import ChatMessage, TextBlock, ImageBlock

        gorsel_bytes = base64.b64decode(gorsel["base64"])
        prompt = GORSEL_ANALIZ_PROMPT.format(baglam=gorsel["baglam_metni"][:500])

        # DÜZELTME: acomplete()'in image_documents parametresi standart LLM
        # sınıfında (GoogleGenAI) YOK SAYILIYORDU. Görsel girişi artık
        # ChatMessage + ImageBlock ile, achat() üzerinden.
        mesaj = ChatMessage(
            role="user",
            blocks=[
                TextBlock(text=prompt),
                ImageBlock(image=gorsel_bytes, image_mimetype=gorsel["mime"]),
            ],
        )
        from core.llm import GEMINI_ESZAMANLI_LIMIT
        async with GEMINI_ESZAMANLI_LIMIT:
            yanit = await llm.achat([mesaj])

        temiz = str(yanit.message.content).strip().replace("```json", "").replace("```", "").strip()
        try:
            return json_lib.dumps(json_lib.loads(temiz))
        except json_lib.JSONDecodeError:
            _logger.warning("görsel analiz JSON parse hatası, ham yanıt: %r", temiz[:300])
            return json_lib.dumps({"tip": "diger", "aciklama": "Görsel analiz edilemedi."})

    sonuc = await core_cache.cache_ile_calistir(anahtar, hesapla)
    return json_lib.loads(sonuc)


async def gorseli_getir_async(sorgu: str, makale_ipucu: str) -> dict:
    """
    Sohbette EN SON gösterilen kaynaklardan, makale_ipucu ile eşleşenin
    içindeki sorguya en yakın görseli bulur, analiz eder, base64 + açıklama
    döndürür. chat/router.py'de /sor-stream ayrı bir SSE event'i olarak işler.
    """
    conversation_id = core_state._aktif_conversation_id.get()
    if not conversation_id:
        return {"hata": "Aktif sohbet bulunamadı."}

    kaynaklar = chat_service.son_kaynaklari_getir(conversation_id)
    if not kaynaklar:
        return {"hata": "Bu sohbette henüz gösterilmiş bir kaynak yok."}

    hedef = _en_yakin_kaynagi_bul(kaynaklar, makale_ipucu)
    if not hedef:
        return {"hata": "Belirtilen makale kaynaklar arasında bulunamadı."}

    link = hedef.get("link")
    bilgi = _makale_kaynak_bilgisini_getir(link)
    if not bilgi:
        return {"hata": "Bu kaynağın kaynak bilgisi bulunamadı."}

    if bilgi["source_type"] not in ("arxiv_api", "pubmed_api"):
        return {"hata": "Bu kaynak türü için görsel çıkarma henüz desteklenmiyor."}

    gorseller = await _gorselleri_getir_ve_cachele(link, bilgi["source_type"], bilgi["extra"])
    if not gorseller:
        return {"hata": "Bu makalede çıkarılabilen görsel bulunamadı."}

    en_iyi = _en_iyi_gorseli_bul(gorseller, sorgu)
    if not en_iyi:
        return {"hata": "Sorguyla eşleşen bir görsel bulunamadı."}

    from core.llm import Settings
    analiz = await _gorsel_analizini_getir_ve_cachele(link, en_iyi, Settings.llm)

    # base64 artık LLM'e DÖNMÜYOR (agent'ın bağlamına otomatik eklenip token
    # patlamasına yol açıyordu). Ağır veri paylaşılan sözlüğe konuyor
    # (contextvar DEĞİL - Task sınırını aşamıyordu), LLM'e sadece hafif
    # açıklama dönüyor.
    core_state._gorsel_yuku_deposu[conversation_id] = {"base64": en_iyi["base64"], "mime": en_iyi["mime"]}

    return {
        "gorsel_bulundu": True,
        "gorsel_tipi": analiz["tip"],
        "aciklama": analiz["aciklama"],
        "makale_baslik": hedef.get("title"),
    }