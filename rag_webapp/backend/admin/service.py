import secrets
import time

from fastapi import Header, HTTPException

from core import config
from core import db


ADMIN_PASSWORD = config.ADMIN_PASSWORD
ADMIN_TOKEN_SURESI = config.ADMIN_TOKEN_SURESI

gecerli_admin_tokenlari = {}  # artık set değil, dict: {token: olusturulma_zamani}


def admin_dogrula(authorization: str = Header(None)):
    """
    Eski admin kontrolü - Bearer token bazlı, gecerli_admin_tokenlari RAM
    dict'inde tutuluyor (restart'ta düşer, admin için sorun değil - tek kişi,
    kendi restart ediyor). D3'te kullanıcı bazlı admin_kullanici_dogrula
    (auth/service.py) eklendi ama bu hâlâ bazı endpoint'lerde kullanılıyor
    (B5'te kaldırılacak, bkz. OLU_KOD_ENVANTERI değerlendirmesi).
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Yetkisiz erişim")
    token = authorization.replace("Bearer ", "")
    olusturulma_zamani = gecerli_admin_tokenlari.get(token)
    if olusturulma_zamani is None:
        raise HTTPException(status_code=401, detail="Geçersiz token")
    if time.time() - olusturulma_zamani > ADMIN_TOKEN_SURESI:
        del gecerli_admin_tokenlari[token]
        raise HTTPException(status_code=401, detail="Oturum süresi doldu, tekrar giriş yapın")
    return True


def admin_giris_dogrula_ve_token_uret(sifre: str, cihaz: str = None, konum: str = None) -> str | None:
    """
    ESKİ: main.py'deki admin_giris endpoint'inin gövdesiydi (satır 743-750).
    Router'a ince bir katman bırakmak için mantığı buraya taşıdım - endpoint
    artık sadece bu fonksiyonu çağırıp sonucu HTTP yanıtına çevirecek.
    Dönüş: token (başarılıysa) ya da None (şifre yanlışsa).
    """
    if sifre != ADMIN_PASSWORD:
        return None
    token = secrets.token_urlsafe(32)
    gecerli_admin_tokenlari[token] = time.time()
    admin_giris_logla(cihaz, konum)
    return token


def admin_giris_logla(cihaz: str = None, konum: str = None):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO admin_giris_loglari (cihaz, konum) VALUES (%s, %s)",
        (cihaz, konum),
    )
    conn.commit()
    cur.close()
    conn.close()


def admin_giris_loglarini_getir(n: int = 5) -> list[dict]:
    satirlar = db.pgvector_sorgula(
        "SELECT zaman, cihaz, konum FROM admin_giris_loglari ORDER BY zaman DESC LIMIT %s", (n,)
    )
    return [{"zaman": str(z), "cihaz": c, "konum": k} for z, c, k in satirlar]


def sistem_ayari_getir(anahtar: str, varsayilan: str = None) -> str:
    satirlar = db.pgvector_sorgula("SELECT deger FROM sistem_ayarlari WHERE anahtar = %s", (anahtar,))
    return satirlar[0][0] if satirlar else varsayilan


def sistem_ayari_kaydet(anahtar: str, deger: str):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO sistem_ayarlari (anahtar, deger) VALUES (%s, %s) "
        "ON CONFLICT (anahtar) DO UPDATE SET deger = %s",
        (anahtar, deger, deger),
    )
    conn.commit()
    cur.close()
    conn.close()