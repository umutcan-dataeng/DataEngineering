import asyncio
from core import cache as core_cache


def _sabit_deger(deger):
    async def hesapla():
        return deger
    return hesapla


def test_cache_miss_sonra_hit():
    cagri_sayaci = {"n": 0}

    async def hesapla():
        cagri_sayaci["n"] += 1
        return "hesaplanan-deger"

    sonuc1 = asyncio.run(core_cache.cache_ile_calistir("test:anahtar", hesapla))
    sonuc2 = asyncio.run(core_cache.cache_ile_calistir("test:anahtar", hesapla))

    assert sonuc1 == sonuc2 == "hesaplanan-deger"
    assert cagri_sayaci["n"] == 1


def test_cache_listesi_ve_istatistikleri():
    asyncio.run(core_cache.cache_ile_calistir("ozet:v1:a", _sabit_deger("A")))
    asyncio.run(core_cache.cache_ile_calistir("ozet:v1:b", _sabit_deger("B")))

    assert len(core_cache.cache_listesi()) == 2
    istatistik = core_cache.cache_istatistikleri()
    assert istatistik["toplam_kayit"] == 2
    assert istatistik["en_eski"] is not None


def test_cache_sil_tek_kaydi_kaldirir():
    asyncio.run(core_cache.cache_ile_calistir("ozet:v1:a", _sabit_deger("A")))
    asyncio.run(core_cache.cache_ile_calistir("ozet:v1:b", _sabit_deger("B")))
    core_cache.cache_sil("ozet:v1:a")
    kalanlar = [c["anahtar"] for c in core_cache.cache_listesi()]
    assert kalanlar == ["ozet:v1:b"]


def test_cache_tumunu_sil():
    asyncio.run(core_cache.cache_ile_calistir("ozet:v1:a", _sabit_deger("A")))
    core_cache.cache_tumunu_sil()
    assert core_cache.cache_listesi() == []