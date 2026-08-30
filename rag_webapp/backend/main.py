from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core.logging_config import loglamayi_kur
loglamayi_kur()  # router'lar (ve onların zincirleme import'ları) daha
                  # KURULMADAN önce çağrılıyor - aksi halde bazı modüller
                  # loglamayı henüz yapılandırılmamış hâlde import ederdi.

from core import config
from core import db
from core import domains as core_domains

# core.llm ve core.vector'ın yan etkili kurulumları (Settings.embed_model/llm,
# vector_store/index) router'lar zincirleme import edildiğinde zaten tetiklenir
# (örn. chat.router -> chat.service -> core.llm). Burada AYRICA import etmiyoruz -
# tekrar import etmek zararsız olurdu (Python modül cache'i sayesinde) ama
# gereksiz, router importları zaten yeterli.

from auth.router import router as auth_router
from admin.router import router as admin_router
from chat.router import router as chat_router
from documents.router import router as documents_router
from core import llm as core_llm  # noqa: F401 - açılışta Settings'i garanti kurmak için
from core import vector as core_vector  # noqa: F401 - açılışta index'i garanti kurmak için


app = FastAPI()


@app.on_event("startup")
def uygulama_baslarken():
    db.migrasyonlari_calistir()
    core_domains.domain_esiklerini_yukle()


app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_credentials=True,   # D3: kullanici_token cookie'sinin cross-origin gönderilebilmesi için zorunlu
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(chat_router)
app.include_router(documents_router)


@app.get("/health")
def health_check():
    return {"status": "ok"}