from datetime import date as _date

from fastapi import APIRouter, HTTPException, Request, Response, Depends, Cookie
from auth import service as auth_service
from auth.schemas import KayitIstegi, GirisIstegi , SifreSifirlamaIstegiModeli, SifreSifirlamaOnayIstegi, ProfilGuncelleIstegi

import secrets
import time
from urllib.parse import urlencode

import requests
from fastapi.responses import RedirectResponse

from core import config, db, email as core_email, usage as core_usage


router = APIRouter()
KULLANICI_GUNLUK_SORU_LIMITI = config.KULLANICI_GUNLUK_SORU_LIMITI

def _istemci_ip(request: Request) -> str:
    return request.client.host if request.client else "bilinmiyor"


@router.post("/kayit")
def kullanici_kayit(istek: KayitIstegi, request: Request, response: Response):
    ip = _istemci_ip(request)
    if auth_service.giris_denemesi_asiri_mi(ip, "kayit"):
        raise HTTPException(status_code=429, detail="Çok fazla deneme yapıldı, lütfen daha sonra tekrar deneyin.")

    email = istek.email.strip().lower()
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Geçersiz e-posta adresi.")
    if len(istek.sifre) < 8:
        raise HTTPException(status_code=400, detail="Şifre en az 8 karakter olmalı.")
    if not istek.ad.strip() or not istek.soyad.strip():
        raise HTTPException(status_code=400, detail="Ad ve soyad zorunlu.")
    if not istek.ulke.strip():
        raise HTTPException(status_code=400, detail="Ülke seçimi zorunlu.")
    try:
        _date.fromisoformat(istek.dogum_tarihi)
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Geçersiz doğum tarihi.")

    if auth_service.kullanici_email_ile_getir(email):
        # NOT: kayıtta "bu e-posta zaten kayıtlı" demek enumeration riski
        # taşımaz (login'in aksine) - kullanıcı zaten kendi e-postasını
        # deniyor, bu standart bir UX pattern'i. Giriş'te FARKLI davranıyoruz.
        auth_service.giris_denemesi_logla(ip, "kayit", False)
        raise HTTPException(status_code=409, detail="Bu e-posta adresi zaten kayıtlı.")

    sifre_hash = auth_service.sifre_hashle(istek.sifre)
    kullanici = auth_service.kullanici_olustur(
        email=email, sifre_hash=sifre_hash, eposta_dogrulandi=False,
        ad=istek.ad.strip(), soyad=istek.soyad.strip(),
        dogum_tarihi=istek.dogum_tarihi, ulke=istek.ulke.strip(),
    )
    auth_service.giris_denemesi_logla(ip, "kayit", True)

    dogrulama_token = auth_service.eposta_dogrulama_tokeni_olustur(kullanici["id"])
    # DÜZELTME: hardcoded localhost yerine config.BACKEND_BASE_URL - şifre
    # sıfırlama linki (sifre_sifirlama_iste) zaten config.FRONTEND_BASE_URL
    # kullanıyordu, bu link VPS'e taşınınca kırılıyordu (bkz. README known-issues #3).
    dogrulama_linki = f"{config.BACKEND_BASE_URL}/eposta-dogrula?token={dogrulama_token}"
    core_email.brevo_eposta_gonder(
        kullanici["email"],
        "E-posta adresini doğrula",
        f"""
        <p>Merhaba,</p>
        <p>Hesabını doğrulamak için <a href="{dogrulama_linki}">buraya tıkla</a>.</p>
        <p>Bu link 24 saat geçerlidir.</p>
        """,
    )

    token = auth_service.oturum_olustur(kullanici["id"])
    response.set_cookie(
        key="kullanici_token", value=token, httponly=True,
        max_age=auth_service.KULLANICI_TOKEN_SURESI, samesite="lax",
    )
    return {"basarili": True, "email": kullanici["email"], "eposta_dogrulandi": False}

@router.get("/google-giris")
def google_girise_yonlendir():
    state = secrets.token_urlsafe(16)
    auth_service._google_state_deposu[state] = time.time()

    parametreler = {
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": config.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(parametreler)
    return RedirectResponse(url)


@router.get("/google-callback")
def google_callback(code: str = None, state: str = None, error: str = None):
    if error or not code:
        return RedirectResponse(f"{config.FRONTEND_BASE_URL}?google_hata=1")

    # CSRF kontrolü: state 10 dakikadan eskiyse ya da hiç yoksa reddet
    olusturulma = auth_service._google_state_deposu.pop(state, None)
    if not olusturulma or (time.time() - olusturulma) > 600:
        return RedirectResponse(f"{config.FRONTEND_BASE_URL}?google_hata=1")

    # 1) Authorization code'u access token'a çevir
    token_yaniti = requests.post("https://oauth2.googleapis.com/token", data={
        "code": code,
        "client_id": config.GOOGLE_CLIENT_ID,
        "client_secret": config.GOOGLE_CLIENT_SECRET,
        "redirect_uri": config.GOOGLE_REDIRECT_URI,
        "grant_type": "authorization_code",
    })
    if not token_yaniti.ok:
        return RedirectResponse(f"{config.FRONTEND_BASE_URL}?google_hata=1")
    access_token = token_yaniti.json().get("access_token")

    # 2) Access token ile kullanıcı bilgisini çek
    profil_yaniti = requests.get(
        "https://www.googleapis.com/oauth2/v3/userinfo",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if not profil_yaniti.ok:
        return RedirectResponse(f"{config.FRONTEND_BASE_URL}?google_hata=1")
    profil = profil_yaniti.json()

    google_sub = profil.get("sub")
    email = (profil.get("email") or "").lower().strip()
    ad = profil.get("given_name")
    soyad = profil.get("family_name")
    eposta_dogrulandi_google = profil.get("email_verified", False)

    if not google_sub or not email:
        return RedirectResponse(f"{config.FRONTEND_BASE_URL}?google_hata=1")

    # 3) Kullanıcıyı bul ya da oluştur/birleştir
    kullanici = auth_service.kullanici_google_sub_ile_getir(google_sub)

    if not kullanici:
        mevcut_email_kullanicisi = auth_service.kullanici_email_ile_getir(email)
        if mevcut_email_kullanicisi:
            # D3 Ek-8: aynı e-posta ile önceden şifreyle kayıtlıysa, hesapları
            # OTOMATİK BİRLEŞTİR - yeni kullanıcı yaratma, mevcut hesaba google_sub ekle.
            auth_service.kullaniciya_google_sub_ekle(mevcut_email_kullanicisi["id"], google_sub)
            kullanici = auth_service.kullanici_email_ile_getir(email)
        else:
            auth_service.kullanici_olustur(
                email=email, sifre_hash=None, google_sub=google_sub,
                eposta_dogrulandi=eposta_dogrulandi_google,
                ad=ad, soyad=soyad, dogum_tarihi=None, ulke=None,
            )
            kullanici = auth_service.kullanici_email_ile_getir(email)

    if not kullanici["aktif"]:
        return RedirectResponse(f"{config.FRONTEND_BASE_URL}?google_hata=banli")

    ip = "google-oauth"
    auth_service.kullanici_girisini_logla(kullanici["id"], ip, "Google OAuth")
    token = auth_service.oturum_olustur(kullanici["id"])

    yanit = RedirectResponse(config.FRONTEND_BASE_URL)
    yanit.set_cookie(
        key="kullanici_token", value=token, httponly=True,
        max_age=auth_service.KULLANICI_TOKEN_SURESI, samesite="lax",
    )
    return yanit


@router.post("/giris")
def kullanici_giris(istek: GirisIstegi, request: Request, response: Response):
    ip = _istemci_ip(request)
    if auth_service.giris_denemesi_asiri_mi(ip, "giris"):
        raise HTTPException(status_code=429, detail="Çok fazla deneme yapıldı, lütfen daha sonra tekrar deneyin.")

    email = istek.email.strip().lower()
    kullanici = auth_service.kullanici_email_ile_getir(email)

    # D3 Ek-3: enumeration koruması - "e-posta yok" ile "şifre yanlış" için
    # AYNI hata mesajı ve AYNI HTTP kodu.
    GENEL_HATA = "E-posta veya şifre hatalı."

    if not kullanici or not kullanici["sifre_hash"]:
        # kullanıcı yok, YA DA sadece Google ile kayıtlı (şifresi yok)
        auth_service.giris_denemesi_logla(ip, "giris", False)
        raise HTTPException(status_code=401, detail=GENEL_HATA)

    if not auth_service.sifre_dogrula(istek.sifre, kullanici["sifre_hash"]):
        auth_service.giris_denemesi_logla(ip, "giris", False)
        raise HTTPException(status_code=401, detail=GENEL_HATA)

    if not kullanici["aktif"]:
        raise HTTPException(status_code=403, detail="Hesap askıya alınmış.")

    auth_service.giris_denemesi_logla(ip, "giris", True)
    auth_service.kullanici_girisini_logla(kullanici["id"], ip, request.headers.get("user-agent", "bilinmiyor"))
    token = auth_service.oturum_olustur(kullanici["id"])
    response.set_cookie(
        key="kullanici_token", value=token, httponly=True,
        max_age=auth_service.KULLANICI_TOKEN_SURESI, samesite="lax",
    )
    return {"basarili": True, "email": kullanici["email"], "eposta_dogrulandi": kullanici["eposta_dogrulandi"]}

@router.post("/sifre-sifirlama-iste")
def sifre_sifirlama_iste(istek: SifreSifirlamaIstegiModeli, request: Request):
    ip = _istemci_ip(request)
    if auth_service.giris_denemesi_asiri_mi(ip, "sifre-sifirlama"):
        raise HTTPException(status_code=429, detail="Çok fazla deneme yapıldı, lütfen daha sonra tekrar deneyin.")

    email = istek.email.strip().lower()
    kullanici = auth_service.kullanici_email_ile_getir(email)

    # ÖNEMLİ: kullanıcı yoksa ya da sadece Google ile kayıtlıysa (şifresi yok)
    # bile AYNI başarı mesajını döndürüyoruz - enumeration koruması.
    if kullanici and kullanici["sifre_hash"]:
        reset_token = auth_service.sifre_sifirlama_tokeni_olustur(kullanici["id"])
        sifirlama_linki = f"{config.FRONTEND_BASE_URL}?sifre_sifirla={reset_token}"
        core_email.brevo_eposta_gonder(
            kullanici["email"],
            "Şifre sıfırlama",
            f"""
            <p>Merhaba,</p>
            <p>Şifreni sıfırlamak için <a href="{sifirlama_linki}">buraya tıkla</a>.</p>
            <p>Bu link 1 saat geçerlidir. Bu isteği sen yapmadıysan bu e-postayı yok sayabilirsin.</p>
            """,
        )

    auth_service.giris_denemesi_logla(ip, "sifre-sifirlama", True)
    return {"basarili": True, "mesaj": "Eğer bu e-posta kayıtlıysa, sıfırlama linki gönderildi."}


@router.get("/sifre-sifirlama-dogrula")
def sifre_sifirlama_dogrula_endpoint(token: str):
    kullanici_id = auth_service.sifre_sifirlama_tokenini_dogrula(token)
    return {"gecerli": kullanici_id is not None}


@router.post("/sifre-sifirlama-onayla")
def sifre_sifirlama_onayla(istek: SifreSifirlamaOnayIstegi):
    kullanici_id = auth_service.sifre_sifirlama_tokenini_dogrula(istek.token)
    if not kullanici_id:
        raise HTTPException(status_code=400, detail="Link geçersiz ya da süresi dolmuş.")
    if len(istek.yeni_sifre) < 8:
        raise HTTPException(status_code=400, detail="Şifre en az 8 karakter olmalı.")

    # Yeni şifre eskisiyle aynı olamaz - kullanıcı_id ile mevcut hash'i çekip
    # karşılaştırıyoruz (email üzerinden değil, id daha kesin).
    satirlar = db.pgvector_sorgula("SELECT sifre_hash FROM kullanicilar WHERE id = %s", (kullanici_id,))
    mevcut_hash = satirlar[0][0] if satirlar else None
    if mevcut_hash and auth_service.sifre_dogrula(istek.yeni_sifre, mevcut_hash):
        raise HTTPException(status_code=400, detail="Yeni şifre eskisiyle aynı olamaz.")

    yeni_hash = auth_service.sifre_hashle(istek.yeni_sifre)
    auth_service.kullanici_sifre_guncelle(kullanici_id, yeni_hash)
    auth_service.sifre_sifirlama_tokenini_kullan(istek.token)
    auth_service.kullanicinin_tum_oturumlarini_sil(kullanici_id)
    return {"basarili": True}

@router.get("/eposta-dogrula")
def eposta_dogrula(token: str):
    kullanici_id = auth_service.eposta_dogrulama_tokenini_kullan(token)
    if not kullanici_id:
        return RedirectResponse(f"{config.FRONTEND_BASE_URL}?dogrulama_hata=1")
    return RedirectResponse(f"{config.FRONTEND_BASE_URL}?dogrulama_basarili=1")


@router.post("/eposta-dogrulama-gonder")
def eposta_dogrulama_yeniden_gonder(oturum: dict = Depends(auth_service.kullanici_dogrula)):
    profil = auth_service.kullanici_id_ile_getir(oturum["kullanici_id"])
    if profil["eposta_dogrulandi"]:
        return {"basarili": True, "zaten_dogrulanmis": True}
    dogrulama_token = auth_service.eposta_dogrulama_tokeni_olustur(oturum["kullanici_id"])
    dogrulama_linki = f"{config.BACKEND_BASE_URL}/eposta-dogrula?token={dogrulama_token}"
    gonderildi = core_email.brevo_eposta_gonder(
        profil["email"],
        "E-posta adresini doğrula",
        f'<p>Hesabını doğrulamak için <a href="{dogrulama_linki}">buraya tıkla</a>. Bu link 24 saat geçerlidir.</p>',
    )
    return {"basarili": gonderildi}


@router.post("/cikis")
def kullanici_cikis(response: Response, kullanici_token: str = Cookie(None)):
    if kullanici_token:
        auth_service.oturum_sil(kullanici_token)
    response.delete_cookie("kullanici_token")
    return {"basarili": True}


@router.get("/ben")
def ben_kimim(oturum: dict = Depends(auth_service.kullanici_dogrula)):
    profil = auth_service.kullanici_id_ile_getir(oturum["kullanici_id"])
    if not profil:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı.")
    return profil


@router.put("/ben")
def ben_guncelle(istek: ProfilGuncelleIstegi, oturum: dict = Depends(auth_service.kullanici_dogrula)):
    if not istek.ad.strip() or not istek.soyad.strip():
        raise HTTPException(status_code=400, detail="Ad ve soyad zorunlu.")
    auth_service.kullanici_bilgilerini_guncelle(oturum["kullanici_id"], istek.ad.strip(), istek.soyad.strip())
    return {"basarili": True}


@router.get("/hesabim/giris-gecmisi")
def hesabim_giris_gecmisi(oturum: dict = Depends(auth_service.kullanici_dogrula)):
    return {"gecmis": auth_service.kullanici_giris_gecmisi_getir(oturum["kullanici_id"], 10)}


@router.get("/hesabim/kullanim")
def hesabim_kullanim(oturum: dict = Depends(auth_service.kullanici_dogrula)):
    kota = core_usage.kullanici_kota_durumu_getir(oturum["kullanici_id"], KULLANICI_GUNLUK_SORU_LIMITI)
    kota["son_30_gun"] = core_usage.kullanici_kullanim_son_30_gun(oturum["kullanici_id"])
    return kota