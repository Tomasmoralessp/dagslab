import pytest
from airflow.dag_processing.dagbag import DagBag


@pytest.fixture(scope="session")
def dagbag():
    return DagBag("/opt/airflow/dags")


def test_no_import_errors(dagbag):
    assert dagbag.import_errors == {}


def test_nothing_is_published_before_the_tests(dagbag):
    dag = dagbag.dags["billing_warehouse"]
    assert dag.get_task("publish").upstream_task_ids == {"dbt_build"}
    assert dag.max_active_runs == 1
