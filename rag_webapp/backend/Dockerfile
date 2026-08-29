FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
# C2: HF modelleri (reranker) bu klasöre inecek, image'a gömülecek -
# runtime'da tekrar indirmeye gerek kalmasın diye build-time'da dolduruyoruz.
ENV HF_HOME=/app/.hf_cache

# GPU/CPU torch seçimi build-time argümanıyla yapılıyor. VARSAYILAN "cpu" -
# production (Hetzner CX22, GPU'suz VPS) bilerek burada GÜVENLİ tarafta
# kalıyor, hiçbir --build-arg verilmezse eski (CPU-only) davranış AYNEN
# korunuyor. Yerel geliştirmede (RTX'li makine) docker-compose.yml
# TORCH_VARIANT=cuda geçerek bunu override ediyor - Faz C-revize'de
# bge-reranker-v2-m3'ün CPU'da ~1dk/soru sürdüğü ölçüldü, GPU'da bunun
# kayda değer ölçüde düşmesi bekleniyor.
ARG TORCH_VARIANT=cpu
RUN if [ "$TORCH_VARIANT" = "cuda" ]; then \
        echo "[BUILD] CUDA'lı torch kuruluyor (cu124)"; \
        pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cu124; \
    else \
        echo "[BUILD] CPU-only torch kuruluyor"; \
        pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu; \
    fi

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# C2: bge-reranker-v2-m3 ağırlıklarını BUILD-TIME'da indirip image'a gömüyoruz
# (~1.1GB). Böylece container her başladığında/restart olduğunda ağa gerek
# kalmadan, gecikmesiz hazır. Image büyür ama runtime güvenilirliği kazanır -
# tek makinelik docker-compose kurulumu için doğru trade-off (volume-mount
# cache, çok daha büyük modellerde - 10GB+ LLM gibi - tercih edilir).
# NOT: sentence-transformers (dolayısıyla CrossEncoder), bir üstteki
# "pip install -r requirements.txt" adımıyla ZATEN kurulmuş olmalı - bu
# satır ondan ÖNCE gelirse ModuleNotFoundError alınır (canlıda görüldü).
RUN python -c "from sentence_transformers import CrossEncoder; CrossEncoder('BAAI/bge-reranker-v2-m3')"

COPY main.py .
COPY core/ core/
COPY auth/ auth/
COPY chat/ chat/
COPY documents/ documents/
COPY images/ images/
COPY admin/ admin/
COPY pytest.ini .
COPY tests/ tests/

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]