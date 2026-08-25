from chat import service as chat_service


def test_geri_bildirim_kaydet_ve_listele(yeni_sohbet_id):
    chat_service.mesaj_kaydet(yeni_sohbet_id, "user", "soru metni")
    mesaj_id = chat_service.mesaj_kaydet(yeni_sohbet_id, "assistant", "cevap metni")

    chat_service.geri_bildirim_kaydet(mesaj_id, "begenmeme", "eksik bilgi vardı")

    liste = chat_service.geri_bildirim_listesi()
    assert len(liste) == 1
    assert liste[0]["tip"] == "begenmeme"
    assert liste[0]["yorum"] == "eksik bilgi vardı"
    assert liste[0]["soru"] == "soru metni"


def test_begenmeme_uyarisi_esik_altinda():
    assert chat_service.begenmeme_uyarisi()["asildi"] is False


def test_begenmeme_uyarisi_esik_asilinca(yeni_sohbet_id):
    for _ in range(chat_service.BEGENMEME_ESIK):
        mesaj_id = chat_service.mesaj_kaydet(yeni_sohbet_id, "assistant", "cevap")
        chat_service.geri_bildirim_kaydet(mesaj_id, "begenmeme")
    uyari = chat_service.begenmeme_uyarisi()
    assert uyari["asildi"] is True
    assert uyari["sayi"] >= chat_service.BEGENMEME_ESIK


def test_arac_bazli_begenmeme_orani(yeni_sohbet_id):
    m1 = chat_service.mesaj_kaydet(yeni_sohbet_id, "assistant", "c1", araclar=["makale_ara"])
    m2 = chat_service.mesaj_kaydet(yeni_sohbet_id, "assistant", "c2", araclar=["makale_ara"])
    chat_service.geri_bildirim_kaydet(m1, "begenmeme")
    chat_service.geri_bildirim_kaydet(m2, "begeni")

    istatistik = {i["arac"]: i for i in chat_service.arac_bazli_begenmeme_orani()}
    assert istatistik["makale_ara"]["toplam"] == 2
    assert istatistik["makale_ara"]["begenmeme"] == 1
    assert istatistik["makale_ara"]["oran"] == 50.0