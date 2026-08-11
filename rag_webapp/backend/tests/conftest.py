import os
import sys
import types
import pytest
import psycopg2

def _test_db_host_belirle() -> str:
    """
    Testler iki farklı ortamdan çalıştırılabilir:
      1) Docker konteynerinin İÇİNDEN (docker compose exec) -> 'pgvector' hostname'i
         Compose'un iç DNS'i sayesinde çözülür.
      2) Windows/Mac host makineden doğrudan (pytest) -> 'pgvector' hiçbir şeye
         çözülmez, host makine sadece dışa açılan portu (localhost:5433) görür.

    /.dockerenv dosyası SADECE konteyner içinde var olur (Docker'ın kendi
    işaretidir, biz koymadık). Bu yüzden host tahmini yerine gerçek ortamı
    ölçüyoruz - TEST_DB_HOST env değişkeni varsa o her zaman önceliklidir,
    yoksa otomatik algılama devreye girer.
    """
    if os.getenv("TEST_DB_HOST"):
        return os.getenv("TEST_DB_HOST")
    return "pgvector" if os.path.exists("/.dockerenv") else "localhost"


def _test_db_port_belirle() -> int:
    if os.getenv("TEST_DB_PORT"):
        return int(os.getenv("TEST_DB_PORT"))
    # Konteyner içinde iç port 5432, host'tan bakınca dışa açılan port 5433
    # (bkz. docker-compose.yml: pgvector servisi "5433:5432")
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

import tools  # noqa: E402
tools.PG_BAGLANTI = TEST_PG_BAGLANTI

SCHEMA_SQL = """
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS genel_cache (
    anahtar TEXT PRIMARY KEY,
    deger TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    baslik TEXT,
    son_kaynaklar JSONB,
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


@pytest.fixture
def yeni_sohbet_id():
    return tools.yeni_sohbet_olustur()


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
def _main_modulunu_sahte_yap(monkeypatch):
    """tools.py'nin 'from main import ...' çağırdığı yerlerde gerçek main.py yerine
    bu sahte modülü kullanmasını sağlar - gerçek Gemini bağlantısı hiç kurulmaz.

    İSTİSNA: 'client' fixture'ı zaten gerçek main.py'yi import edip sys.modules'e
    kaydetmişse (bunu 'app' attribute'unun varlığından anlıyoruz - sahte main'de
    hiç yok), üzerine yazmıyoruz. Aksi halde client kullanan testlerin içinde
    yapılan 'import main' çağrıları yanlışlıkla sahte modülü görür."""
    mevcut = sys.modules.get("main")
    if mevcut is not None and hasattr(mevcut, "app"):
        return

    sahte_main = types.ModuleType("main")
    sahte_main.EŞİK_DEĞERİ = 0.5
    sahte_main.index = None

    class SahteSettings:
        llm = SahteLLM()

    sahte_main.Settings = SahteSettings
    monkeypatch.setitem(sys.modules, "main", sahte_main)


@pytest.fixture(scope="session")
def client():
    """FastAPI TestClient - main.py'yi gerçek Gemini/Databricks/pgvector SDK'larına
    hiç çıkmadan import eder (heavy sınıflar import öncesi LlamaIndex'in resmi test
    sınıflarıyla değiştirilir - bunlar BaseEmbedding/BaseLLM'den türediği için
    LlamaIndex'in içindeki isinstance kontrollerini sorunsuz geçer)."""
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
    mp.undo()

    with TestClient(main.app) as test_client:
        yield test_client