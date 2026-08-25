from admin import service as admin_service


def test_sistem_ayari_varsayilan_deger():
    assert admin_service.sistem_ayari_getir("olmayan_anahtar", "varsayilan") == "varsayilan"


def test_sistem_ayari_kaydet_ve_getir():
    admin_service.sistem_ayari_kaydet("tema", "dark")
    assert admin_service.sistem_ayari_getir("tema") == "dark"
    admin_service.sistem_ayari_kaydet("tema", "light")
    assert admin_service.sistem_ayari_getir("tema") == "light"


def test_admin_giris_logla_ve_getir():
    admin_service.admin_giris_logla(cihaz="Chrome/Windows", konum="Ankara, TR")
    admin_service.admin_giris_logla(cihaz="Safari/Mac", konum="Istanbul, TR")
    girisler = admin_service.admin_giris_loglarini_getir(5)
    assert len(girisler) == 2
    assert girisler[0]["cihaz"] == "Safari/Mac"


def test_admin_giris_loglarini_getir_limit():
    for i in range(10):
        admin_service.admin_giris_logla(cihaz=f"cihaz-{i}")
    assert len(admin_service.admin_giris_loglarini_getir(3)) == 3