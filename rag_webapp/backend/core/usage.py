import datetime
from zoneinfo import ZoneInfo

from core import config
from core import db


GEMINI_GUNLUK_LIMIT = config.GEMINI_GUNLUK_LIMIT


def _gemini_kota_tarihi() -> datetime.date:
    """Gemini RPD kotası Pasifik saatine göre gece yarısı sıfırlanır."""
    return datetime.datetime.now(ZoneInfo("America/Los_Angeles")).date()


def gunluk_kullanim_arttir(cagri_sayisi: int, token_sayisi: int = 0):
    tarih = _gemini_kota_tarihi()
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO gunluk_kullanim (tarih, istek_sayisi, token_toplam)
        VALUES (%s, %s, %s)
        ON CONFLICT (tarih) DO UPDATE SET
            istek_sayisi = gunluk_kullanim.istek_sayisi + %s,
            token_toplam = gunluk_kullanim.token_toplam + %s
        """,
        (tarih, cagri_sayisi, token_sayisi, cagri_sayisi, token_sayisi),
    )
    conn.commit()
    cur.close()
    conn.close()
    istek_logla()


def istek_logla():
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("INSERT INTO istek_loglari DEFAULT VALUES")
    conn.commit()
    cur.close()
    conn.close()


def anlik_rpm() -> int:
    satirlar = db.pgvector_sorgula(
        "SELECT COUNT(*) FROM istek_loglari WHERE zaman >= NOW() - INTERVAL '60 seconds'", ()
    )
    return satirlar[0][0] if satirlar else 0


def gunluk_kullanim_getir() -> dict:
    tarih = _gemini_kota_tarihi()
    satirlar = db.pgvector_sorgula(
        "SELECT istek_sayisi FROM gunluk_kullanim WHERE tarih = %s", (tarih,)
    )
    kullanilan = satirlar[0][0] if satirlar else 0

    yarin_pt = datetime.datetime.combine(
        tarih + datetime.timedelta(days=1),
        datetime.time(0, 0, 0),
        tzinfo=ZoneInfo("America/Los_Angeles"),
    )

    return {
        "kullanilan": kullanilan,
        "limit": GEMINI_GUNLUK_LIMIT,
        "kalan": max(GEMINI_GUNLUK_LIMIT - kullanilan, 0),
        "sifirlanma_zamani": yarin_pt.isoformat(),
    }


def gunluk_kullanim_son_7_gun() -> list[dict]:
    satirlar = db.pgvector_sorgula(
        "SELECT tarih, istek_sayisi FROM gunluk_kullanim ORDER BY tarih DESC LIMIT 7", ()
    )
    return [{"tarih": str(t), "istek_sayisi": i} for t, i in satirlar]


def gunluk_kullanim_son_30_gun() -> list[dict]:
    satirlar = db.pgvector_sorgula(
        "SELECT tarih, istek_sayisi, token_toplam FROM gunluk_kullanim ORDER BY tarih DESC LIMIT 30", ()
    )
    return [{"tarih": str(t), "istek_sayisi": i, "token_toplam": tok} for t, i, tok in satirlar]


def kullanici_kota_kontrol(user_id: str, gunluk_limit: int) -> bool:
    satirlar = db.pgvector_sorgula(
        "SELECT istek_sayisi FROM kullanici_gunluk_kullanim WHERE kullanici_id = %s AND tarih = CURRENT_DATE",
        (user_id,),
    )
    kullanilan = satirlar[0][0] if satirlar else 0
    return kullanilan < gunluk_limit


def kullanici_kota_arttir(user_id: str, adet: int = 1):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanici_gunluk_kullanim (kullanici_id, tarih, istek_sayisi) "
        "VALUES (%s, CURRENT_DATE, %s) "
        "ON CONFLICT (kullanici_id, tarih) DO UPDATE SET istek_sayisi = kullanici_gunluk_kullanim.istek_sayisi + %s",
        (user_id, adet, adet),
    )
    conn.commit()
    cur.close()
    conn.close()


def kullanici_kota_durumu_getir(user_id: str, gunluk_limit: int) -> dict:
    satirlar = db.pgvector_sorgula(
        "SELECT istek_sayisi FROM kullanici_gunluk_kullanim WHERE kullanici_id = %s AND tarih = CURRENT_DATE",
        (user_id,),
    )
    kullanilan = satirlar[0][0] if satirlar else 0
    return {"kullanilan": kullanilan, "limit": gunluk_limit, "kalan": max(0, gunluk_limit - kullanilan)}


def kullanici_kullanim_son_30_gun(user_id: str) -> list[dict]:
    satirlar = db.pgvector_sorgula(
        "SELECT tarih, istek_sayisi FROM kullanici_gunluk_kullanim "
        "WHERE kullanici_id = %s AND tarih >= CURRENT_DATE - INTERVAL '30 days' "
        "ORDER BY tarih DESC",
        (user_id,),
    )
    return [{"tarih": str(tarih), "istek_sayisi": istek} for tarih, istek in satirlar]