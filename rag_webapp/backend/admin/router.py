from fastapi import APIRouter, Depends, HTTPException, Header

from admin import service as admin_service
from admin.schemas import AdminGirisIstegi, AyarlarIstegi, CacheSilIstegi, DomainsKaydetIstegi
from auth import service as auth_service
from auth.schemas import KullaniciAktiflikIstegi
from core import cache as core_cache
from core import domains as core_domains
from core import usage as core_usage


router = APIRouter()


@router.post("/admin/giris")
def admin_giris(istek: AdminGirisIstegi):
    token = admin_service.admin_giris_dogrula_ve_token_uret(istek.sifre, istek.cihaz, istek.konum)
    if token is None:
        return {"basarili": False}
    return {"basarili": True, "token": token}


@router.post("/admin/cikis")
def admin_cikis(authorization: str = Header(None)):
    if authorization and authorization.startswith("Bearer "):
        token = authorization.replace("Bearer ", "")
        admin_service.gecerli_admin_tokenlari.pop(token, None)
    return {"basarili": True}


@router.get("/admin/panel")
def admin_panel(yetki: bool = Depends(admin_service.admin_dogrula)):
    return {"mesaj": "Admin paneline hoş geldin"}


@router.get("/admin/ayarlar")
def admin_ayarlar_getir(yetki: bool = Depends(admin_service.admin_dogrula)):
    return {
        "isim": admin_service.sistem_ayari_getir("isim", ""),
        "tema": admin_service.sistem_ayari_getir("tema", "system"),
    }


@router.put("/admin/ayarlar")
def admin_ayarlar_kaydet(istek: AyarlarIstegi, yetki: bool = Depends(admin_service.admin_dogrula)):
    if istek.isim is not None:
        admin_service.sistem_ayari_kaydet("isim", istek.isim)
    if istek.tema is not None:
        admin_service.sistem_ayari_kaydet("tema", istek.tema)
    return {"basarili": True}


@router.get("/admin/girisler")
def admin_girisler(yetki: bool = Depends(admin_service.admin_dogrula)):
    return {"girisler": admin_service.admin_giris_loglarini_getir(5)}


@router.get("/admin/kullanim-detay")
def admin_kullanim_detay(yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    return {
        "kota": core_usage.gunluk_kullanim_getir(),
        "son_30_gun": core_usage.gunluk_kullanim_son_30_gun(),
        "rpm": core_usage.anlik_rpm(),
    }


@router.get("/admin/cache-listesi")
def admin_cache_listesi(yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    return {"cache": core_cache.cache_listesi(20), "istatistik": core_cache.cache_istatistikleri()}


@router.post("/admin/cache/sil")
def admin_cache_sil(istek: CacheSilIstegi, yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    core_cache.cache_sil(istek.anahtar)
    return {"basarili": True}


@router.post("/admin/cache/tumunu-sil")
def admin_cache_tumunu_sil(yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    core_cache.cache_tumunu_sil()
    return {"basarili": True}


@router.get("/admin/istatistikler")
def admin_istatistikler(yetki: bool = Depends(admin_service.admin_dogrula)):
    return {
        "kota": core_usage.gunluk_kullanim_getir(),
        "son_7_gun": core_usage.gunluk_kullanim_son_7_gun(),
        "cache": core_cache.cache_istatistikleri(),
    }


@router.get("/admin/domains-config")
def admin_domains_getir(yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    try:
        icerik = core_domains.domains_yaml_getir()
        return {"icerik": icerik}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Databricks'ten okunamadı: {e}")


@router.put("/admin/domains-config")
def admin_domains_kaydet(istek: DomainsKaydetIstegi, yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    try:
        core_domains.domains_yaml_kaydet(istek.icerik)
        return {"basarili": True}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Databricks'e yazılamadı: {e}")


@router.get("/admin/geri-bildirimler")
def admin_geri_bildirimler(yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    from chat import service as chat_service
    return {
        "geri_bildirimler": chat_service.geri_bildirim_listesi(50),
        "uyari": chat_service.begenmeme_uyarisi(),
        "arac_istatistikleri": chat_service.arac_bazli_begenmeme_orani(),
    }


@router.get("/admin/kullanicilar")
def admin_kullanicilari_listele(yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    return {"kullanicilar": auth_service.tum_kullanicilari_listele()}


@router.put("/admin/kullanicilar/{kullanici_id}/aktiflik")
def admin_kullanici_aktiflik_degistir(kullanici_id: str, istek: KullaniciAktiflikIstegi, yetki: dict = Depends(auth_service.admin_kullanici_dogrula)):
    if kullanici_id == yetki["kullanici_id"] and not istek.aktif:
        raise HTTPException(status_code=400, detail="Kendi hesabını banlayamazsın.")
    auth_service.kullanici_aktifligini_ayarla(kullanici_id, istek.aktif)
    return {"basarili": True}