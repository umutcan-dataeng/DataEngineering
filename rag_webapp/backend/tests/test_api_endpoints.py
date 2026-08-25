def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_sohbet_olustur_listele_getir_sil(client):
    conv_id = client.post("/sohbet").json()["conversation_id"]

    r = client.get("/sohbetler")
    assert any(s["id"] == conv_id for s in r.json()["sohbetler"])

    r = client.get(f"/sohbet/{conv_id}")
    assert r.json()["mesajlar"] == []

    r = client.put(f"/sohbet/{conv_id}/baslik", json={"baslik": "Yeni Ad"})
    assert r.json()["basarili"] is True

    r = client.delete(f"/sohbet/{conv_id}")
    assert r.json()["basarili"] is True

    r = client.get("/sohbetler")
    assert not any(s["id"] == conv_id for s in r.json()["sohbetler"])


def test_kullanim_limiti(client):
    r = client.get("/kullanim-limiti")
    assert r.status_code == 200
    assert "kullanilan" in r.json()


def test_admin_giris_yanlis_sifre(client):
    r = client.post("/admin/giris", json={"sifre": "yanlis"})
    assert r.json()["basarili"] is False


def test_korumali_endpoint_tokensiz_401(client):
    assert client.get("/admin/panel").status_code == 401


def test_gecersiz_token_401(client):
    r = client.get("/admin/panel", headers={"Authorization": "Bearer gecersiz"})
    assert r.status_code == 401


def test_admin_giris_dogru_sifre_ve_korumali_endpointler(client, monkeypatch):
    from admin import service as admin_service
    monkeypatch.setattr(admin_service, "ADMIN_PASSWORD", "gizli-sifre")

    r = client.post("/admin/giris", json={"sifre": "gizli-sifre", "cihaz": "test", "konum": "test"})
    assert r.json()["basarili"] is True
    headers = {"Authorization": f"Bearer {r.json()['token']}"}

    assert client.get("/admin/panel", headers=headers).status_code == 200
    assert client.get("/admin/girisler", headers=headers).status_code == 200
    assert client.get("/admin/kullanim-detay", headers=headers).status_code == 200
    assert client.get("/admin/cache-listesi", headers=headers).status_code == 200
    assert client.get("/admin/geri-bildirimler", headers=headers).status_code == 200


def test_admin_ayarlar_kaydet_ve_getir(client, monkeypatch):
    from admin import service as admin_service
    monkeypatch.setattr(admin_service, "ADMIN_PASSWORD", "gizli-sifre")
    token = client.post("/admin/giris", json={"sifre": "gizli-sifre"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    r = client.put("/admin/ayarlar", json={"isim": "Umut Can", "tema": "dark"}, headers=headers)
    assert r.json()["basarili"] is True

    r = client.get("/admin/ayarlar", headers=headers)
    assert r.json()["isim"] == "Umut Can"
    assert r.json()["tema"] == "dark"


def test_mesaj_geri_bildirim(client):
    from chat import service as chat_service
    conv_id = client.post("/sohbet").json()["conversation_id"]
    mesaj_id = chat_service.mesaj_kaydet(conv_id, "assistant", "test cevap")

    r = client.put(f"/mesaj/{mesaj_id}/geri-bildirim", json={"tip": "begeni"})
    assert r.json()["basarili"] is True

    r = client.put(f"/mesaj/{mesaj_id}/geri-bildirim", json={"tip": "gecersiz-tip"})
    assert r.status_code == 400


def test_dogrula_komutu_onceki_cevap_yoksa(client):
    r = client.post("/sor", json={"soru": "doğrula", "gecmis": []})
    assert "bulunamadı" in r.json()["cevap"]


def test_sor_stream_temel_akis(client, monkeypatch):
    from chat import service as chat_service

    class SahteHandler:
        async def stream_events(self):
            return
            yield

        def __await__(self):
            async def _bekle():
                return "test cevabı"
            return _bekle().__await__()

    class SahteAgent:
        def run(self, user_msg, chat_history):
            return SahteHandler()

    monkeypatch.setattr(chat_service, "agent_olustur", lambda kullanici_talimati=None: SahteAgent())

    conv_id = client.post("/sohbet").json()["conversation_id"]
    with client.stream("POST", "/sor-stream", json={"soru": "test", "gecmis": [], "conversation_id": conv_id}) as r:
        assert r.status_code == 200
        gelen = "".join(r.iter_text())

    assert "final" in gelen
    assert "test cevabı" in gelen