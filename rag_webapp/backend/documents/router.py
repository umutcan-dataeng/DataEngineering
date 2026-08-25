from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form

from auth import service as auth_service
from chat import service as chat_service
from documents import service as documents_service


router = APIRouter()


@router.post("/belge-yukle")
async def belge_yukle(
    dosya: UploadFile = File(...),
    conversation_id: str | None = Form(None),
    oturum: dict = Depends(auth_service.kullanici_dogrula),
):
    from core.llm import Settings

    if dosya.content_type != "application/pdf":
        raise HTTPException(status_code=400, detail="Sadece PDF dosyaları kabul edilir.")

    if conversation_id and not chat_service.sohbet_sahibi_mi(conversation_id, oturum["kullanici_id"]):
        raise HTTPException(status_code=403, detail="Bu sohbete erişim yetkiniz yok.")

    pdf_bytes = await dosya.read()

    try:
        tam_metin = documents_service.belge_metin_cikar(pdf_bytes)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Ham PDF'i bellekten hiç diske yazmıyoruz - tam_metin çıkarıldıktan sonra
    # pdf_bytes referansı fonksiyon sonunda çöpe gidiyor, kalıcı iz bırakmıyor.

    belge_id = documents_service.belge_kaydet(oturum["kullanici_id"], conversation_id, dosya.filename, tam_metin)

    konu_analizi = await documents_service.belge_konu_analizi_yap(tam_metin, Settings.llm)
    documents_service.belge_konu_analizini_guncelle(belge_id, konu_analizi)

    return {
        "belge_id": belge_id,
        "dosya_adi": dosya.filename,
        "belge_turu": konu_analizi.get("belge_turu"),
        "ozet": konu_analizi.get("ozet"),
        "alt_konular": konu_analizi.get("alt_konular", []),
    }