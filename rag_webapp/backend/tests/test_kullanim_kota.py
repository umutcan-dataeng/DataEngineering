from core import usage as core_usage


def test_gunluk_kullanim_baslangicta_sifir():
    veri = core_usage.gunluk_kullanim_getir()
    assert veri["kullanilan"] == 0
    assert veri["kalan"] == core_usage.GEMINI_GUNLUK_LIMIT


def test_gunluk_kullanim_arttir_birikir():
    core_usage.gunluk_kullanim_arttir(2, token_sayisi=500)
    core_usage.gunluk_kullanim_arttir(3, token_sayisi=700)
    veri = core_usage.gunluk_kullanim_getir()
    assert veri["kullanilan"] == 5
    assert veri["kalan"] == core_usage.GEMINI_GUNLUK_LIMIT - 5


def test_anlik_rpm_son_60_saniyedeki_istekleri_sayar():
    core_usage.gunluk_kullanim_arttir(1)
    core_usage.gunluk_kullanim_arttir(1)
    assert core_usage.anlik_rpm() == 2


def test_gunluk_kullanim_son_30_gun_bugunu_icerir():
    core_usage.gunluk_kullanim_arttir(4, token_sayisi=100)
    son_30 = core_usage.gunluk_kullanim_son_30_gun()
    assert len(son_30) == 1
    assert son_30[0]["istek_sayisi"] == 4
    assert son_30[0]["token_toplam"] == 100