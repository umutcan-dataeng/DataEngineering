from chat import service as chat_service


def test_yeni_sohbet_olustur_id_doner(_test_kullanici_id):
    sohbet_id = chat_service.yeni_sohbet_olustur(_test_kullanici_id)
    assert sohbet_id
    assert any(s["id"] == sohbet_id for s in chat_service.sohbetleri_listele(_test_kullanici_id))


def test_sohbet_basligi_yoksa_ilk_mesajdan_turetilir(yeni_sohbet_id, _test_kullanici_id):
    chat_service.mesaj_kaydet(yeni_sohbet_id, "user", "Bu benim ilk sorum ve epey uzun bir cümle")
    hedef = next(s for s in chat_service.sohbetleri_listele(_test_kullanici_id) if s["id"] == yeni_sohbet_id)
    assert hedef["baslik"].startswith("Bu benim ilk sorum")


def test_sohbet_adini_guncelle(yeni_sohbet_id, _test_kullanici_id):
    chat_service.sohbet_adini_guncelle(yeni_sohbet_id, "Yeni Başlık", _test_kullanici_id)
    hedef = next(s for s in chat_service.sohbetleri_listele(_test_kullanici_id) if s["id"] == yeni_sohbet_id)
    assert hedef["baslik"] == "Yeni Başlık"


def test_mesaj_kaydet_ve_getir(yeni_sohbet_id, _test_kullanici_id):
    chat_service.mesaj_kaydet(yeni_sohbet_id, "user", "Merhaba")
    mesaj_id = chat_service.mesaj_kaydet(
        yeni_sohbet_id, "assistant", "Selam",
        kaynaklar=[{"title": "X", "link": "http://x"}], araclar=["makale_ara"],
    )
    mesajlar = chat_service.sohbet_mesajlarini_getir(yeni_sohbet_id, _test_kullanici_id)
    assert len(mesajlar) == 2
    assert mesajlar[1]["id"] == mesaj_id
    assert mesajlar[1]["kaynaklar"][0]["title"] == "X"
    assert mesajlar[1]["araclar"] == ["makale_ara"]


def test_mesaj_kaydet_son_kaynaklari_conversationa_yazar(yeni_sohbet_id):
    chat_service.mesaj_kaydet(
        yeni_sohbet_id, "assistant", "cevap",
        kaynaklar=[{"title": "A", "link": "http://a"}, {"title": "B", "link": "http://b"}],
    )
    kaynaklar = chat_service.son_kaynaklari_getir(yeni_sohbet_id)
    assert [k["link"] for k in kaynaklar] == ["http://a", "http://b"]


def test_sohbet_sil_mesajlari_da_siler(yeni_sohbet_id, _test_kullanici_id):
    chat_service.mesaj_kaydet(yeni_sohbet_id, "user", "Merhaba")
    chat_service.sohbet_sil(yeni_sohbet_id, _test_kullanici_id)
    assert chat_service.sohbet_mesajlarini_getir(yeni_sohbet_id, _test_kullanici_id) == []
    assert not any(s["id"] == yeni_sohbet_id for s in chat_service.sohbetleri_listele(_test_kullanici_id))