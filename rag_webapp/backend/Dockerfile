FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1
# C2: HF modelleri (reranker) bu klasöre inecek, image'a gömülecek -
# runtime'da tekrar indirmeye gerek kalmasın diye build-time'da dolduruyoruz.
ENV HF_HOME=/app/.hf_cache

# CPU-only torch'u AYRI kuruyoruz - sentence-transformers'ı requirements.txt
# üzerinden kurarsan pip varsayılan CUDA wheel'ini çeker (birkaç GB), GPU'suz
# container'da gereksiz. Bu satır önce çalışınca sentence-transformers
# kurulumu zaten kurulu CPU torch'u bulup üzerine binmiyor tekrar indirmiyor.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# C2: bge-reranker-v2-m3 ağırlıklarını BUILD-TIME'da indirip image'a gömüyoruz
# (~1.1GB). Böylece container her başladığında/restart olduğunda ağa gerek
# kalmadan, gecikmesiz hazır. Image büyür ama runtime güvenilirliği kazanır -
# tek makinelik docker-compose kurulumu için doğru trade-off (volume-mount
# cache, çok daha büyük modellerde - 10GB+ LLM gibi - tercih edilir).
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