import os
from dotenv import load_dotenv

load_dotenv()

# ---- Veritabanı ----
PG_HOST = os.getenv("PG_HOST", "pgvector")
PG_PORT = int(os.getenv("PG_PORT", "5432"))
PG_DB = os.getenv("PG_DB", "articles_vectordb")
PG_USER = os.getenv("PG_USER", "rag_user")
PG_PASSWORD = os.getenv("PG_PASSWORD", "rag_password")

PG_BAGLANTI = dict(
    host=PG_HOST,
    port=PG_PORT,
    dbname=PG_DB,
    user=PG_USER,
    password=PG_PASSWORD,
)

# ---- Gemini ----
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
GEMINI_LLM_API_KEY = os.getenv("GEMINI_LLM_API_KEY") or GEMINI_API_KEY
GEMINI_EMBED_MODEL = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-001")
GEMINI_EMBED_DIM = int(os.getenv("GEMINI_EMBED_DIM", "3072"))
GEMINI_GUNLUK_LIMIT = int(os.getenv("GEMINI_GUNLUK_LIMIT", "500"))

# ---- Admin ----
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
ADMIN_TOKEN_SURESI = int(os.getenv("ADMIN_TOKEN_SURESI_SANIYE", str(24 * 60 * 60)))
KULLANICI_TOKEN_SURESI = int(os.getenv("KULLANICI_TOKEN_SURESI_SANIYE", str(60 * 60 * 24 * 7)))
KULLANICI_GUNLUK_SORU_LIMITI = int(os.getenv("KULLANICI_GUNLUK_SORU_LIMITI", "50"))
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI")
FRONTEND_BASE_URL = os.getenv("FRONTEND_BASE_URL", "http://localhost:5500/index.html")
# Backend'in KENDİ adresi - e-posta doğrulama linki (/eposta-dogrula) bir
# backend endpoint'i olduğu için FRONTEND_BASE_URL'i değil bunu kullanır.
# Önceden auth/router.py'de "http://localhost:8001" olarak hardcoded'dı -
# VPS'e taşınınca doğrulama linki kırılıyordu (README known-issues #3).
BACKEND_BASE_URL = os.getenv("BACKEND_BASE_URL", "http://localhost:8001")
BREVO_API_KEY = os.getenv("BREVO_API_KEY")
BREVO_GONDEREN_EPOSTA = os.getenv("BREVO_GONDEREN_EPOSTA")


# ---- Databricks ----
DATABRICKS_HOST = os.getenv("DATABRICKS_HOST")
DATABRICKS_TOKEN = os.getenv("DATABRICKS_TOKEN")
DOMAINS_YML_YOLU = os.getenv(
    "DOMAINS_YML_YOLU",
    "/Volumes/workspace/default/config_domain/domains.yml",
)

# ---- CORS ----
# .env'de virgülle ayrılmış liste verilebilir, örn:
# ALLOWED_ORIGINS=http://localhost:5500,https://articlespipeline.com
# 'file://null' anahtar kelimesi, tarayıcıda doğrudan dosya açılan (file://) durumunu temsil eder.
_ALLOWED_ORIGINS_RAW = os.getenv("ALLOWED_ORIGINS", "file://null")
ALLOWED_ORIGINS = [o.strip() for o in _ALLOWED_ORIGINS_RAW.split(",") if o.strip()]
# file:// için tarayıcı Origin header'ında "null" gönderir
if "file://null" in ALLOWED_ORIGINS:
    ALLOWED_ORIGINS.remove("file://null")
    ALLOWED_ORIGINS.append("null")

# ---- Vector store ----
VECTOR_TABLE_NAME = os.getenv("VECTOR_TABLE_NAME", "article_embeddings")

# ESKİ: bu sabit tools.py içinde, documents bölümünde tanımlıydı (satır 2111):
# KISISEL_BELGE_DOMAIN_ISARETI = "__kisisel__"

# YENİ: core/config.py'nin sonuna eklenecek
# F1 güvenlik: kişisel belgeler bu ayırt edici domain değerini taşır -
# makale_ara'nın domain seçili OLSA DA OLMASA DA bunu daima dışlaması için.
# None kullanmıyoruz çünkü "domain=None" zaten "filtre yok" anlamına geliyor,
# ayrı bir sentinel değer gerekiyordu. core/config.py'de: hem chat/retrieval.py
# (makale_ara'nın dışlama filtresi) hem documents/service.py (embed ederken
# domain etiketi) ortak kullanıyor - biri diğerine bağımlı olmasın diye.
KISISEL_BELGE_DOMAIN_ISARETI = "__kisisel__"
