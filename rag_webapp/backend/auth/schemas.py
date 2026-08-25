from pydantic import BaseModel


class KayitIstegi(BaseModel):
    email: str
    sifre: str
    ad: str
    soyad: str
    dogum_tarihi: str  # 'YYYY-MM-DD' formatında, frontend'in <input type="date"> çıktısı zaten bu formatta
    ulke: str


class SifreSifirlamaIstegiModeli(BaseModel):
    email: str


class SifreSifirlamaOnayIstegi(BaseModel):
    token: str
    yeni_sifre: str


class GirisIstegi(BaseModel):
    email: str
    sifre: str


class KullaniciAktiflikIstegi(BaseModel):
    aktif: bool


class ProfilGuncelleIstegi(BaseModel):
    ad: str
    soyad: str