from airflow.sdk import DAG
from airflow.providers.standard.operators.python import PythonOperator
from datetime import datetime

def veri_cek():
    print("Veri çekiliyor...")

def veri_isle():
    print("Veri işleniyor...")

def rapor_gonder():
    print("Rapor gönderiliyor...")

with DAG(
    dag_id="ilk_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule=None,
    catchup=False,
) as dag:

    task1 = PythonOperator(task_id="veri_cek", python_callable=veri_cek)
    task2 = PythonOperator(task_id="veri_isle", python_callable=veri_isle)
    task3 = PythonOperator(task_id="rapor_gonder", python_callable=rapor_gonder)

    task1 >> task2 >> task3

#with DAG(...) as dag: → bir DAG tanımlıyoruz, dag_id onun benzersiz ismi (Airflow arayüzünde bu isimle görünecek)
#schedule=None → şimdilik otomatik zamanlama yok, elle tetikleyeceğiz (Hafta 10'daki schedule.every().day... 
#mantığını birazdan buraya da ekleyeceğiz)
#catchup=False → Airflow, start_date'ten bugüne kadar "kaçırılmış" çalıştırmaları geriye dönük tetiklemesin
#(bu default True olduğunda kafa karıştırıcı sürprizlere yol açabilir, yeni başlayanlar için False daha güvenli)
#PythonOperator(task_id=..., python_callable=...) → hangi Python fonksiyonunun bu task'ı temsil ettiğini bağlıyor
#task1 >> task2 >> task3 → Hafta 13-14'te ref()'in otomatik kurduğu bağımlılığı, burada elle kuruyoruz: önce task1 bitsin,
#sonra task2 başlasın, o bitsin task3 başlasın

#_PIP_ADDITIONAL_REQUIREMENTS: ${_PIP_ADDITIONAL_REQUIREMENTS:-beautifulsoup4 requests}  pip install ekliyosun import airflow'a
#docker_yml'e
#docker compose down
#docker compose up -d