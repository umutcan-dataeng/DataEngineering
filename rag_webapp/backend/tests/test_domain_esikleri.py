"""
A3: domain_esiklerini_yukle / domain_esigini_getir birim testleri.
Gerçek Databricks'e gitmeden, domains_yaml_getir'i monkeypatch ile sahteler.
"""
from core import domains as core_domains


SAHTE_DOMAINS_YML = """
schema_version: 1
domains:
  - name: ai_tech
    display_name: "AI & Teknoloji"
    esik: 0.6
    sources:
      - name: techcrunch_ai
        type: rss_scrape
        url: "https://techcrunch.com/feed"
        content_container_class: "entry-content"
"""


def test_domain_esiklerini_yukle_cache_doldurur(monkeypatch):
    monkeypatch.setattr(core_domains, "domains_yaml_getir", lambda: SAHTE_DOMAINS_YML)
    core_domains.domain_esiklerini_yukle()
    assert core_domains._domain_esikleri_cache == {"ai_tech": 0.6}


def test_domain_esigini_getir_kalibre_edilmis_degeri_doner(monkeypatch):
    monkeypatch.setattr(core_domains, "domains_yaml_getir", lambda: SAHTE_DOMAINS_YML)
    core_domains.domain_esiklerini_yukle()
    assert core_domains.domain_esigini_getir("ai_tech") == 0.6


def test_domain_esigini_getir_bilinmeyen_domain_varsayilana_duser(monkeypatch):
    monkeypatch.setattr(core_domains, "domains_yaml_getir", lambda: SAHTE_DOMAINS_YML)
    core_domains.domain_esiklerini_yukle()
    assert core_domains.domain_esigini_getir("saglik") == core_domains._VARSAYILAN_ESIK


def test_domain_esigini_getir_domain_none_varsayilana_duser(monkeypatch):
    monkeypatch.setattr(core_domains, "domains_yaml_getir", lambda: SAHTE_DOMAINS_YML)
    core_domains.domain_esiklerini_yukle()
    assert core_domains.domain_esigini_getir(None) == core_domains._VARSAYILAN_ESIK


def test_domain_esiklerini_yukle_hata_durumunda_bos_cache_ile_devam_eder(monkeypatch):
    def patlayan_fonksiyon():
        raise ConnectionError("Databricks'e ulaşılamadı")

    monkeypatch.setattr(core_domains, "domains_yaml_getir", patlayan_fonksiyon)
    core_domains.domain_esiklerini_yukle()
    assert core_domains._domain_esikleri_cache == {}
    assert core_domains.domain_esigini_getir("ai_tech") == core_domains._VARSAYILAN_ESIK