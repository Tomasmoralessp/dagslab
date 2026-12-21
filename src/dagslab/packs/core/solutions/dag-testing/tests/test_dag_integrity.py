import pytest
from airflow.dag_processing.dagbag import DagBag


@pytest.fixture(scope="session")
def dagbag():
    return DagBag("/opt/airflow/dags")


def test_no_import_errors(dagbag):
    assert dagbag.import_errors == {}


def test_every_dag_is_tagged(dagbag):
    untagged = [d for d, dag in dagbag.dags.items() if "dagslab" not in (dag.tags or [])]
    assert untagged == []


def test_shop_orders_shape(dagbag):
    dag = dagbag.dags["shop_orders"]
    assert [t.task_id for t in dag.tasks] == ["export_orders"]
    assert dag.tasks[0].retries >= 2
