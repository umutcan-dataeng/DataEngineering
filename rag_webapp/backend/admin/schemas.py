from pydantic import BaseModel


class AdminGirisIstegi(BaseModel):
    sifre: str
    cihaz: str | None = None
    konum: str | None = None


class AyarlarIstegi(BaseModel):
    isim: str | None = None
    tema: str | None = None


class CacheSilIstegi(BaseModel):
    anahtar: str


class DomainsKaydetIstegi(BaseModel):
    icerik: str