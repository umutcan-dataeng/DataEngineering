from airflow.sdk import DAG
from airflow.providers.standard.operators.python import PythonOperator
from datetime import datetime
import requests
from bs4 import BeautifulSoup
import csv

def kitaplari_cek():
    url = "http://books.toscrape.com/"
    response = requests.get(url)
    soup = BeautifulSoup(response.text, "html.parser")

    kitaplar = soup.find_all("article", class_="product_pod")

    sonuc = []
    for kitap in kitaplar:
        isim = kitap.h3.a["title"]
        fiyat = kitap.find("p", class_="price_color").text
        sonuc.append({"isim": isim, "fiyat": fiyat})

    with open("/opt/airflow/dags/kitaplar_airflow.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["isim", "fiyat"])
        writer.writeheader()
        writer.writerows(sonuc)

    print(f"{len(sonuc)} kitap çekildi ve kaydedildi.")

with DAG(
    dag_id="kitap_scraper_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule=None,
    catchup=False,
) as dag:

    task_scrape = PythonOperator(
        task_id="kitaplari_cek",
        python_callable=kitaplari_cek,
    )