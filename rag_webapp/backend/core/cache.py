import logging

from core import db

_logger = logging.getLogger(__name__)


def cache_listesi(n: int = 20) -> list[dict]:
    satirlar = db.pgvector_sorgula(
        "SELECT anahtar, created_at FROM genel_cache ORDER BY created_at DESC LIMIT %s", (n,)
    )
    return [{"anahtar": a, "created_at": str(c)} for a, c in satirlar]


def cache_sil(anahtar: str):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("DELETE FROM genel_cache WHERE anahtar = %s", (anahtar,))
    conn.commit()
    cur.close()
    conn.close()


def cache_tumunu_sil():
    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute("DELETE FROM genel_cache")
    conn.commit()
    cur.close()
    conn.close()


async def cache_ile_calistir(anahtar: str, hesaplama_fn) -> str:
    """
    Genel amaçlı cache yardımcı fonksiyonu. Herhangi bir "varlık-bazlı, değişmez"
    hesaplamayı (özet, çeviri, analiz vb.) pgvector'da saklar.

    anahtar: benzersiz, deterministik bir anahtar (örn. "ozet:v1:{link}")
    hesaplama_fn: cache'de yoksa çalıştırılacak, parametre almayan async fonksiyon
    """
    mevcut = db.pgvector_sorgula(
        "SELECT deger FROM genel_cache WHERE anahtar = %s", (anahtar,)
    )
    if mevcut:
        # DEBUG: bu her cache sorgusunda tetikleniyor - INFO'da tutulsaydı
        # normal çalışma sırasında log'u boğardı (httpx/sentence_transformers
        # için WARNING'e kısıtladığımız AYNI gerekçe).
        _logger.debug("cache hit: %s", anahtar)
        return mevcut[0][0]

    _logger.debug("cache miss: %s - hesaplanıyor", anahtar)
    sonuc = await hesaplama_fn()

    conn = db.baglanti_ac()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO genel_cache (anahtar, deger) VALUES (%s, %s) "
        "ON CONFLICT (anahtar) DO NOTHING",
        (anahtar, sonuc),
    )
    conn.commit()
    cur.close()
    conn.close()

    return sonuc


def cache_istatistikleri() -> dict:
    satirlar = db.pgvector_sorgula(
        "SELECT COUNT(*), MIN(created_at), MAX(created_at) FROM genel_cache", ()
    )
    sayi, en_eski, en_yeni = satirlar[0]
    return {
        "toplam_kayit": sayi or 0,
        "en_eski": str(en_eski) if en_eski else None,
        "en_yeni": str(en_yeni) if en_yeni else None,
    }