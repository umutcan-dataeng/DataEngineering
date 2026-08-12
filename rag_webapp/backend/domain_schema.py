"""
domains.yml şema tanımı (Faz A2).

Kullanım yerleri:
1. tools.py -> domains_yaml_kaydet(): admin panelinden kaydedilen YAML,
   Databricks'e yazmadan ÖNCE burada doğrulanır. Şu ana kadar sadece
   yaml.safe_load ile sözdizimi kontrol ediliyordu - yanlış alan adı veya
   geçersiz 'type' değeri sessizce kaydediliyordu. Artık şema da kontrol edilir.
2. İleride (Faz B2) SourceAdapter seçimi: source.type alanına göre hangi
   ingestion adapter'ının çalışacağına karar verilecek.

NOT: Bu dosya sadece BACKEND tarafında (validasyon anında) kullanılır.
Databricks notebook'u YAML'ı ham dict olarak okumaya devam eder - pydantic'i
Databricks'e taşımıyoruz, sadece "kaydetme anında doğrula" sorumluluğu burada.
"""
from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class KaynakTuru(str, Enum):
    """
    Toplama YÖNTEMİ (kaynağın konusu değil, NASIL toplandığı).
    İngilizce değerler kasıtlı: ingestion kodundaki dallanma mantığı
    (Faz B2, B3) bu string'lerle if/elif yapacak.
    """
    RSS_SCRAPE = "rss_scrape"
    ARXIV_API = "arxiv_api"      # Faz B1'de eklenecek
    PUBMED_API = "pubmed_api"    # Faz E1'de eklenecek


class Source(BaseModel):
    name: str = Field(..., min_length=1, description="Kaynağın kısa kodu, örn. 'techcrunch_ai'")
    type: KaynakTuru = Field(
        default=KaynakTuru.RSS_SCRAPE,
        description="Toplama yöntemi. Belirtilmezse rss_scrape varsayılır (geriye uyumluluk).",
    )
    url: str = Field(..., min_length=1, description="RSS feed URL'i ya da API endpoint'i")
    content_container_class: Optional[str] = Field(
        default=None, description="rss_scrape için: makale gövdesinin CSS class'ı"
    )
    paragraph_class: Optional[str] = Field(
        default=None, description="rss_scrape için: paragraf CSS class'ı (opsiyonel, null olabilir)"
    )

    @model_validator(mode="after")
    def rss_scrape_zorunlu_alanlar(self) -> "Source":
        """
        type=rss_scrape ise content_container_class zorunlu (scraper'ın makale
        gövdesini bulabilmesi için). arxiv_api/pubmed_api için bu alan anlamsız,
        zorunlu tutmuyoruz - onların kendi zorunlu alanları Faz B/E'de eklenecek.
        """
        if self.type == KaynakTuru.RSS_SCRAPE and not self.content_container_class:
            raise ValueError(
                f"Kaynak '{self.name}': type=rss_scrape iken content_container_class zorunludur."
            )
        return self


class Domain(BaseModel):
    name: str = Field(..., min_length=1, description="Domain kodu, örn. 'ai_tech'")
    display_name: str = Field(..., min_length=1, description="Frontend'de gösterilecek ad")
    esik: float = Field(
        default=0.5,
        ge=0.0, le=1.0,
        description="Faz A3'te golden eval set ile kalibre edilen, domain'e özel retrieval "
                     "eşiği. Global main.py sabiti yerine buradan okunur. Yeni domain "
                     "eklenip unutulursa 0.5'e (eski davranış) düşer, hata fırlatmaz.",
    )
    sources: list[Source] = Field(..., min_length=1, description="En az bir kaynak zorunlu")

class DomainsConfig(BaseModel):
    schema_version: int = Field(default=1, description="Şema sürümü, ileride kırıcı değişiklik takibi için")
    domains: list[Domain] = Field(..., min_length=1, description="En az bir domain zorunlu")


def domains_yaml_dogrula(veri: dict) -> DomainsConfig:
    """
    Ham dict'i (yaml.safe_load çıktısı) DomainsConfig'e çevirir.
    Hata durumunda pydantic'in ValidationError'ını, tools.py'nin zaten
    yakaladığı ValueError'a çevirerek fırlatır - mevcut hata akışını korur.
    """
    try:
        return DomainsConfig(**veri)
    except Exception as e:
        raise ValueError(f"domains.yml şeması geçersiz: {e}")

