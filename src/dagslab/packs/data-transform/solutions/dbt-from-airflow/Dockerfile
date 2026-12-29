FROM apache/airflow:3.4.1

COPY requirements.txt dbt-requirements.txt /
RUN pip install --no-cache-dir -r /requirements.txt \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.13.txt"

# dbt and Airflow need incompatible versions of some libraries: dbt lives in its own venv
RUN python -m venv /opt/airflow/dbt_venv \
    && /opt/airflow/dbt_venv/bin/pip install --no-cache-dir -r /dbt-requirements.txt
