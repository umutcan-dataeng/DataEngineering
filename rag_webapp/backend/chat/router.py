import json
import logging


from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from llama_index.core.llms import ChatMessage, MessageRole
from llama_index.core.agent.workflow import ToolCallResult, ToolCall, AgentStream
from llama_index.core.callbacks import CallbackManager, TokenCountingHandler

from auth import service as auth_service
from chat import service as chat_service
from chat import tools as chat_tools
from chat.schemas import SoruIstegi, BaslikGuncelleIstegi, GeriBildirimIstegi
from core import config
from core import domains as core_domains
from core import state as core_state
from core import usage as core_usage


router = APIRouter()
KULLANICI_GUNLUK_SORU_LIMITI = config.KULLANICI_GUNLUK_SORU_LIMITI
_logger = logging.getLogger(__name__)


@router.get("/domainler")
def domainler():
    return {"domainler": core_domains.domain_listesi_getir()}


@router.post("/sohbet")
def yeni_sohbet(oturum: dict = Depends(auth_service.kullanici_dogrula)):
    yeni_id = chat_service.yeni_sohbet_olustur(oturum["kullanici_id"])
    return {"conversation_id": yeni_id}


@router.get("/sohbetler")
def sohbetler(oturum: dict = Depends(auth_service.kullanici_dogrula)):
    return {"sohbetler": chat_service.sohbetleri_listele(oturum["kullanici_id"])}


@router.get("/sohbet/{conversation_id}")
def sohbet_getir(conversation_id: str, oturum: dict = Depends(auth_service.kullanici_dogrula)):
    if not chat_service.sohbet_sahibi_mi(conversation_id, oturum["kullanici_id"]):
        raise HTTPException(status_code=403, detail="Bu sohbete erişim yetkiniz yok.")
    return {"mesajlar": chat_service.sohbet_mesajlarini_getir(conversation_id, oturum["kullanici_id"])}


@router.put("/sohbet/{conversation_id}/baslik")
def sohbet_baslik_guncelle(conversation_id: str, istek: BaslikGuncelleIstegi, oturum: dict = Depends(auth_service.kullanici_dogrula)):
    chat_service.sohbet_adini_guncelle(conversation_id, istek.baslik, oturum["kullanici_id"])
    return {"basarili": True}


@router.delete("/sohbet/{conversation_id}/mesaj/{message_id}/sonrasi")
def sohbet_mesaj_sonrasini_sil(conversation_id: str, message_id: str, oturum: dict = Depends(auth_service.kullanici_dogrula)):
    chat_service.mesaj_ve_sonrasini_sil(conversation_id, message_id, oturum["kullanici_id"])
    return {"basarili": True}


@router.delete("/sohbet/{conversation_id}")
def sohbet_sil_endpoint(conversation_id: str, oturum: dict = Depends(auth_service.kullanici_dogrula)):
    chat_service.sohbet_sil(conversation_id, oturum["kullanici_id"])
    return {"basarili": True}


@router.post("/sor")
async def soru_sor(istek: SoruIstegi, oturum: dict = Depends(auth_service.kullanici_dogrula)):
    from core.llm import Settings

    core_state.aktif_kullaniciyi_ayarla(oturum["kullanici_id"])
    soru = istek.soru.strip()
    conversation_id = istek.conversation_id

    profil = auth_service.kullanici_id_ile_getir(oturum["kullanici_id"])
    if not profil["eposta_dogrulandi"]:
        raise HTTPException(status_code=403, detail="Soru sorabilmek için e-postanı doğrulaman gerekiyor.")

    if not core_usage.kullanici_kota_kontrol(oturum["kullanici_id"], KULLANICI_GUNLUK_SORU_LIMITI):
        raise HTTPException(status_code=429, detail="Günlük soru limitine ulaştınız. Yarın tekrar deneyin.")

    if soru.lower() == chat_service.DOGRULA_KOMUTU:
        onceki_cevap = core_state.sohbet_cevap_deposu.get(conversation_id, "")
        if not onceki_cevap:
            return {"cevap": "Doğrulanacak önceki bir cevap bulunamadı.", "kaynaklar": []}
        baglam = "\n\n".join(core_state.sohbet_baglam_deposu.get(conversation_id, []))
        sonuc = await chat_service.sadakat_kontrolu(onceki_cevap, baglam, Settings.llm)
        core_usage.gunluk_kullanim_arttir(1)
        core_usage.kullanici_kota_arttir(oturum["kullanici_id"])
        return {"cevap": f"🔍 Doğrulama sonucu:\n\n{sonuc}", "kaynaklar": []}

    if conversation_id:
        core_state.aktif_sohbeti_ayarla(conversation_id)
    core_state.aktif_domaini_ayarla(istek.aktif_domain)

    if conversation_id and not chat_service.sohbet_sahibi_mi(conversation_id, oturum["kullanici_id"]):
        raise HTTPException(status_code=403, detail="Bu sohbete erişim yetkiniz yok.")

    if conversation_id:
        chat_service.mesaj_kaydet(conversation_id, "user", soru)

    chat_history = [
        ChatMessage(
            role=MessageRole.USER if mesaj.rol == "user" else MessageRole.ASSISTANT,
            content=mesaj.icerik,
        )
        for mesaj in istek.gecmis
    ]

    agent_bu_istek = chat_service.agent_olustur(istek.kullanici_talimati)
    handler = agent_bu_istek.run(user_msg=soru, chat_history=chat_history)

    kaynaklar = {}
    kaynak_icerikleri = {}  # C-R3: link -> icerik, kanit_sentezi_uret'e beslenecek
    baglam_parcalari = []
    kullanilan_toollar = []

    async for event in handler.stream_events():
        if isinstance(event, ToolCallResult):
            _logger.info("tool_çağrıldı=%s argümanlar=%s", event.tool_name, event.tool_kwargs)
            kullanilan_toollar.append(event.tool_name)
            tool_output = event.tool_output.raw_output

            if isinstance(tool_output, list):
                for item in tool_output:
                    if isinstance(item, dict) and item.get("link"):
                        kaynaklar[item["link"]] = item.get("title")
                        icerik = item.get("icerik_ozeti") or item.get("icerik")
                        if icerik:
                            baglam_parcalari.append(f"[{item.get('title')}]\n{icerik}")
                            kaynak_icerikleri[item["link"]] = icerik

            elif isinstance(tool_output, dict) and "kaynaklar" in tool_output:
                for item in tool_output["kaynaklar"]:
                    if item.get("link"):
                        kaynaklar[item["link"]] = item.get("title")
                if tool_output.get("ozet"):
                    baglam_parcalari.append(f"[Özet]\n{tool_output['ozet']}")

            elif isinstance(tool_output, dict) and "degerlendirmeler" in tool_output:
                if tool_output.get("hata"):
                    baglam_parcalari.append(f"[Belge Karşılaştırma Hatası]\n{tool_output['hata']}")
                for item in tool_output["degerlendirmeler"]:
                    if item.get("link"):
                        kaynaklar[item["link"]] = item.get("title")
                        baglam_parcalari.append(
                            f"[{item.get('title')}] İlişki: {item.get('iliski')}\n"
                            f"Gerekçe: {item.get('gerekce')}"
                        )
            elif isinstance(tool_output, dict) and tool_output.get("gorsel_bulundu"):
                core_state.son_gorsel_yukunu_al_ve_temizle(conversation_id)  # /sor SSE göndermez, ama yan kanalı temizle
                baglam_parcalari.append(
                    f"[Görsel - {tool_output.get('gorsel_tipi')}]: {tool_output.get('aciklama')}"
                )
            elif isinstance(tool_output, dict) and "hata" in tool_output and not tool_output.get("gorsel_bulundu"):
                baglam_parcalari.append(f"[Görsel Bulunamadı]: {tool_output['hata']}")

    sonuc = await handler

    kaynaklar_listesi = [{"title": t, "link": l} for l, t in kaynaklar.items()]

    kanit_sentezi = None
    if core_state.aktif_domaini_getir() == "tip" and len(kaynaklar) >= 2:
        kaynaklar_icerikli = [
            {"link": link, "title": title, "icerik": kaynak_icerikleri.get(link, "")}
            for link, title in kaynaklar.items()
        ]
        kanit_sentezi = await chat_service.kanit_sentezi_uret(str(sonuc), kaynaklar_icerikli, Settings.llm)

    if conversation_id:
        chat_service.mesaj_kaydet(conversation_id, "assistant", str(sonuc), kaynaklar_listesi,
                                   kanit_sentezi=kanit_sentezi)

    core_usage.kullanici_kota_arttir(oturum["kullanici_id"])

    return {
        "cevap": str(sonuc),
        "kaynaklar": kaynaklar_listesi,
        "kullanilan_toollar": [chat_tools.TOOL_ETIKETLERI.get(t, t) for t in set(kullanilan_toollar)],
        "kanit_sentezi": kanit_sentezi,
    }


def sse(veri: dict) -> str:
    return f"data: {json.dumps(veri, ensure_ascii=False)}\n\n"


@router.get("/kullanim-limiti")
def kullanim_limiti():
    return core_usage.gunluk_kullanim_getir()


@router.put("/mesaj/{message_id}/geri-bildirim")
def mesaj_geri_bildirim(message_id: str, istek: GeriBildirimIstegi):
    if istek.tip not in ("begeni", "begenmeme"):
        raise HTTPException(status_code=400, detail="Geçersiz geri bildirim tipi")
    chat_service.geri_bildirim_kaydet(message_id, istek.tip, istek.yorum)
    return {"basarili": True}


@router.post("/sor-stream")
async def soru_sor_stream(istek: SoruIstegi, oturum: dict = Depends(auth_service.kullanici_dogrula)):
    from core.llm import Settings

    soru = istek.soru.strip()
    conversation_id = istek.conversation_id

    profil = auth_service.kullanici_id_ile_getir(oturum["kullanici_id"])
    if not profil["eposta_dogrulandi"]:
        raise HTTPException(status_code=403, detail="Soru sorabilmek için e-postanı doğrulaman gerekiyor.")

    if not core_usage.kullanici_kota_kontrol(oturum["kullanici_id"], KULLANICI_GUNLUK_SORU_LIMITI):
        raise HTTPException(status_code=429, detail="Günlük soru limitine ulaştınız. Yarın tekrar deneyin.")

    if conversation_id and not chat_service.sohbet_sahibi_mi(conversation_id, oturum["kullanici_id"]):
        raise HTTPException(status_code=403, detail="Bu sohbete erişim yetkiniz yok.")

    # DÜZELTME (C-revize/C-R1): "doğrula" komutu /sor'da vardı ama /sor-stream'e
    # HİÇ taşınmamıştı (modülerleştirme sırasında unutulmuş) - frontend artık
    # /sor-stream'i kullandığı için bu özellik pratikte ÇALIŞMIYORDU. /sor'daki
    # AYNI davranış (kullanıcı mesajı KAYDEDİLMEZ, agent hiç çalışmaz, sadece
    # sadakat_kontrolu tetiklenir) burada da, akışın EN BAŞINDA (mesaj_kaydet'ten
    # ÖNCE) uygulanıyor - /sor ile birebir aynı sıra.
    if soru.lower() == chat_service.DOGRULA_KOMUTU:
        async def dogrula_uretici():
            from core.llm import Settings
            onceki_cevap = core_state.sohbet_cevap_deposu.get(conversation_id, "")
            if not onceki_cevap:
                yield sse({"tip": "final", "cevap": "Doğrulanacak önceki bir cevap bulunamadı.", "kaynaklar": [], "kullanilan_toollar": []})
                return
            baglam = "\n\n".join(core_state.sohbet_baglam_deposu.get(conversation_id, []))
            sonuc = await chat_service.sadakat_kontrolu(onceki_cevap, baglam, Settings.llm)
            core_usage.gunluk_kullanim_arttir(1)
            core_usage.kullanici_kota_arttir(oturum["kullanici_id"])
            yield sse({"tip": "final", "cevap": f"🔍 Doğrulama sonucu:\n\n{sonuc}", "kaynaklar": [], "kullanilan_toollar": []})

        return StreamingResponse(dogrula_uretici(), media_type="text/event-stream")

    kullanici_mesaj_id = None
    if conversation_id:
        kullanici_mesaj_id = chat_service.mesaj_kaydet(conversation_id, "user", soru)

    chat_history = [
        ChatMessage(
            role=MessageRole.USER if mesaj.rol == "user" else MessageRole.ASSISTANT,
            content=mesaj.icerik,
        )
        for mesaj in istek.gecmis
    ]

    async def olay_uretici():
        try:
            core_state.aktif_kullaniciyi_ayarla(oturum["kullanici_id"])
            if conversation_id:
                core_state.aktif_sohbeti_ayarla(conversation_id)
            core_state.aktif_domaini_ayarla(istek.aktif_domain)

            yield sse({"tip": "user_mesaj_id", "mesaj_id": kullanici_mesaj_id})

            token_sayaci = TokenCountingHandler()
            Settings.callback_manager = CallbackManager([token_sayaci])

            agent_bu_istek = chat_service.agent_olustur(istek.kullanici_talimati)
            handler = agent_bu_istek.run(user_msg=soru, chat_history=chat_history)

            kaynaklar = {}
            kaynak_icerikleri = {}  # C-R3: link -> icerik
            baglam_parcalari = []
            kullanilan_toollar = []
            son_gorseller = []

            async for event in handler.stream_events():
                if isinstance(event, ToolCall):
                    yield sse({"tip": "tool_start", "tool": event.tool_name})

                elif isinstance(event, ToolCallResult):
                    _logger.info("tool_çağrıldı=%s argümanlar=%s", event.tool_name, event.tool_kwargs)
                    kullanilan_toollar.append(event.tool_name)
                    yield sse({"tip": "tool_end", "tool": event.tool_name})

                    tool_output = event.tool_output.raw_output
                    if isinstance(tool_output, list):
                        for item in tool_output:
                            if isinstance(item, dict) and item.get("link"):
                                kaynaklar[item["link"]] = item.get("title")
                                icerik = item.get("icerik_ozeti") or item.get("icerik")
                                if icerik:
                                    baglam_parcalari.append(f"[{item.get('title')}]\n{icerik}")
                                    kaynak_icerikleri[item["link"]] = icerik
                    elif isinstance(tool_output, dict) and "kaynaklar" in tool_output:
                        for item in tool_output["kaynaklar"]:
                            if item.get("link"):
                                kaynaklar[item["link"]] = item.get("title")
                        if tool_output.get("ozet"):
                            baglam_parcalari.append(f"[Özet]\n{tool_output['ozet']}")
                    elif isinstance(tool_output, dict) and "degerlendirmeler" in tool_output:
                        if tool_output.get("hata"):
                            baglam_parcalari.append(f"[Belge Karşılaştırma Hatası]\n{tool_output['hata']}")
                        for item in tool_output["degerlendirmeler"]:
                            if item.get("link"):
                                kaynaklar[item["link"]] = item.get("title")
                                baglam_parcalari.append(
                                    f"[{item.get('title')}] İlişki: {item.get('iliski')}\n"
                                    f"Gerekçe: {item.get('gerekce')}"
                                )
                    elif isinstance(tool_output, dict) and tool_output.get("gorsel_bulundu"):
                        gorsel_yuku = core_state.son_gorsel_yukunu_al_ve_temizle(conversation_id)
                        if gorsel_yuku:
                            gorsel_verisi = {
                                "base64": gorsel_yuku["base64"],
                                "mime": gorsel_yuku["mime"],
                                "aciklama": tool_output.get("aciklama", ""),
                                "gorsel_tipi": tool_output.get("gorsel_tipi", "diger"),
                            }
                            son_gorseller.append(gorsel_verisi)
                            yield sse({"tip": "gorsel", **gorsel_verisi})
                        baglam_parcalari.append(
                            f"[Görsel - {tool_output.get('gorsel_tipi')}]: {tool_output.get('aciklama')}"
                        )
                    elif isinstance(tool_output, dict) and "hata" in tool_output and not tool_output.get("gorsel_bulundu"):
                        baglam_parcalari.append(f"[Görsel Bulunamadı]: {tool_output['hata']}")

                elif isinstance(event, AgentStream):
                    if event.delta:
                        yield sse({"tip": "token", "metin": event.delta})

            sonuc = await handler

            if conversation_id:
                core_state.sohbet_baglam_deposu[conversation_id] = baglam_parcalari
                core_state.sohbet_cevap_deposu[conversation_id] = str(sonuc)

            kaynaklar_listesi = [{"title": t, "link": l} for l, t in kaynaklar.items()]
            etiketli_toollar = [chat_tools.TOOL_ETIKETLERI.get(t, t) for t in set(kullanilan_toollar)]
            toplam_llm_cagri = len(token_sayaci.llm_token_counts)
            toplam_token = token_sayaci.total_llm_token_count
            core_usage.gunluk_kullanim_arttir(max(toplam_llm_cagri, 1), toplam_token)

            kanit_sentezi = None
            if core_state.aktif_domaini_getir() == "tip" and len(kaynaklar) >= 2:
                kaynaklar_icerikli = [
                    {"link": link, "title": title, "icerik": kaynak_icerikleri.get(link, "")}
                    for link, title in kaynaklar.items()
                ]
                kanit_sentezi = await chat_service.kanit_sentezi_uret(str(sonuc), kaynaklar_icerikli, Settings.llm)

            mesaj_id = None
            if conversation_id:
                mesaj_id = chat_service.mesaj_kaydet(conversation_id, "assistant", str(sonuc), kaynaklar_listesi,
                                                       etiketli_toollar, son_gorseller, kanit_sentezi)

            core_usage.kullanici_kota_arttir(oturum["kullanici_id"])

            yield sse({
                "tip": "final",
                "cevap": str(sonuc),
                "kaynaklar": kaynaklar_listesi,
                "kullanilan_toollar": etiketli_toollar,
                "token_kullanimi": {"toplam": toplam_token, "cagri_sayisi": toplam_llm_cagri},
                "mesaj_id": mesaj_id,
                "kanit_sentezi": kanit_sentezi,
            })
        except Exception as e:
            # Akış ortasında (LLM 429'u, RPD tükenmesi, beklenmedik hata) çökme
            # yerine kullanıcıya ANLAŞILIR bir mesaj gönderiyoruz.
            hata_metni = str(e)
            if "429" in hata_metni or "RESOURCE_EXHAUSTED" in hata_metni:
                kullanici_mesaji = "Şu an çok fazla istek var, lütfen birkaç saniye sonra tekrar dene."
            else:
                kullanici_mesaji = "Beklenmedik bir hata oluştu, lütfen tekrar dene."
            _logger.error("sor-stream hata: %s", hata_metni[:500])
            yield sse({"tip": "final", "cevap": kullanici_mesaji, "kaynaklar": [], "kullanilan_toollar": []})

    return StreamingResponse(olay_uretici(), media_type="text/event-stream")