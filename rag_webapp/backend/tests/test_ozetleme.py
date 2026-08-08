import asyncio
import json
import psycopg2
import tools


def _makale_ve_chunklar_ekle(link, title, chunk_sayisi=2):
    conn = psycopg2.connect(**tools.PG_BAGLANTI)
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


def test_oncul_kaynagi_ozetle_pozisyona_gore_dogru_makaleyi_secer(yeni_sohbet_id):
    _makale_ve_chunklar_ekle("http://a", "Makale A")
    _makale_ve_chunklar_ekle("http://b", "Makale B")

    tools.mesaj_kaydet(
        yeni_sohbet_id, "assistant", "cevap",
        kaynaklar=[{"title": "Makale A", "link": "http://a"}, {"title": "Makale B", "link": "http://b"}],
    )
    tools.aktif_sohbeti_ayarla(yeni_sohbet_id)

    sonuc = asyncio.run(tools.oncul_kaynagi_ozetle_async([2]))
    assert sonuc["kaynaklar"][0]["link"] == "http://b"
    assert "Makale B" in sonuc["ozet"]


def test_oncul_kaynagi_ozetle_kaynak_yoksa_bilgi_doner():
    tools.aktif_sohbeti_ayarla(None)
    sonuc = asyncio.run(tools.oncul_kaynagi_ozetle_async([1]))
    assert sonuc["kaynaklar"] == []


def test_oncul_kaynagi_ozetle_gecersiz_pozisyon(yeni_sohbet_id):
    _makale_ve_chunklar_ekle("http://a", "Makale A")
    tools.mesaj_kaydet(yeni_sohbet_id, "assistant", "cevap", kaynaklar=[{"title": "Makale A", "link": "http://a"}])
    tools.aktif_sohbeti_ayarla(yeni_sohbet_id)

    sonuc = asyncio.run(tools.oncul_kaynagi_ozetle_async([5]))
    assert sonuc["kaynaklar"] == []


def test_makaleleri_ozetle_async_bulunamayinca_bos_doner():
    sonuc = asyncio.run(tools.makaleleri_ozetle_async(n=5))
    assert sonuc["kaynaklar"] == []
    assert "bulunamadı" in sonuc["ozet"]


def test_makaleleri_ozetle_async_kaynaklari_dondurur():
    _makale_ve_chunklar_ekle("http://a", "Makale A")
    sonuc = asyncio.run(tools.makaleleri_ozetle_async(n=5))
    assert len(sonuc["kaynaklar"]) == 1
    assert sonuc["kaynaklar"][0]["link"] == "http://a"


def test_sadakat_kontrolu_baglam_bosken_llm_cagirmiyor(sahte_llm):
    sonuc = asyncio.run(tools.sadakat_kontrolu("cevap", "", sahte_llm))
    assert "bulunamadı" in sonuc


def test_sadakat_kontrolu_baglam_varken_llm_cevap_uretir(sahte_llm):
    sonuc = asyncio.run(tools.sadakat_kontrolu("cevap metni", "kaynak metni", sahte_llm))
    assert "[TEST-ÖZET]" in sonuc