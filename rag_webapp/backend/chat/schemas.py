from typing import List

from pydantic import BaseModel


class Mesaj(BaseModel):
    rol: str
    icerik: str


class SoruIstegi(BaseModel):
    soru: str
    gecmis: List[Mesaj] = []
    conversation_id: str | None = None
    kullanici_talimati: str | None = None
    aktif_domain: str | None = None  # D1: kullanıcının seçtiği domain, None = "Tüm Alanlar"


class BaslikGuncelleIstegi(BaseModel):
    baslik: str


class GeriBildirimIstegi(BaseModel):
    tip: str
    yorum: str | None = None