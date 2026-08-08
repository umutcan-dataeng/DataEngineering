import tools


def test_yeni_sohbet_olustur_id_doner():
    sohbet_id = tools.yeni_sohbet_olustur()
    assert sohbet_id
    assert any(s["id"] == sohbet_id for s in tools.sohbetleri_listele())


def test_sohbet_basligi_yoksa_ilk_mesajdan_turetilir(yeni_sohbet_id):
    tools.mesaj_kaydet(yeni_sohbet_id, "user", "Bu benim ilk sorum ve epey uzun bir cümle")
    hedef = next(s for s in tools.sohbetleri_listele() if s["id"] == yeni_sohbet_id)
    assert hedef["baslik"].startswith("Bu benim ilk sorum")


def test_sohbet_adini_guncelle(yeni_sohbet_id):
    tools.sohbet_adini_guncelle(yeni_sohbet_id, "Yeni Başlık")
    hedef = next(s for s in tools.sohbetleri_listele() if s["id"] == yeni_sohbet_id)
    assert hedef["baslik"] == "Yeni Başlık"


def test_mesaj_kaydet_ve_getir(yeni_sohbet_id):
    tools.mesaj_kaydet(yeni_sohbet_id, "user", "Merhaba")
    mesaj_id = tools.mesaj_kaydet(
        yeni_sohbet_id, "assistant", "Selam",
        kaynaklar=[{"title": "X", "link": "http://x"}], araclar=["makale_ara"],
    )
    mesajlar = tools.sohbet_mesajlarini_getir(yeni_sohbet_id)
    assert len(mesajlar) == 2
    assert mesajlar[1]["id"] == mesaj_id
    assert mesajlar[1]["kaynaklar"][0]["title"] == "X"
    assert mesajlar[1]["araclar"] == ["makale_ara"]


def test_mesaj_kaydet_son_kaynaklari_conversationa_yazar(yeni_sohbet_id):
    tools.mesaj_kaydet(
        yeni_sohbet_id, "assistant", "cevap",
        kaynaklar=[{"title": "A", "link": "http://a"}, {"title": "B", "link": "http://b"}],
    )
    kaynaklar = tools.son_kaynaklari_getir(yeni_sohbet_id)
    assert [k["link"] for k in kaynaklar] == ["http://a", "http://b"]


def test_sohbet_sil_mesajlari_da_siler(yeni_sohbet_id):
    tools.mesaj_kaydet(yeni_sohbet_id, "user", "Merhaba")
    tools.sohbet_sil(yeni_sohbet_id)
    assert tools.sohbet_mesajlarini_getir(yeni_sohbet_id) == []
    assert not any(s["id"] == yeni_sohbet_id for s in tools.sohbetleri_listele())