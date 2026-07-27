from airflow.sdk import DAG
from airflow.providers.databricks.operators.databricks import DatabricksRunNowOperator
from datetime import datetime

with DAG(
    dag_id="databricks_delivery_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule=None,
    catchup=False,
) as dag:

    trigger_databricks_job = DatabricksRunNowOperator(
        task_id="run_delivery_analysis",
        databricks_conn_id="databricks_default",
        job_id=485247706331725,
    )