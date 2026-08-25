import bcrypt
from fastapi import Cookie, Depends, HTTPException

from core import config
from core import db


KULLANICI_TOKEN_SURESI = config.KULLANICI_TOKEN_SURESI


def sifre_hashle(sifre: str) -> str:
    """bcrypt otomatik salt üretir, hash'in içine gömer - ayrı salt saklamaya
    gerek yok. Dönen string zaten "$2b$..." formatında, DB'ye direkt yazılır."""
    return bcrypt.hashpw(sifre.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def sifre_dogrula(sifre: str, hash_degeri: str) -> bool:
    return bcrypt.checkpw(sifre.encode("utf-8"), hash_degeri.encode("utf-8"))


def kullanici_olustur(email: str, sifre_hash: str = None, google_sub: str = None,
                       eposta_dogrulandi: bool = False, ad: str = None, soyad: str = None,
                       dogum_tarihi: str = None, ulke: str = None) -> dict:
    """dogum_tarihi: 'YYYY-MM-DD' formatında string bekleniyor, psycopg2 bunu
    otomatik DATE'e çevirir. Google OAuth akışında bu alanlar None kalabilir."""
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanicilar (email, sifre_hash, google_sub, eposta_dogrulandi, "
        "ad, soyad, dogum_tarihi, ulke) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, email",
        (email.lower().strip(), sifre_hash, google_sub, eposta_dogrulandi,
         ad, soyad, dogum_tarihi, ulke),
    )
    satir = cur.fetchone()
    conn.commit()
    cur.close()
    conn.close()
    return {"id": str(satir[0]), "email": satir[1]}


def giris_denemesi_asiri_mi(ip_adresi: str, endpoint: str, limit: int = 5, pencere_dakika: int = 15) -> bool:
    """D3 Ek-2: Brute-force koruması. Son `pencere_dakika` içinde, bu IP'den bu
    endpoint'e (giris/kayit) `limit`'ten fazla BAŞARISIZ deneme varsa True döner."""
    satirlar = db.pgvector_sorgula(
        "SELECT COUNT(*) FROM giris_deneme_loglari "
        "WHERE ip_adresi = %s AND endpoint = %s AND basarili = FALSE "
        "AND zaman > NOW() - INTERVAL '%s minutes'",
        (ip_adresi, endpoint, pencere_dakika),
    )
    return satirlar[0][0] >= limit


def giris_denemesi_logla(ip_adresi: str, endpoint: str, basarili: bool):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO giris_deneme_loglari (ip_adresi, endpoint, basarili) VALUES (%s, %s, %s)",
        (ip_adresi, endpoint, basarili),
    )
    conn.commit()
    cur.close()
    conn.close()


def oturum_olustur(kullanici_id: str) -> str:
    """Admin'in RAM dict deseninin KALICI hali - restart'tan etkilenmez.
    Dönüş: token (UUID string, DB tarafından üretiliyor)."""
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanici_oturumlari (kullanici_id) VALUES (%s) RETURNING token",
        (kullanici_id,),
    )
    token = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(token)


def oturum_dogrula(token: str, sure_saniye: int) -> dict | None:
    """Token'ı doğrular, süresi dolmuşsa None döner (ve satırı DB'den siler).
    Dönüş: {'kullanici_id':..., 'email':...} ya da None."""
    satirlar = db.pgvector_sorgula(
        "SELECT o.kullanici_id, o.olusturulma_zamani, k.email, k.aktif "
        "FROM kullanici_oturumlari o JOIN kullanicilar k ON k.id = o.kullanici_id "
        "WHERE o.token = %s",
        (token,),
    )
    if not satirlar:
        return None
    kullanici_id, olusturulma, email, aktif = satirlar[0]
    from datetime import datetime as _datetime
    if (_datetime.now() - olusturulma).total_seconds() > sure_saniye:
        oturum_sil(token)
        return None

    if not aktif:
        return None

    return {"kullanici_id": str(kullanici_id), "email": email}


def oturum_sil(token: str):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("DELETE FROM kullanici_oturumlari WHERE token = %s", (token,))
    conn.commit()
    cur.close()
    conn.close()


def kullanicinin_tum_oturumlarini_sil(kullanici_id: str):
    """Şifre değiştiğinde çağrılır - tüm cihazlardaki eski oturumlar geçersiz kılınır."""
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("DELETE FROM kullanici_oturumlari WHERE kullanici_id = %s", (kullanici_id,))
    conn.commit()
    cur.close()
    conn.close()


def kullanici_dogrula(kullanici_token: str = Cookie(None)) -> dict:
    """admin_dogrula ile AYNI desen (Depends ile korunan endpoint'lerde
    kullanılır), farkı: header değil httpOnly COOKIE okuyor (D3 Ek-7 kararı)."""
    if not kullanici_token:
        raise HTTPException(status_code=401, detail="Giriş yapılmamış.")
    oturum = oturum_dogrula(kullanici_token, KULLANICI_TOKEN_SURESI)
    if not oturum:
        raise HTTPException(status_code=401, detail="Oturum süresi doldu, tekrar giriş yapın.")
    return oturum


def admin_kullanici_dogrula(oturum: dict = Depends(kullanici_dogrula)) -> dict:
    """D3: Yeni admin kontrolü - Bearer token değil, kullanici_token cookie'si +
    kullanicilar.is_admin bayrağı."""
    profil = kullanici_id_ile_getir(oturum["kullanici_id"])
    if not profil or not profil["is_admin"]:
        raise HTTPException(status_code=403, detail="Bu işlem için admin yetkisi gerekiyor.")
    return oturum


def kullanici_girisini_logla(kullanici_id: str, ip_adresi: str, cihaz: str):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanici_giris_gecmisi (kullanici_id, ip_adresi, cihaz) VALUES (%s, %s, %s)",
        (kullanici_id, ip_adresi, cihaz),
    )
    conn.commit()
    cur.close()
    conn.close()


def kullanici_giris_gecmisi_getir(kullanici_id: str, limit: int = 10) -> list[dict]:
    satirlar = db.pgvector_sorgula(
        "SELECT ip_adresi, cihaz, zaman FROM kullanici_giris_gecmisi "
        "WHERE kullanici_id = %s ORDER BY zaman DESC LIMIT %s",
        (kullanici_id, limit),
    )
    return [{"ip_adresi": ip, "cihaz": cihaz, "zaman": str(zaman)} for ip, cihaz, zaman in satirlar]


def tum_kullanicilari_listele() -> list[dict]:
    """D3: Admin - tüm hesapları listeler (Account sekmesi, admin görünümü)."""
    satirlar = db.pgvector_sorgula(
        "SELECT id, email, ad, soyad, is_admin, aktif, eposta_dogrulandi, created_at "
        "FROM kullanicilar ORDER BY created_at DESC",
        (),
    )
    return [
        {
            "id": str(id_), "email": email, "ad": ad, "soyad": soyad,
            "is_admin": is_admin, "aktif": aktif, "eposta_dogrulandi": dogrulandi,
            "created_at": str(created_at),
        }
        for id_, email, ad, soyad, is_admin, aktif, dogrulandi, created_at in satirlar
    ]


def kullanici_aktifligini_ayarla(kullanici_id: str, aktif: bool):
    """D3: Admin - kullanıcıyı banlar (aktif=False) ya da geri açar (aktif=True).
    Ayrıca banlarken tüm oturumlarını da düşürür - anında etkili olsun diye."""
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("UPDATE kullanicilar SET aktif = %s WHERE id = %s", (aktif, kullanici_id))
    conn.commit()
    cur.close()
    conn.close()
    if not aktif:
        kullanicinin_tum_oturumlarini_sil(kullanici_id)


def kullanici_email_ile_getir(email: str) -> dict | None:
    satirlar = db.pgvector_sorgula(
        "SELECT id, email, sifre_hash, google_sub, eposta_dogrulandi, aktif, "
        "ad, soyad, is_admin "
        "FROM kullanicilar WHERE email = %s",
        (email.lower().strip(),),
    )
    if not satirlar:
        return None
    id_, email_, sifre_hash, google_sub, dogrulandi, aktif, ad, soyad, is_admin = satirlar[0]
    return {
        "id": str(id_), "email": email_, "sifre_hash": sifre_hash,
        "google_sub": google_sub, "eposta_dogrulandi": dogrulandi, "aktif": aktif,
        "ad": ad, "soyad": soyad, "is_admin": is_admin,
    }


def kullanici_id_ile_getir(kullanici_id: str) -> dict | None:
    satirlar = db.pgvector_sorgula(
        "SELECT id, email, ad, soyad, is_admin, eposta_dogrulandi, dogum_tarihi, ulke "
        "FROM kullanicilar WHERE id = %s",
        (kullanici_id,),
    )
    if not satirlar:
        return None
    id_, email, ad, soyad, is_admin, dogrulandi, dogum_tarihi, ulke = satirlar[0]
    return {
        "id": str(id_), "email": email, "ad": ad, "soyad": soyad,
        "is_admin": is_admin, "eposta_dogrulandi": dogrulandi,
        "dogum_tarihi": str(dogum_tarihi) if dogum_tarihi else None, "ulke": ulke,
    }


def kullanici_google_sub_ile_getir(google_sub: str) -> dict | None:
    satirlar = db.pgvector_sorgula(
        "SELECT id, email, sifre_hash, google_sub, eposta_dogrulandi, aktif "
        "FROM kullanicilar WHERE google_sub = %s",
        (google_sub,),
    )
    if not satirlar:
        return None
    id_, email_, sifre_hash, google_sub_, dogrulandi, aktif = satirlar[0]
    return {
        "id": str(id_), "email": email_, "sifre_hash": sifre_hash,
        "google_sub": google_sub_, "eposta_dogrulandi": dogrulandi, "aktif": aktif,
    }


def kullaniciya_google_sub_ekle(kullanici_id: str, google_sub: str):
    """D3 Ek-8: Hesap birleştirme. Kullanıcı önce e-posta+şifre ile kayıtlıysa,
    sonra aynı e-postayla Google girişi denerse, mevcut hesaba google_sub
    eklenir - yeni bir kullanıcı YARATILMAZ."""
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "UPDATE kullanicilar SET google_sub = %s WHERE id = %s",
        (google_sub, kullanici_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def kullanici_eposta_dogrula(kullanici_id: str):
    """Ölü kod: hiçbir yerden çağrılmıyor (bkz. MODULERLESTIRME_PLANI.md Bölüm 5).
    Davranışı bozmama kuralı gereği aynen taşınıyor, silinmiyor."""
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "UPDATE kullanicilar SET eposta_dogrulandi = TRUE WHERE id = %s",
        (kullanici_id,),
    )
    conn.commit()
    cur.close()
    conn.close()


def kullanici_sifre_guncelle(kullanici_id: str, yeni_sifre_hash: str):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "UPDATE kullanicilar SET sifre_hash = %s WHERE id = %s",
        (yeni_sifre_hash, kullanici_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def kullanici_bilgilerini_guncelle(kullanici_id: str, ad: str, soyad: str):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "UPDATE kullanicilar SET ad = %s, soyad = %s WHERE id = %s",
        (ad, soyad, kullanici_id),
    )
    conn.commit()
    cur.close()
    conn.close()


def eposta_dogrulama_tokeni_olustur(kullanici_id: str) -> str:
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO eposta_dogrulama_token (kullanici_id, son_kullanma) "
        "VALUES (%s, NOW() + INTERVAL '24 hours') RETURNING token",
        (kullanici_id,),
    )
    token = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(token)


def eposta_dogrulama_tokenini_kullan(token: str) -> str | None:
    satirlar = db.pgvector_sorgula(
        "SELECT kullanici_id, son_kullanma, kullanildi FROM eposta_dogrulama_token WHERE token = %s",
        (token,),
    )
    if not satirlar:
        return None
    kullanici_id, son_kullanma, kullanildi = satirlar[0]

    from datetime import datetime as _datetime
    if kullanildi or _datetime.now() > son_kullanma:
        return None

    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("UPDATE eposta_dogrulama_token SET kullanildi = TRUE WHERE token = %s", (token,))
    cur.execute("UPDATE kullanicilar SET eposta_dogrulandi = TRUE WHERE id = %s", (kullanici_id,))
    conn.commit()
    cur.close()
    conn.close()
    return str(kullanici_id)


def sifre_sifirlama_tokeni_olustur(kullanici_id: str) -> str:
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO sifre_sifirlama_token (kullanici_id, son_kullanma) "
        "VALUES (%s, NOW() + INTERVAL '1 hour') RETURNING token",
        (kullanici_id,),
    )
    token = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(token)


def sifre_sifirlama_tokenini_dogrula(token: str) -> str | None:
    """Sadece kontrol eder, KULLANILDI işaretlemez - şifre değiştirme
    endpoint'i başarılı olunca ayrıca sifre_sifirlama_tokenini_kullan çağrılır."""
    satirlar = db.pgvector_sorgula(
        "SELECT kullanici_id, son_kullanma, kullanildi FROM sifre_sifirlama_token WHERE token = %s",
        (token,),
    )
    if not satirlar:
        return None
    kullanici_id, son_kullanma, kullanildi = satirlar[0]

    from datetime import datetime as _datetime
    if kullanildi or _datetime.now() > son_kullanma:
        return None
    return str(kullanici_id)


def sifre_sifirlama_tokenini_kullan(token: str):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("UPDATE sifre_sifirlama_token SET kullanildi = TRUE WHERE token = %s", (token,))
    conn.commit()
    cur.close()
    conn.close()


# Google OAuth CSRF koruması - {state: olusturulma_zamani}, kısa ömürlü.
# main.py'de moduel seviyesinde tanımlıydı, google_girise_yonlendir/google_callback
# ikisi de bunu okuyup yazdığı için auth/service.py'de kalması doğal (Adım 2, core/state.py
# değerlendirmesinde bu ikisinin DIŞINDA kimse kullanmadığı için oraya taşınmamıştı).

_google_state_deposu = {}