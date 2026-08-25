from llama_index.core import VectorStoreIndex
from llama_index.vector_stores.postgres import PGVectorStore

from core import config

# core.llm import edilmeden bu dosya tek başına anlamlı değil - index'in
# embed_model'i (VectorStoreIndex.from_vector_store çağrısında Settings.embed_model
# okunur) core/llm.py'nin Settings.embed_model'i AYARLAMIŞ olmasına bağımlı.
# Bu yüzden core/llm.py, core/vector.py'den ÖNCE import edilmiş olmalı -
# main.py'de router'ları include ederken bu sıra korunacak (Adım 5).
from core import llm as core_llm  # noqa: F401 - yalnızca import sırasını garanti etmek için

vector_store = PGVectorStore.from_params(
    host=config.PG_HOST,
    port=config.PG_PORT,
    database=config.PG_DB,
    user=config.PG_USER,
    password=config.PG_PASSWORD,
    table_name=config.VECTOR_TABLE_NAME,
    embed_dim=config.GEMINI_EMBED_DIM,
)
index = VectorStoreIndex.from_vector_store(vector_store)