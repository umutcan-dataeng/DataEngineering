import asyncio
import json

from chat import service as chat_service


class SahteCevap:
    def __init__(self, text):
        self.text = text

    def __str__(self):
        return self.text


class SahteKanitLLM:
    """
    C-test Retrieval 5 bulgusu: canlı testlerde kanıt sentezinin 'celisiyor'
    dalı hiç tetiklenmedi (korpusta gerçekten çelişen kaynak çifti yoktu) -
    bu, LLM'in KARARININ doğruluğunu değil, kodun 'celisiyor' değerini
    yanlışlıkla filtrelemediğini/kaybetmediğini izole şekilde garanti eder.
    Gerçek LLM'e çıkmaz, JSON'u SCRIPTLE üretir.
    """
    def __init__(self, senaryo):
        self.senaryo = senaryo

    async def acomplete(self, prompt):
        return SahteCevap(json.dumps(self.senaryo))


def test_kanit_sentezi_uret_celisiyor_durusu_kaybolmadan_doner():
    kaynaklar = [
        {"link": "http://a", "title": "Makale A", "icerik": "A metni " * 50},
        {"link": "http://b", "title": "Makale B", "icerik": "B metni " * 50},
    ]
    senaryo = [
        {"link": "http://a", "durus": "destekliyor", "gerekce": "A cevabı destekliyor."},
        {"link": "http://b", "durus": "celisiyor", "gerekce": "B cevapla çelişen bir bulgu sunuyor."},
    ]
    llm = SahteKanitLLM(senaryo)

    sonuc = asyncio.run(chat_service.kanit_sentezi_uret("test cevap", kaynaklar, llm))

    assert sonuc is not None
    durus_haritasi = {k["link"]: k["durus"] for k in sonuc}
    assert durus_haritasi["http://a"] == "destekliyor"
    assert durus_haritasi["http://b"] == "celisiyor"


def test_kanit_sentezi_uret_tek_icerikli_kaynakta_none_doner():
    """< 2 içerikli kaynak varsa LLM'e HİÇ gitmeden None dönmeli - router'daki
    len(kaynaklar) >= 2 kontrolünün ikinci savunma katmanı (fonksiyonun kendi
    docstring'inde de belirtiliyor)."""
    kaynaklar = [{"link": "http://a", "title": "Makale A", "icerik": "tek kaynak"}]
    sonuc = asyncio.run(chat_service.kanit_sentezi_uret("test cevap", kaynaklar, SahteKanitLLM([])))
    assert sonuc is None


def test_kanit_sentezi_uret_bozuk_json_sessizce_none_doner():
    class BozukLLM:
        async def acomplete(self, prompt):
            return SahteCevap("bu geçerli bir JSON değil")

    kaynaklar = [
        {"link": "http://a", "title": "A", "icerik": "x" * 50},
        {"link": "http://b", "title": "B", "icerik": "y" * 50},
    ]
    sonuc = asyncio.run(chat_service.kanit_sentezi_uret("test", kaynaklar, BozukLLM()))
    assert sonuc is None