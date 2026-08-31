import os
import sys
import types
import pytest
import psycopg2

def _test_db_host_belirle() -> str:
    if os.getenv("TEST_DB_HOST"):
        return os.getenv("TEST_DB_HOST")
    return "pgvector" if os.path.exists("/.dockerenv") else "localhost"


def _test_db_port_belirle() -> int:
    if os.getenv("TEST_DB_PORT"):
        return int(os.getenv("TEST_DB_PORT"))
    return 5432 if os.path.exists("/.dockerenv") else 5433


TEST_PG_BAGLANTI = dict(
    host=_test_db_host_belirle(),
    port=_test_db_port_belirle(),
    dbname=os.getenv("TEST_DB_NAME", "articles_vectordb_test"),
    user=os.getenv("TEST_DB_USER", "rag_user"),
    password=os.getenv("TEST_DB_PASSWORD", "rag_password"),
)

os.environ.setdefault("GEMINI_API_KEY", "test-key")
os.environ.setdefault("DATABRICKS_HOST", "test.databricks.local")
os.environ.setdefault("DATABRICKS_TOKEN", "test-token")

from core import db  # noqa: E402
db.PG_BAGLANTI = TEST_PG_BAGLANTI

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS genel_cache (
    anahtar TEXT PRIMARY KEY,
    deger TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS kullanicilar (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    sifre_hash TEXT,
    google_sub TEXT UNIQUE,
    eposta_dogrulandi BOOLEAN NOT NULL DEFAULT FALSE,
    aktif BOOLEAN NOT NULL DEFAULT TRUE,
    ad TEXT,
    soyad TEXT,
    dogum_tarihi DATE,
    ulke TEXT,
    is_admin BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    baslik TEXT,
    son_kaynaklar JSONB,
    user_id UUID REFERENCES kullanicilar(id) ON DELETE CASCADE,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    rol TEXT NOT NULL,
    icerik TEXT NOT NULL,
    kaynaklar JSONB,
    araclar JSONB,
    gorseller JSONB,
    kanit_sentezi JSONB,
    geri_bildirim TEXT,
    geri_bildirim_yorumu TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS gunluk_kullanim (
    tarih DATE PRIMARY KEY,
    istek_sayisi INT NOT NULL DEFAULT 0,
    token_toplam BIGINT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS istek_loglari (
    id SERIAL PRIMARY KEY,
    zaman TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS admin_giris_loglari (
    id SERIAL PRIMARY KEY,
    cihaz TEXT,
    konum TEXT,
    zaman TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS sistem_ayarlari (
    anahtar TEXT PRIMARY KEY,
    deger TEXT
);

CREATE TABLE IF NOT EXISTS data_article_embeddings (
    id SERIAL PRIMARY KEY,
    text TEXT,
    metadata_ JSONB
);
"""

TRUNCATE_SQL = """
TRUNCATE genel_cache, messages, conversations, gunluk_kullanim,
         istek_loglari, admin_giris_loglari, sistem_ayarlari,
         data_article_embeddings RESTART IDENTITY CASCADE;
"""
# NOT: kullanicilar bilinçli olarak dışarıda - test kullanıcısı (_test_kullanici_id)
# session boyunca kalıcı olmalı, her testten önce silinmemeli. conversations
# zaten her testte TRUNCATE ediliyor, kullanıcı-conversation ilişkisi kirlenmiyor.


@pytest.fixture(scope="session", autouse=True)
def _test_db_hazirla():
    conn = psycopg2.connect(**TEST_PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(SCHEMA_SQL)
    conn.commit()
    cur.close()
    conn.close()


@pytest.fixture(autouse=True)
def _her_testten_once_temizle():
    conn = psycopg2.connect(**TEST_PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(TRUNCATE_SQL)
    conn.commit()
    cur.close()
    conn.close()


@pytest.fixture(scope="session")
def _test_kullanici_id():
    """D3 sonrası: sohbet fonksiyonları artık user_id istiyor, endpoint'ler
    artık auth cookie istiyor. Bu, session boyunca YAŞAYAN tek bir test
    kullanıcısı - kullanicilar TRUNCATE dışında tutulduğu için her test
    fonksiyonu arasında hayatta kalır (conversations/messages yine de her
    testte temizleniyor, kirlenme riski yok)."""
    conn = psycopg2.connect(**TEST_PG_BAGLANTI)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO kullanicilar (email, eposta_dogrulandi, aktif) "
        "VALUES (%s, TRUE, TRUE) "
        "ON CONFLICT (email) DO UPDATE SET eposta_dogrulandi = TRUE, aktif = TRUE "
        "RETURNING id",
        ("test-kullanici@test.local",),
    )
    kullanici_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return str(kullanici_id)


@pytest.fixture
def yeni_sohbet_id(_test_kullanici_id):
    from chat import service as chat_service
    return chat_service.yeni_sohbet_olustur(_test_kullanici_id)


class SahteLLMYaniti:
    def __init__(self, text):
        self.text = text

    def __str__(self):
        return self.text


class SahteLLM:
    """acomplete çağrılarını gerçek Gemini API'sine gitmeden simüle eder."""

    async def acomplete(self, prompt):
        return SahteLLMYaniti(f"[TEST-ÖZET] {prompt[:30]}...")


@pytest.fixture
def sahte_llm():
    return SahteLLM()


@pytest.fixture(autouse=True)
def _core_llm_ve_vector_sahte_yap(monkeypatch):
    """
    ESKİ (main.py döneminde): sahte bir 'main' modülü enjekte edip
    main.index / main.Settings veriyordu - tools.py'nin 'from main import ...'
    satırları bunu görüyordu.

    YENİ: core/llm.py ve core/vector.py artık modülerleştirmenin gerçek
    kaynağı. chat/retrieval.py, documents/service.py, images/service.py
    hepsi 'from core.llm import Settings' / 'from core.vector import index'
    yapıyor (fonksiyon-içi, R8 kuralı). Bu yüzden sahte modülleri artık
    sys.modules['core.llm'] / sys.modules['core.vector'] anahtarlarına
    enjekte ediyoruz.

    İSTİSNA: 'client' fixture'ı zaten gerçek core.llm/core.vector'ı import
    edip sys.modules'e kaydetmişse (bunu core.vector'da 'index' attribute'unun
    gerçek bir VectorStoreIndex olup olmamasından değil, modülün zaten var
    olmasından anlıyoruz), üzerine yazmıyoruz.
    """
    if "core.llm" in sys.modules and "core.vector" in sys.modules:
        return

    sahte_llm_mod = types.ModuleType("core.llm")

    class SahteSettings:
        llm = SahteLLM()
        embed_model = None

    async def _sahte_guvenli_llm_cagrisi(llm, prompt):
        """core.llm._guvenli_llm_cagrisi'nin sahte karşılığı - gerçek Semaphore/
        sleep olmadan, doğrudan llm.acomplete'i çağırıp string döner. Bazı
        modüllerin (chat.tools, chat.service, documents.service, images.service)
        ilk import edildiğinde zincirleme olarak bu isme ihtiyaç duyabilmesi
        ihtimaline karşı sahte modül eksiksiz olsun diye eklendi."""
        yanit = await llm.acomplete(prompt)
        return str(yanit).strip()

    sahte_llm_mod.Settings = SahteSettings
    sahte_llm_mod.GEMINI_ESZAMANLI_LIMIT = None
    sahte_llm_mod._guvenli_llm_cagrisi = _sahte_guvenli_llm_cagrisi

    sahte_vector_mod = types.ModuleType("core.vector")
    sahte_vector_mod.index = None
    sahte_vector_mod.vector_store = None

    monkeypatch.setitem(sys.modules, "core.llm", sahte_llm_mod)
    monkeypatch.setitem(sys.modules, "core.vector", sahte_vector_mod)


@pytest.fixture(scope="session")
def client(_test_kullanici_id):
    """FastAPI TestClient - main.py'yi gerçek Gemini/Databricks/pgvector SDK'larına
    hiç çıkmadan import eder (heavy sınıflar import öncesi LlamaIndex'in resmi test
    sınıflarıyla değiştirilir).

    D3 SONRASI EKLENDİ: Tüm /sor, /sohbet* endpoint'leri artık kullanici_token
    cookie'si bekliyor (auth_service.kullanici_dogrula). Gerçek giriş akışını
    (bcrypt, cookie set etme) simüle etmek yerine FastAPI'nin kendi test aracını
    kullanıyoruz - dependency_overrides ile kullanici_dogrula'yı, session
    boyunca sabit _test_kullanici_id'yi döndüren bir sahte fonksiyonla
    değiştiriyoruz. auth_service.kullanici_id_ile_getir GERÇEK fonksiyon olarak
    kalıyor (override edilmiyor) - router'daki e-posta doğrulama kontrolü
    gerçek DB satırını okusun diye (_test_kullanici_id zaten eposta_dogrulandi=TRUE
    ile oluşturuldu)."""
    from fastapi.testclient import TestClient
    import llama_index.embeddings.google_genai as ggenai_embed_mod
    import llama_index.llms.google_genai as ggenai_llm_mod
    import llama_index.vector_stores.postgres as pgvector_mod
    from llama_index.core import VectorStoreIndex as RealVectorStoreIndex
    from llama_index.core.embeddings import MockEmbedding
    from llama_index.core.llms import MockLLM

    def sahte_embedding_factory(*a, **k):
        return MockEmbedding(embed_dim=8)

    def sahte_llm_factory(*a, **k):
        return MockLLM()

    class SahteVectorStore:
        @staticmethod
        def from_params(*a, **k):
            return object()

    mp = pytest.MonkeyPatch()
    mp.setattr(ggenai_embed_mod, "GoogleGenAIEmbedding", sahte_embedding_factory)
    mp.setattr(ggenai_llm_mod, "GoogleGenAI", sahte_llm_factory)
    mp.setattr(pgvector_mod, "PGVectorStore", SahteVectorStore)
    mp.setattr(RealVectorStoreIndex, "from_vector_store", staticmethod(lambda vs: object()))

    import main
    from auth import service as auth_service
    mp.undo()

    def _sahte_kullanici_dogrula():
        return {"kullanici_id": _test_kullanici_id, "email": "test-kullanici@test.local"}

    main.app.dependency_overrides[auth_service.kullanici_dogrula] = _sahte_kullanici_dogrula

    with TestClient(main.app) as test_client:
        yield test_client

    main.app.dependency_overrides.clear()