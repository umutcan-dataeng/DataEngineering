from airflow.sdk import DAG
from airflow.providers.standard.operators.python import PythonOperator
from datetime import datetime


def hata_bildirimi_gonder(context):
    """fetch_articles_dagProject.py'deki AYNI fonksiyon - kopya kod önlemek
    için ayrı bir shared modüle taşınabilir (ileride), şimdilik davranış
    paritesi kritik: haftalık rapor da sessizce başarısız olmasın."""
    import smtplib
    from email.mime.text import MIMEText
    from airflow.sdk import Variable

    GMAIL_SIFRE = Variable.get("gmail_app_password")
    gonderen = "umutcanokumus23@gmail.com"
    alici = "umutcanokumus23@gmail.com"

    task_id = context["task_instance"].task_id
    dag_id = context["dag"].dag_id
    calisma_tarihi = context["ts"]
    log_url = context["task_instance"].log_url

    mesaj_govdesi = (
        f"Pipeline: {dag_id}\n"
        f"Başarısız olan task: {task_id}\n"
        f"Çalışma zamanı: {calisma_tarihi}\n"
        f"Log linki: {log_url}\n"
    )

    msg = MIMEText(mesaj_govdesi)
    msg["From"] = gonderen
    msg["To"] = alici
    msg["Subject"] = f"[HATA] Airflow: {dag_id} - {task_id}"

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(gonderen, GMAIL_SIFRE)
        server.send_message(msg)


def haftalik_rapor_olustur_ve_gonder():
    from databricks import sql
    from airflow.sdk import Variable
    import pandas as pd
    from openpyxl import Workbook
    from openpyxl.utils.dataframe import dataframe_to_rows
    import smtplib
    from email.mime.multipart import MIMEMultipart
    from email.mime.base import MIMEBase
    from email.mime.text import MIMEText
    from email import encoders

    DATABRICKS_TOKEN = Variable.get("databricks_token")
    GMAIL_SIFRE = Variable.get("gmail_app_password")

    connection = sql.connect(
        server_hostname="dbc-d003f1d7-ca08.cloud.databricks.com",
        http_path="/sql/1.0/warehouses/e0cdc8d66e7fab12",
        access_token=DATABRICKS_TOKEN, 
    )
    cursor = connection.cursor()

    # Haftalık veri
    cursor.execute("""
        SELECT domain, source, publish_date, article_count
        FROM workspace.default.daily_article_counts
        WHERE publish_date >= date_sub(current_date(), 7)
        ORDER BY publish_date DESC
    """)
    sonuc = cursor.fetchall()
    kolonlar = [desc[0] for desc in cursor.description]
    df = pd.DataFrame(sonuc, columns=kolonlar)

    # YENİ: Tüm zamanların toplamı
    cursor.execute("SELECT SUM(article_count) FROM workspace.default.daily_article_counts")
    toplam_tum_zamanlar = cursor.fetchone()[0]

    cursor.close()
    connection.close()

    # Excel raporu (değişmedi)
    excel_path = "/tmp/haftalik_rapor.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Haftalik Ozet"
    for row in dataframe_to_rows(df, index=False, header=True):
        ws.append(row)
    wb.save(excel_path)

    # Email — bu kısım güncellendi
    gonderen = "umutcanokumus23@gmail.com"
    sifre =  GMAIL_SIFRE
    alici = "umutcanokumus23@gmail.com"

    msg = MIMEMultipart()
    msg["From"] = gonderen
    msg["To"] = alici
    msg["Subject"] = "Haftalık Makale Raporu"
    msg.attach(MIMEText(
        f"Bu hafta (son 7 gün) toplam {df['article_count'].sum()} makale toplandı.\n"
        f"Sistemin başlangıcından bugüne toplam {toplam_tum_zamanlar} makale biriktirildi.\n"
        f"Detaylar ekteki Excel dosyasında.",
        "plain"
    ))

    with open(excel_path, "rb") as f:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(f.read())
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", f"attachment; filename=haftalik_rapor.xlsx")
    msg.attach(part)

    with smtplib.SMTP("smtp.gmail.com", 587) as server:
        server.starttls()
        server.login(gonderen, sifre)
        server.send_message(msg)

    print(f"Rapor gönderildi: haftalık {df['article_count'].sum()}, toplam {toplam_tum_zamanlar}")


with DAG(
    dag_id="weekly_report_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule="@weekly",
    catchup=False,
    default_args={
        "on_failure_callback": hata_bildirimi_gonder,
    },
) as dag:

    weekly_report = PythonOperator(
        task_id="haftalik_rapor",
        python_callable=haftalik_rapor_olustur_ve_gonder,
    )


   
    