#!/usr/bin/env bash
set -e

echo "=== ArticlesPipeline Kurulum ==="

# 1) .env dosyalarini kontrol et / olustur
if [ ! -f airflow-docker/.env ]; then
    cp airflow-docker/.env.example airflow-docker/.env
    echo "[UYARI] airflow-docker/.env olusturuldu - lutfen icini doldur!"
else
    echo "[OK] airflow-docker/.env zaten var."
fi

if [ ! -f rag_webapp/backend/.env ]; then
    cp rag_webapp/backend/.env.example rag_webapp/backend/.env
    echo "[UYARI] rag_webapp/backend/.env olusturuldu - lutfen icini doldur!"
else
    echo "[OK] rag_webapp/backend/.env zaten var."
fi

# 2) FERNET_KEY kontrolu
if ! grep -q "FERNET_KEY=.\+" airflow-docker/.env 2>/dev/null; then
    echo "FERNET_KEY bos, otomatik uretiliyor..."
    FERNET_KEY=$(python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
    echo "FERNET_KEY=$FERNET_KEY" >> airflow-docker/.env
    echo "[OK] FERNET_KEY uretildi."
fi

# 3) Kritik degiskenlerin doldurulup doldurulmadigini kontrol et
if grep -q "GEMINI_API_KEY=$" rag_webapp/backend/.env || grep -q "ADMIN_PASSWORD=$" rag_webapp/backend/.env; then
    echo "[DUR] rag_webapp/backend/.env icinde doldurulmamis alanlar var (GEMINI_API_KEY / ADMIN_PASSWORD)."
    echo "Lutfen dosyayi doldur, sonra scripti tekrar calistir."
    exit 1
fi

# 4) Docker Compose baslat
echo "Docker servisleri baslatiliyor..."
cd airflow-docker
docker compose up -d

# 5) rag-backend saglik kontrolu bekleme
echo "rag-backend'in hazir olmasi bekleniyor..."
for i in $(seq 1 30); do
    sleep 2
    DURUM=$(docker compose ps rag-backend --format json | python3 -c "import sys,json; print(json.load(sys.stdin).get('Health',''))" 2>/dev/null || echo "")
    if [ "$DURUM" = "healthy" ]; then
        echo "=== Kurulum tamamlandi! ==="
        echo "Airflow UI:  http://localhost:8080  (airflow / airflow)"
        echo "RAG Backend: http://localhost:8001/health"
        echo "Frontend:    rag_webapp/frontend/index.html dosyasini tarayicida ac"
        exit 0
    fi
done

echo "[UYARI] rag-backend 60 saniye icinde saglikli duruma gecmedi."
echo "Kontrol et: docker compose logs rag-backend --tail 50"