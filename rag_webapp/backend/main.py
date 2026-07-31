import os
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from llama_index.core import VectorStoreIndex, PromptTemplate
from llama_index.vector_stores.postgres  import PGVectorStore
from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
from llama_index.llms.google_genai import GoogleGenAI
from llama_index.core import Settings

load_dotenv()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

Settings.embed_model = GoogleGenAIEmbedding(
    model_name="gemini-embedding-001",
    api_key=GEMINI_API_KEY,
)
Settings.llm = GoogleGenAI(
    model="gemini-flash-latest",
    api_key=GEMINI_API_KEY,
)

vector_store = PGVectorStore.from_params(
    host="pgvector",
    port=5432,
    database="articles_vectordb",
    user="rag_user",
    password="rag_password",
    table_name="article_embeddings",
    embed_dim=3072,
)
index = VectorStoreIndex.from_vector_store(vector_store)

qa_prompt = PromptTemplate(
    "Aşağıdaki bağlamı kullanarak soruyu cevapla.\n"
    "SADECE bağlamdaki bilgileri kullan, kendi genel bilgini KESİNLİKLE kullanma.\n"
    "Eğer bağlamda yeterli bilgi yoksa, ŞU CÜMLEYİ AYNEN kullan: "
    "'Toplanan kaynaklarda bu konuda yeterli bilgi bulunamadı.'\n"
    "---------------------\n"
    "{context_str}\n"
    "---------------------\n"
    "Soru: {query_str}\n"
    "Cevap: "
)

EŞİK_DEĞERİ = 0.5

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class SoruIstegi(BaseModel):
    soru: str


@app.post("/sor")
def soru_sor(istek: SoruIstegi):
    soru = istek.soru
    retriever = index.as_retriever(similarity_top_k=5)
    nodes = retriever.retrieve(soru)

    if not nodes:
        return {"cevap": "Toplanan kaynaklarda bu konuda yeterli bilgi bulunamadı.", "kaynaklar": []}

    en_iyi_skor = max(node.score for node in nodes)
    if en_iyi_skor < EŞİK_DEĞERİ:
        return {"cevap": "Toplanan kaynaklarda bu konuda yeterli bilgi bulunamadı.", "kaynaklar": []}

    query_engine = index.as_query_engine(similarity_top_k=5, text_qa_template=qa_prompt)
    cevap = query_engine.query(soru)

    kaynaklar = {}
    for node in cevap.source_nodes:
        link = node.metadata.get('link')
        if link and link not in kaynaklar:
            kaynaklar[link] = node.metadata.get('title')

    return {
        "cevap": str(cevap),
        "kaynaklar": [{"title": t, "link": l} for l, t in kaynaklar.items()],
    }


@app.get("/health")
def health_check():
    return {"status": "ok"}