from pydantic import BaseModel


class CacheSilIstegi(BaseModel):
    anahtar: str


class DomainsKaydetIstegi(BaseModel):
    icerik: str