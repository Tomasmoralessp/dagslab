"""A DAG file that fails to import."""
from airflow.sdk import dag

import not_a_real_module  # noqa: F401
