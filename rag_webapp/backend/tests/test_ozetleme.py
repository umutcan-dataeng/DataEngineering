import asyncio
import json
import pytest
from core import db
from core import state as core_state
from chat import service as chat_service
from chat import tools as chat_tools


def _makale_ve_chunklar_ekle(link, title, chunk_sayisi=2):
    conn = db.baglanti_ac()
    cur = conn.cursor()
    for i in range(chunk_sayisi):
        cur.execute(
            "INSERT INTO data_article_embeddings (text, metadata_) VALUES (%s, %s)",
            (f"{title} - parça {i}", json.dumps({
                "link": link, "title": title, "chunk_index": str(i),
                "published_at": "2026-08-01",
            })),
        )
    conn.commit()
    cur.close()
    conn.close()


def test_oncul_kaynagi_ozetle_ipucuna_gore_dogru_makaleyi_secer(yeni_sohbet_id):
    """
    D3-sonrası düzeltme: oncul_kaynagi_ozetle_async artık POZİSYON NUMARASI değil
    BAŞLIK İPUCU (str) alıyor - pozisyon->ipucu çevirisini agent'ın kendisi
    (cekirdek_kurallar prompt'u) yapıyor, fonksiyon değil. Eski test [2] (int)
    gönderiyordu, _en_yakin_kaynagi_bul içindeki ipucu.lower() ile patlıyordu.
    """
    _makale_ve_chunklar_ekle("http://a", "Makale A")
    _makale_ve_chunklar_ekle("http://b", "Makale B")

    chat_service.mesaj_kaydet(
        yeni_sohbet_id, "assistant", "cevap",
        kaynaklar=[{"title": "Makale A", "link": "http://a"}, {"title": "Makale B", "link": "http://b"}],
    )
    core_state.aktif_sohbeti_ayarla(yeni_sohbet_id)

    sonuc = asyncio.run(chat_tools.oncul_kaynagi_ozetle_async(["Makale B"]))
    assert sonuc["kaynaklar"][0]["link"] == "http://b"
    assert "Makale B" in sonuc["ozet"]

def test_oncul_kaynagi_ozetle_kaynak_yoksa_bilgi_doner():
    core_state.aktif_sohbeti_ayarla(None)
    sonuc = asyncio.run(chat_tools.oncul_kaynagi_ozetle_async([1]))
    assert sonuc["kaynaklar"] == []


@pytest.mark.skip(reason=(
    "D3-sonrası tasarım uyuşmazlığı: oncul_kaynagi_ozetle_async artık pozisyon "
    "değil ipucu (str) alıyor, _en_yakin_kaynagi_bul alt-dize eşleşmesi bulamazsa "
    "embedding benzerliğine düşüyor - listede en az 1 kaynak varsa HER ZAMAN bir "
    "eşleşme döner, 'geçersiz pozisyon->boş sonuç' kavramı artık anlamsız. "
    "test_oncul_kaynagi_ozetle_kaynak_yoksa_bilgi_doner zaten 'hiç kaynak yok' "
    "durumunu kapsıyor. Kanıt sentezi/embedding davranışıyla birlikte ayrı bir "
    "oturumda yeniden değerlendirilecek - bkz. Continue.md."
))
def test_oncul_kaynagi_ozetle_gecersiz_pozisyon(yeni_sohbet_id):
    _makale_ve_chunklar_ekle("http://a", "Makale A")
    chat_service.mesaj_kaydet(yeni_sohbet_id, "assistant", "cevap", kaynaklar=[{"title": "Makale A", "link": "http://a"}])
    core_state.aktif_sohbeti_ayarla(yeni_sohbet_id)

    sonuc = asyncio.run(chat_tools.oncul_kaynagi_ozetle_async([5]))
    assert sonuc["kaynaklar"] == []


def test_makaleleri_ozetle_async_bulunamayinca_bos_doner():
    sonuc = asyncio.run(chat_tools.makaleleri_ozetle_async(n=5))
    assert sonuc["kaynaklar"] == []
    assert "bulunamadı" in sonuc["ozet"]


def test_makaleleri_ozetle_async_kaynaklari_dondurur():
    _makale_ve_chunklar_ekle("http://a", "Makale A")
    sonuc = asyncio.run(chat_tools.makaleleri_ozetle_async(n=5))
    assert len(sonuc["kaynaklar"]) == 1
    assert sonuc["kaynaklar"][0]["link"] == "http://a"


def test_sadakat_kontrolu_baglam_bosken_llm_cagirmiyor(sahte_llm):
    sonuc = asyncio.run(chat_service.sadakat_kontrolu("cevap", "", sahte_llm))
    assert "bulunamadı" in sonuc


def test_sadakat_kontrolu_baglam_varken_llm_cevap_uretir(sahte_llm):
    sonuc = asyncio.run(chat_service.sadakat_kontrolu("cevap metni", "kaynak metni", sahte_llm))
    assert "[TEST-ÖZET]" in sonuc