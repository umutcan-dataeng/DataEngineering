from airflow.sdk import DAG
from airflow.providers.databricks.operators.databricks import DatabricksRunNowOperator
from airflow.providers.standard.operators.bash import BashOperator
from datetime import datetime

with DAG(
    dag_id="fetch_articles_pipeline",
    start_date=datetime(2026, 1, 1),
    schedule="@daily",
    catchup=False,
) as dag:

    fetch_articles = DatabricksRunNowOperator(
        task_id="fetch_articles",
        databricks_conn_id="databricks_default",
        job_id=998396375289778,
    )

    run_dbt_models = BashOperator(
    task_id="run_dbt_models",
    bash_command=(
        "cd /opt/airflow/dbt_project && "
        "rm -rf target && "
        "dbt --no-partial-parse run --select stg_articles daily_article_counts "
        "--profiles-dir /opt/airflow/dbt_project/dbt_profile"
    ),
)

    fetch_articles >> run_dbt_models