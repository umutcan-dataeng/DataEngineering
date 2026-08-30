import logging

import yaml
import requests

from core import config
from core.domain_schema import domains_yaml_dogrula
from core import state as core_state

_logger = logging.getLogger(__name__)


TIP_ANSWER_POLICY = (
    "TIP DOMAIN'İNE ÖZEL KURALLAR:\n"
    "- Bu bir literatür tarama asistanıdır, KLİNİK KARAR DESTEĞİ değildir - "
    "kullanıcı tedavi/tanı kararı ister gibi sorarsa bunu netleştir.\n"
    "- Her önemli tıbbi iddiayı, hangi kaynaktan geldiğini belirterek ver "
    "(iddia düzeyinde atıf - 'X makalesine göre...' gibi).\n"
    "- Birden fazla kaynak farklı/çelişen sonuçlar veriyorsa ORTALAMASINI ALMA "
    "veya tek bir sonuçmuş gibi birleştirme - her kaynağın ne dediğini AYRI AYRI belirt.\n"
    "- Kaynak metninde '[Kanıt türü: ...]' notu varsa dikkate al: 'vaka_raporu' tek "
    "hastaya dayanır ve genellenemez; 'preklinik' hayvan/hücre çalışmasıdır, doğrudan "
    "insana uygulanamaz; 'rct'/'meta_analiz' göreceli olarak daha güçlü kanıttır. "
    "Bu farkı cevabında belirt, farklı kanıt türlerini birbirine eşit ağırlıkta sunma."
)


def domain_answer_policy_getir(domain: str | None) -> str | None:
    """Domain'e özel ek answer policy metni. Şimdilik sadece tip, ileride
    genişleyebilir (ör. dict'e çevirmek), o zamana kadar basit if yeterli."""
    if domain == "tip":
        return TIP_ANSWER_POLICY
    return None


def domain_listesi_getir() -> list[dict]:
    """
    D1: Frontend'deki domain seçici için (name, display_name) listesi.
    domains.yml'deki iç kalibrasyon detaylarını (esik, hibrit_kullan,
    rerank_kullan) SIZDIRMAZ - kullanıcının bilmesi gereken bir şey değil.
    """
    try:
        icerik = domains_yaml_getir()
        veri = yaml.safe_load(icerik)
        config_obj = domains_yaml_dogrula(veri)
        return [{"name": d.name, "display_name": d.display_name} for d in config_obj.domains]
    except Exception as e:
        _logger.error("domain listesi yüklenemedi: %s", e)
        return []


def domain_baglam_metni_uret() -> str | None:
    """
    D2: Kullanıcı domain SEÇMEDİYSE ("Tüm Alanlar"), agent'a runtime'da hangi
    domain'lerin var olduğunu ve her birinin kaynak/konu profilini anlatan bir
    metin bloğu üretir - agent kendi kararıyla doğru domain'i seçebilsin diye.

    Kullanıcı domain SEÇTİYSE (_aktif_domain dolu), None döner - D1'in hard
    filter'ı zaten devrede, agent'a ekstra bilgi vermeye gerek yok.
    """
    if core_state._aktif_domain.get():
        return None
    return _domain_baglam_cache


DATABRICKS_HOST = config.DATABRICKS_HOST
DATABRICKS_TOKEN_DOSYA = config.DATABRICKS_TOKEN
DOMAINS_YML_YOLU = config.DOMAINS_YML_YOLU

# --- A3: domain başına retrieval eşiği (uygulama başlangıcında BİR KEZ okunur) ---
_domain_esikleri_cache: dict[str, float] = {}
_domain_hibrit_cache: dict[str, bool] = {}
_domain_rerank_cache: dict[str, bool] = {}
_domain_dallari_cache: dict[str, list[str]] = {}  # domain adı -> o domain'deki benzersiz dal kodları
_domain_baglam_cache: str | None = None  # D2: agent'a verilecek domain listesi metni
_VARSAYILAN_ESIK = 0.5
_VARSAYILAN_HIBRIT = False  # C1: bilinmeyen/yeni domain güvenli tarafa (dense-only) düşer
_VARSAYILAN_RERANK = False  # C2: aynı mantık


def domain_esiklerini_yukle():
    """
    domains.yml'daki her domain için 'esik', 'hibrit_kullan' VE 'rerank_kullan'
    alanlarını okuyup bellekte tutar. Uygulama başlarken BİR KEZ çağrılır.
    """
    global _domain_esikleri_cache, _domain_hibrit_cache, _domain_rerank_cache, _domain_dallari_cache, _domain_baglam_cache
    try:
        icerik = domains_yaml_getir()
        veri = yaml.safe_load(icerik)
        config_obj = domains_yaml_dogrula(veri)
        _domain_esikleri_cache = {d.name: d.esik for d in config_obj.domains}
        _domain_hibrit_cache = {d.name: d.hibrit_kullan for d in config_obj.domains}
        _domain_rerank_cache = {d.name: d.rerank_kullan for d in config_obj.domains}
        # dal listesi SADECE alt-dalı olan domain'ler için doluyor (şimdilik
        # yalnızca engineering) - domain_dal_baglam_metni_uret bunu okuyacak.
        _domain_dallari_cache = {
            d.name: sorted({s.dal for s in d.sources if s.dal})
            for d in config_obj.domains
            if any(s.dal for s in d.sources)
        }

        # D2: agent'a verilecek domain bağlam metni de burada, AÇILIŞTA BİR KEZ
        # üretilip cache'leniyor - domain_baglam_metni_uret ARTIK Databricks'e
        # HTTP isteği atmıyor, bu cache'i okuyor.
        satirlar = []
        for d in config_obj.domains:
            kaynak_isimleri = ", ".join(s.name for s in d.sources)
            satir = f"- \"{d.name}\" ({d.display_name}): kaynakları -> {kaynak_isimleri}"
            dallar = _domain_dallari_cache.get(d.name)
            if dallar:
                satir += f" | alt dallar -> {', '.join(dallar)}"
            satirlar.append(satir)
        _domain_baglam_cache = (
            "MEVCUT DOMAIN'LER (kullanıcı belirli bir alan seçmedi, sen karar vereceksin):\n"
            + "\n".join(satirlar)
            + "\n\nKullanıcının sorusu belirli bir domain'e aitse, makale_ara/makaleleri_listele/"
              "makale_sayisi çağırırken domain parametresini o domain'in adıyla (yukarıdaki "
              "tırnak içindeki isimle, örn. \"engineering\") doldur. Soru birden fazla domain'i "
              "ilgilendiriyorsa ya da hangi domain olduğu belirsizse, domain parametresini BOŞ "
              "bırak (tüm domainlerde aransın). Domain'in yanında 'alt dallar' listelenmişse ve "
              "kullanıcının sorusu o dallardan birine özelse, makale_ara'nın dal parametresini "
              "o listedeki kodla (aynen, örn. \"insaat\") doldur; aksi halde dal parametresini "
              "BOŞ bırak."
        )

        _logger.info("domain eşikleri yüklendi: %s", _domain_esikleri_cache)
        _logger.info("domain hibrit ayarları yüklendi: %s", _domain_hibrit_cache)
        _logger.info("domain rerank ayarları yüklendi: %s", _domain_rerank_cache)
        _logger.info("domain dalları yüklendi: %s", _domain_dallari_cache)
        _logger.info("domain bağlamı üretildi (%d domain)", len(config_obj.domains))
    except Exception as e:
        # WARNING: uygulama ÇÖKMÜYOR (varsayılana düşüyor) ama bu anormal bir
        # durum - domains.yml'e erişilemiyor demek, ERROR değil ama INFO da
        # değil, dikkat çekmesi gerekiyor.
        _logger.warning("domain eşikleri yüklenemedi, varsayılan (%s) kullanılacak: %s",
                         _VARSAYILAN_ESIK, e)
        _domain_esikleri_cache = {}
        _domain_hibrit_cache = {}
        _domain_rerank_cache = {}
        _domain_dallari_cache = {}
        _domain_baglam_cache = None


def domain_esigini_getir(domain: str = None) -> float:
    """
    Bir domain için kalibre edilmiş eşiği döndürür. domain None ise veya
    cache'te yoksa (henüz kalibre edilmemiş yeni domain) varsayılana düşer.
    """
    if not domain:
        return _VARSAYILAN_ESIK
    return _domain_esikleri_cache.get(domain, _VARSAYILAN_ESIK)


def domain_hibrit_ayarini_getir(domain: str = None) -> bool:
    """
    C1: Bir domain için hibrit arama (dense+BM25/RRF) kullanılıp
    kullanılmayacağını döndürür. domain None ise ya da cache'te yoksa
    VARSAYILAN_HIBRIT (False, güvenli taraf).
    """
    if not domain:
        return _VARSAYILAN_HIBRIT
    return _domain_hibrit_cache.get(domain, _VARSAYILAN_HIBRIT)


def domain_rerank_ayarini_getir(domain: str = None) -> bool:
    """
    C2: Bir domain için cross-encoder reranking kullanılıp kullanılmayacağını
    döndürür. domain None ise ya da cache'te yoksa VARSAYILAN_RERANK (False).
    """
    if not domain:
        return _VARSAYILAN_RERANK
    return _domain_rerank_cache.get(domain, _VARSAYILAN_RERANK)


def domain_dal_baglam_metni_uret(domain: str | None) -> str | None:
    """
    D1 hard-filter aktifken (kullanıcı zaten bir domain seçtiğinde)
    domain_baglam_metni_uret HİÇBİR ŞEY üretmez (sadece domain SEÇİLMEDİĞİNDE
    çalışır) - ama seçilen domain'in alt dalları varsa (şimdilik sadece
    engineering), agent'ın makale_ara'nın dal parametresini doldurabilmesi
    için hangi kodların geçerli olduğunu YİNE DE bilmesi gerekiyor. Bu
    fonksiyon o boşluğu dolduruyor; TIP_ANSWER_POLICY'nin enjekte edildiği
    NOKTADAN (agent_olustur, "kullanıcı domain SEÇTİYSE" dalı) çağrılır.
    domain None ya da alt dalı yoksa None döner, hiçbir şey eklenmez.
    """
    dallar = _domain_dallari_cache.get(domain or "")
    if not dallar:
        return None
    return (
        f"\"{domain}\" domain'inin alt dalları: {', '.join(dallar)}. "
        "Kullanıcının sorusu bu dallardan birine özelse, makale_ara'nın dal "
        "parametresini o listedeki kodla (aynen) doldur; domain-geneli bir "
        "soruysa dal parametresini BOŞ bırak."
    )


def databricks_dosya_oku(yol: str) -> str:
    url = f"https://{DATABRICKS_HOST}/api/2.0/fs/files{yol}"
    headers = {"Authorization": f"Bearer {DATABRICKS_TOKEN_DOSYA}"}
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    return response.content.decode("utf-8")


def databricks_dosya_yaz(yol: str, icerik: str):
    url = f"https://{DATABRICKS_HOST}/api/2.0/fs/files{yol}?overwrite=true"
    headers = {
        "Authorization": f"Bearer {DATABRICKS_TOKEN_DOSYA}",
        "Content-Type": "application/octet-stream",
    }
    response = requests.put(url, headers=headers, data=icerik.encode("utf-8"), timeout=15)
    response.raise_for_status()


def domains_yaml_getir() -> str:
    return databricks_dosya_oku(DOMAINS_YML_YOLU)


def domains_yaml_kaydet(icerik: str):
    try:
        veri = yaml.safe_load(icerik)
    except yaml.YAMLError as e:
        raise ValueError(f"Geçersiz YAML: {e}")

    if not isinstance(veri, dict):
        raise ValueError("domains.yml bir sözlük (dict) olmalı, kök seviyede liste veya düz metin olamaz.")

    # A2: sadece sözdizimi değil, ŞEMA da doğrulanıyor - yanlış type değeri,
    # eksik zorunlu alan veya bilinmeyen enum artık sessizce kaydedilmiyor.
    domains_yaml_dogrula(veri)

    databricks_dosya_yaz(DOMAINS_YML_YOLU, icerik)