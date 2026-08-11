FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .
COPY tools.py .
COPY config.py .
COPY pytest.ini .
COPY tests/ tests/
COPY domain_schema.py .

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]