import asyncio

from llama_index.core import Settings
from llama_index.embeddings.google_genai import GoogleGenAIEmbedding
from llama_index.llms.google_genai import GoogleGenAI

from core import config


GEMINI_API_KEY = config.GEMINI_API_KEY
GEMINI_LLM_API_KEY = config.GEMINI_LLM_API_KEY  # eklendi

Settings.embed_model = GoogleGenAIEmbedding(
    model_name=config.GEMINI_EMBED_MODEL,
    api_key=GEMINI_API_KEY,          # embedding paid key'de kalıyor
)
Settings.llm = GoogleGenAI(
    model=config.GEMINI_MODEL,
    api_key=GEMINI_LLM_API_KEY,      # cevap üretimi artık free key'de
    temperature=0,
)

GEMINI_ESZAMANLI_LIMIT = asyncio.Semaphore(4)


async def _guvenli_llm_cagrisi(llm, prompt: str) -> str:
    async with GEMINI_ESZAMANLI_LIMIT:
        yanit = await llm.acomplete(prompt)
        await asyncio.sleep(1.5)  # kota aşımını önlemek için nefes payı
        return str(yanit).strip()