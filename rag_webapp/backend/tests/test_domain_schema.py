"""
domain_schema.py birim testleri. DB/ağ yok, saf pydantic validasyonu.
"""
import pytest
from core.domain_schema import domains_yaml_dogrula, KaynakTuru


GECERLI_VERI = {
    "schema_version": 1,
    "domains": [
        {
            "name": "ai_tech",
            "display_name": "AI & Teknoloji",
            "sources": [
                {
                    "name": "techcrunch_ai",
                    "type": "rss_scrape",
                    "url": "https://techcrunch.com/feed/",
                    "content_container_class": "entry-content",
                    "paragraph_class": "wp-block-paragraph",
                },
                {
                    "name": "arstechnica_ai",
                    "url": "https://arstechnica.com/ai/feed",
                    "content_container_class": "post-content",
                    "paragraph_class": None,
                },
            ],
        }
    ],
}


def test_gecerli_yaml_dogrulanir():
    config = domains_yaml_dogrula(GECERLI_VERI)
    assert config.schema_version == 1
    assert len(config.domains) == 1
    assert config.domains[0].sources[0].type == KaynakTuru.RSS_SCRAPE


def test_type_belirtilmezse_varsayilan_rss_scrape():
    # İkinci source'ta type hiç yok - varsayılana düşmeli (geriye uyumluluk)
    config = domains_yaml_dogrula(GECERLI_VERI)
    assert config.domains[0].sources[1].type == KaynakTuru.RSS_SCRAPE


def test_bilinmeyen_type_reddedilir():
    bozuk = {
        "domains": [{
            "name": "x", "display_name": "X",
            "sources": [{"name": "y", "type": "arxiv_ap", "url": "https://x.com"}],  # yazım hatası
        }]
    }
    with pytest.raises(ValueError, match="şeması geçersiz"):
        domains_yaml_dogrula(bozuk)


def test_rss_scrape_icin_content_container_class_zorunlu():
    bozuk = {
        "domains": [{
            "name": "x", "display_name": "X",
            "sources": [{"name": "y", "type": "rss_scrape", "url": "https://x.com"}],  # eksik alan
        }]
    }
    with pytest.raises(ValueError, match="content_container_class zorunludur"):
        domains_yaml_dogrula(bozuk)


def test_arxiv_api_icin_content_container_class_gerekmez():
    veri = {
        "domains": [{
            "name": "eng", "display_name": "Mühendislik",
            "sources": [{
                "name": "arxiv_cs", "type": "arxiv_api",
                "url": "https://export.arxiv.org/api",
                "arxiv_category": "cs.SE",  # B1'de zorunlu hale geldi
            }],
        }]
    }
    config = domains_yaml_dogrula(veri)
    assert config.domains[0].sources[0].type == KaynakTuru.ARXIV_API
    assert config.domains[0].sources[0].content_container_class is None

def test_bos_domains_listesi_reddedilir():
    with pytest.raises(ValueError):
        domains_yaml_dogrula({"domains": []})


def test_sozluk_olmayan_deger_reddedilir():
    with pytest.raises(ValueError):
        domains_yaml_dogrula({"domains": [{"name": "x"}]})  # display_name, sources eksik

def test_arxiv_api_icin_kategori_zorunlu():
    bozuk = {
        "domains": [{
            "name": "engineering", "display_name": "Mühendislik",
            "sources": [{"name": "arxiv_cs_se", "type": "arxiv_api", "url": "https://export.arxiv.org/api/query"}],
        }]
    }
    with pytest.raises(ValueError, match="arxiv_category zorunludur"):
        domains_yaml_dogrula(bozuk)


def test_arxiv_api_kategoriyle_gecerli():
    veri = {
        "domains": [{
            "name": "engineering", "display_name": "Mühendislik",
            "sources": [{
                "name": "arxiv_cs_se", "type": "arxiv_api",
                "url": "https://export.arxiv.org/api/query",
                "arxiv_category": "cs.SE",
            }],
        }]
    }
    config = domains_yaml_dogrula(veri)
    kaynak = config.domains[0].sources[0]
    assert kaynak.arxiv_category == "cs.SE"
    assert kaynak.max_sonuc == 50  # varsayılan