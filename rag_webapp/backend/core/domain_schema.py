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
    ARXIV_API = "arxiv_api"          # Faz B1'de eklendi
    PUBMED_API = "pubmed_api"        # Faz E1'de eklendi
    OPENALEX_API = "openalex_api"    # Şu an domains.yml'de KULLANILMIYOR - CORE denemesi
                                      # geri alındı (kendi dosya deposu güvenilmezdi, %95+ 404).
                                      # OpenAlex ölçüldü, çalışan bir yöntem olduğu doğrulandı
                                      # (bkz. Roadmap v2, Ek A) - talep-güdümlü bir backlog
                                      # kararı olarak enum'da bekletiliyor, aktif değil.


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

    arxiv_category: Optional[str] = Field(
        default=None,
        description="arxiv_api için ZORUNLU: arXiv kategori kodu, örn. 'cs.SE', 'cs.AI'.",
    )
    max_sonuc: int = Field(
        default=50,
        ge=1, le=200,
        description="arxiv_api için: tek çekimde en fazla kaç makale istensin (arXiv nezaket "
                     "kuralı gereği makul tutulmalı, varsayılan 50).",
    )

    pubmed_sorgu: Optional[str] = Field(
        default=None,
        description="pubmed_api için ZORUNLU: PubMed esearch sorgu string'i (MeSH Major Topic "
                     "önerilir), örn. '\"Neurosurgery\"[Majr]'.",
    )

    openalex_topic_id: Optional[str] = Field(
        default=None,
        description="openalex_api için ZORUNLU (şu an domains.yml'de aktif kullanımı yok - "
                     "bkz. Roadmap v2 Ek A). OpenAlex primary_topic.id kodu/kodları, virgülle "
                     "ayrılmış, örn. 'T14446' ya da 'T13045,T13290'.",
    )

    dal: Optional[str] = Field(
        default=None,
        description="Opsiyonel alt-dal etiketi (örn. 'yazilim', 'insaat', 'biyomedikal'). "
                     "source_type'tan bağımsız, herhangi bir kaynağa eklenebilir; extra JSON'una "
                     "yazılır ve makale_ara'da filtre parametresi olarak kullanılır. "
                     "Belirtilmezse dal filtresi devre dışı kalır (geriye uyumlu, zorunlu değil).",
    )

    @model_validator(mode="after")
    def kaynak_turune_gore_zorunlu_alanlar(self) -> "Source":
        """
        Her source_type'ın kendine özel zorunlu alanı var. Yanlış/eksik alanla
        kaydedilen bir kaynak, ingestion çalışırken (Databricks'te, saatler sonra)
        değil, admin panelinden kaydedilirken (anında) reddedilsin istiyoruz.
        """
        if self.type == KaynakTuru.RSS_SCRAPE and not self.content_container_class:
            raise ValueError(
                f"Kaynak '{self.name}': type=rss_scrape iken content_container_class zorunludur."
            )
        if self.type == KaynakTuru.ARXIV_API and not self.arxiv_category:
            raise ValueError(
                f"Kaynak '{self.name}': type=arxiv_api iken arxiv_category zorunludur (örn. 'cs.SE')."
            )
        if self.type == KaynakTuru.PUBMED_API and not self.pubmed_sorgu:
            raise ValueError(
                f"Kaynak '{self.name}': type=pubmed_api iken pubmed_sorgu zorunludur "
                f"(örn. '\"Neurosurgery\"[Majr]')."
            )
        if self.type == KaynakTuru.OPENALEX_API and not self.openalex_topic_id:
            raise ValueError(
                f"Kaynak '{self.name}': type=openalex_api iken openalex_topic_id zorunludur "
                f"(örn. 'T14446' ya da 'T13045,T13290')."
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
    hibrit_kullan: bool = Field(
        default=False,
        description="Faz C1'de kalibre edildi: BM25/RRF hibrit arama her domain'de "
                     "iyileşme getirmiyor. engineering'de (yoğun teknik terminoloji, "
                     "'OpenCodeReview' gibi özgün terimler) recall@5'i ~5 kat artırdı "
                     "(0.10 -> 0.54); ai_tech'te (kısa/yoğun-tekrarlı haber korpusu, "
                     "aynı olayın onlarca makalesi) tam tersi etki yaptı, mrr -0.16 "
                     "düştü - RRF'nin beraberlik (tie) davranışı, dense'in zaten net "
                     "olan sıralamasını bulandırdı. Varsayılan False: yeni bir domain "
                     "eklenip bu alan unutulursa güvenli (dense-only) tarafa düşer.",
    )
    rerank_kullan: bool = Field(
        default=False,
        description="Faz C2: cross-encoder (bge-reranker-v2-m3) ile adayları yeniden "
                     "sıralama. C1'in adayları BULMA işinden ayrı bir katman - hibrit/dense "
                     "hangi chunk'ların aday olduğuna karar verir, rerank bu adaylar "
                     "ARASINDAKİ sırayı inceltir. Ölçülmeden varsayılan False - yeni domain "
                     "güvenli tarafa düşer.",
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