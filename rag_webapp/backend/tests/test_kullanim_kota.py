import tools


def test_gunluk_kullanim_baslangicta_sifir():
    veri = tools.gunluk_kullanim_getir()
    assert veri["kullanilan"] == 0
    assert veri["kalan"] == tools.GEMINI_GUNLUK_LIMIT


def test_gunluk_kullanim_arttir_birikir():
    tools.gunluk_kullanim_arttir(2, token_sayisi=500)
    tools.gunluk_kullanim_arttir(3, token_sayisi=700)
    veri = tools.gunluk_kullanim_getir()
    assert veri["kullanilan"] == 5
    assert veri["kalan"] == tools.GEMINI_GUNLUK_LIMIT - 5


def test_anlik_rpm_son_60_saniyedeki_istekleri_sayar():
    tools.gunluk_kullanim_arttir(1)
    tools.gunluk_kullanim_arttir(1)
    assert tools.anlik_rpm() == 2


def test_gunluk_kullanim_son_30_gun_bugunu_icerir():
    tools.gunluk_kullanim_arttir(4, token_sayisi=100)
    son_30 = tools.gunluk_kullanim_son_30_gun()
    assert len(son_30) == 1
    assert son_30[0]["istek_sayisi"] == 4
    assert son_30[0]["token_toplam"] == 100