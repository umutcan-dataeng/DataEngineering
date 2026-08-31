"""
Faz C-revize, Madde 1: Faithfulness otomasyonu.

chat/service.py'deki sadakat_kontrolu, production'da SADECE elle "doğrula"
komutuyla, TEK bir soru için, kullanıcıya gösterilecek SERBEST METİN üretir.
Bu modül AYNI ilkeyi (cevap, verilen bağlama sadık mı) golden set üzerinde
TOPLU/OTOMATİK çalıştırmak için var - production'ın kendi fonksiyonuna
DOKUNMUYORUZ (davranışı bozmama ilkesi), çünkü buradaki ihtiyaç insan
okuması değil, CI/regresyon gate'inde PARSE EDİLEBİLİR (JSON) bir sonuç.

İKİ AŞAMA (golden set'te hazır cevap YOK, sadece soru var):
  1) cevap_uret(): getirilen bağlamdan, cekirdek_kurallar'daki grounding
     ilkesiyle (SADECE bağlamdaki bilgiyi kullan) bir cevap üretir.
  2) sadakat_degerlendir(): o cevabı bağlamla karşılaştırıp yapılandırılmış
     bir hüküm (sadik: true/false + gerekçe) döner.

MALİYET UYARISI: her soru 2 EK LLM çağrısı demek (üretim + değerlendirme).
240 soruluk tam korpus = 480 çağrı - GEMINI_GUNLUK_LIMIT'e karşı bütçelenmeli,
bu yüzden varsayılan olarak KÜÇÜK bir --n ile çalıştırılıyor (HyDE ile aynı
"deneysel, elle açılır" desende).
"""
import json
import time

from core import config


_llm = None


def _llm_getir():
    """
    _hyde_hipotetik_cevap_uret ile AYNI desen: core.llm'i import ETMİYORUZ
    (onun GEMINI_ESZAMANLI_LIMIT semaphore'u asyncio event loop'a bağlı,
    bu script senkron/CLI bağlamında çalışıyor) - kendi, izole LLM
    nesnemizi kuruyoruz. temperature=0: hem cevap üretimi hem değerlendirme
    DETERMİNİSTİK olmalı - eval sonuçları koşumdan koşuma dalgalanmasın.
    """
    global _llm
    if _llm is None:
        from llama_index.llms.google_genai import GoogleGenAI
        _llm = GoogleGenAI(model=config.GEMINI_MODEL, api_key=config.GEMINI_API_KEY, temperature=0)
    return _llm


CEVAP_URETIM_PROMPTU = """Sen bir makale araştırma asistanısın. SADECE aşağıdaki
KAYNAK METİNLER'de yazan bilgileri kullanarak soruyu cevapla. Kaynaklarda
olmayan hiçbir bilgi, isim, sayı veya iddia EKLEME. Kaynaklarda yeterli bilgi
yoksa AYNEN şunu yaz: "Kaynaklarda bu konuda yeterli bilgi bulunamadı."

KAYNAK METİNLER:
{baglam}

SORU: {soru}

CEVAP (2-4 cümle, Türkçe):"""


SADAKAT_DEGERLENDIRME_PROMPTU = """Sen bir doğrulama uzmanısın. Aşağıda bir SORU,
bu sorunun dayandığı KAYNAK METİNLER, ve üretilmiş bir CEVAP var. Cevaptaki
HER iddiayı kaynak metinlerle karşılaştır - kaynakta OLMAYAN veya kaynakla
ÇELİŞEN bir bilgi var mı?

SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:
{{"sadik": true/false, "kaynaksiz_iddia_var_mi": true/false, "aciklama": "kısa gerekçe (1-2 cümle)"}}

KAYNAK METİNLER:
{baglam}

SORU: {soru}

CEVAP: {cevap}"""


def _llm_cagir_guvenli(prompt: str, max_deneme: int = 5, bekleme_saniye: float = 0.5) -> str:
    """
    bekleme_saniye ÖNCEDEN 4.5sn'ydi - free tier RPM 15/dk limiti içindi
    (soru_uret.py'deki AYNI savunma). Paid tier'da kalınmasına karar
    verildiği için 0.5sn'ye düşürüldü (tamamen 0 yapmadık - paid tier'ın da
    dokümante edilmemiş bir RPM tavanı olabilir, küçük bir güvenlik payı
    bırakıyoruz). 429 yakalanırsa backoff (20*deneme sn) zaten devrede,
    gerçek bir limit aşımı sessizce yutulmuyor.
    """
    llm = _llm_getir()
    for deneme in range(1, max_deneme + 1):
        try:
            yanit = str(llm.complete(prompt)).strip()
            time.sleep(bekleme_saniye)
            return yanit
        except Exception as e:
            if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
                bekleme = 20 * deneme
                print(f"    ! RPM limiti (deneme {deneme}/{max_deneme}), {bekleme}sn bekleniyor...")
                time.sleep(bekleme)
            else:
                raise
    raise RuntimeError(f"{max_deneme} denemeden sonra LLM çağrısı başarısız.")


def cevap_uret(soru: str, baglam: str) -> str:
    if not baglam.strip():
        return "Kaynaklarda bu konuda yeterli bilgi bulunamadı."
    prompt = CEVAP_URETIM_PROMPTU.format(baglam=baglam[:20000], soru=soru)
    return _llm_cagir_guvenli(prompt)


def sadakat_degerlendir(soru: str, cevap: str, baglam: str) -> dict:
    """
    Dönüş: {"sadik": bool, "kaynaksiz_iddia_var_mi": bool, "aciklama": str}
    Parse hatası olursa (LLM markdown/fazladan metin eklerse) sessizce
    "belirsiz" bir sonuca düşer - False pozitif/negatif ile karışmasın diye
    ayrı bir üçüncü durum: sadik=None, aciklama'da hata notu.
    """
    prompt = SADAKAT_DEGERLENDIRME_PROMPTU.format(
        baglam=baglam[:20000], soru=soru, cevap=cevap,
    )
    yanit = _llm_cagir_guvenli(prompt)
    temiz = yanit.replace("```json", "").replace("```", "").strip()
    try:
        sonuc = json.loads(temiz)
        return {
            "sadik": sonuc.get("sadik"),
            "kaynaksiz_iddia_var_mi": sonuc.get("kaynaksiz_iddia_var_mi"),
            "aciklama": sonuc.get("aciklama", ""),
        }
    except json.JSONDecodeError:
        return {"sadik": None, "kaynaksiz_iddia_var_mi": None, "aciklama": f"JSON parse hatası: {yanit[:200]}"}


RELEVANCY_DEGERLENDIRME_PROMPTU = """Sen bir kalite değerlendirme uzmanısın. Aşağıdaki
SORU'nun, verilen CEVAP tarafından ne kadar iyi yanıtlandığını değerlendir.
Cevabın kaynaklara sadık olup olmaması SENİ İLGİLENDİRMİYOR (o ayrı bir kontrol) -
SADECE sorulan soruyla cevabın ne kadar alakalı/eksiksiz olduğuna bak.

SADECE aşağıdaki JSON'u döndür, başka hiçbir şey yazma, markdown kod bloğu kullanma:
{{"puan": 1-5 arası tam sayı, "aciklama": "kısa gerekçe (1 cümle)"}}

Puan rehberi: 5=soruyu tam yanıtlıyor, 3=kısmen/dolaylı yanıtlıyor, 1=soruyla alakasız.

SORU: {soru}

CEVAP: {cevap}"""


def relevancy_degerlendir(soru: str, cevap: str) -> dict:
    """
    RAGAS'ın Answer Relevancy metriğinin basitleştirilmiş, tek-çağrılı versiyonu.
    Gerçek RAGAS embedding-tabanlı bir yöntem kullanır (cevaptan soru üretip
    orijinal soruyla kosinüs benzerliği ölçer) - biz burada daha basit,
    doğrudan LLM-hakem puanlaması yapıyoruz (faithfulness ile AYNI desen,
    tutarlılık için). Dönüş: {"puan": int|None, "aciklama": str}
    """
    prompt = RELEVANCY_DEGERLENDIRME_PROMPTU.format(soru=soru, cevap=cevap)
    yanit = _llm_cagir_guvenli(prompt)
    temiz = yanit.replace("```json", "").replace("```", "").strip()
    try:
        sonuc = json.loads(temiz)
        return {"puan": sonuc.get("puan"), "aciklama": sonuc.get("aciklama", "")}
    except json.JSONDecodeError:
        return {"puan": None, "aciklama": f"JSON parse hatası: {yanit[:200]}"}