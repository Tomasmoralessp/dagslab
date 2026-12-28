"""Checks that only read the project: files, the resolved compose file, containers, DAGs."""

import json

import pytest

from dagslab.checks import library as lib
from dagslab.checks.engine import run_check
from dagslab.models import Check
from dagslab.runner import Proc

AIRFLOW = ["scheduler", "api"]


# -- files -----------------------------------------------------------------------------

def test_dockerfile_from(ctx):
    (ctx.workdir / "Dockerfile").write_text("# base\nfrom apache/airflow:3.4.1\n")
    assert lib.dockerfile_from(ctx, "apache/airflow:3.4.1")[0]
    ok, detail = lib.dockerfile_from(ctx, "apache/airflow:3.5.0")
    assert not ok and "3.4.1" in detail


@pytest.mark.xfail(strict=True, reason="bug: the regex takes --platform=... as the image name")
def test_dockerfile_from_with_platform(ctx):
    (ctx.workdir / "Dockerfile").write_text(
        "FROM --platform=linux/arm64 apache/airflow:3.4.1\n")
    assert lib.dockerfile_from(ctx, "apache/airflow:3.4.1")[0]


@pytest.mark.parametrize("fn,params", [
    (lib.file_matches, {"pattern": "x"}), (lib.file_not_matches, {"pattern": "x"}),
    (lib.yaml_valid, {}), (lib.env_keys, {"keys": ["A"]}), (lib.requirements_pinned, {}),
    (lib.dockerfile_from, {"image": "x"})])
def test_a_missing_file_is_a_failure_that_names_it(ctx, fn, params):
    ok, detail = fn(ctx, path="nope.txt", **params)
    assert not ok and "nope.txt" in detail


def test_yaml_valid(ctx):
    (ctx.workdir / "c.yaml").write_text("a: [1\n")
    assert not lib.yaml_valid(ctx, "c.yaml")[0]
    (ctx.workdir / "c.yaml").write_text("a: [1]\n")
    assert lib.yaml_valid(ctx, "c.yaml")[0]


# -- compose file ----------------------------------------------------------------------

@pytest.fixture
def stack(ctx):
    base = {"build": {"context": "."}, "environment": {"EXECUTOR": "Local", "KEY": "s3cret"},
            "volumes": [{"type": "bind", "target": "/opt/airflow/dags"}],
            "healthcheck": {"test": ["CMD", "true"]},
            "depends_on": {"db": {"condition": "service_healthy"}}}
    ctx.compose.services = {
        "db": {"image": "postgres:17"},
        "scheduler": {**base, "command": ["airflow", "scheduler"]},
        "api": {**base, "command": "airflow api-server",
                "ports": [{"target": 8080, "published": "8080"}]},
    }
    return ctx


def test_compose_checks_accept_a_good_stack(stack):
    (stack.workdir / "docker-compose.yaml").write_text("services: {}\n")
    for ok, detail in [
        lib.compose_valid(stack),
        lib.compose_services(stack, ["db", *AIRFLOW]),
        lib.compose_commands(stack, {"scheduler": "scheduler", "api": "api-server"}),
        lib.compose_env(stack, "EXECUTOR", "Local", AIRFLOW),
        lib.compose_env_set(stack, ["KEY"], AIRFLOW),
        lib.compose_volume(stack, "/opt/airflow/dags", AIRFLOW),
        lib.compose_port(stack, "api", 8080),
        lib.compose_build(stack, AIRFLOW),
        lib.compose_healthchecks(stack, AIRFLOW),
        lib.compose_depends(stack, "api", "db", "service_healthy"),
    ]:
        assert ok, detail


@pytest.mark.parametrize("fn,params,said", [
    (lib.compose_services, {"services": ["db", "triggerer"]}, "triggerer"),
    (lib.compose_commands, {"commands": {"scheduler": "triggerer"}}, "airflow scheduler"),
    (lib.compose_commands, {"commands": {"nope": "triggerer"}}, "nope"),
    (lib.compose_env, {"key": "EXECUTOR", "value": "Celery", "services": AIRFLOW}, "Local"),
    (lib.compose_env, {"key": "EXECUTOR", "value": "Local", "services": ["nope"]}, "nope"),
    (lib.compose_env_set, {"keys": ["OTHER"], "services": AIRFLOW}, "OTHER"),
    (lib.compose_volume, {"target": "/data", "services": AIRFLOW}, "/data"),
    (lib.compose_port, {"service": "api", "published": 9090}, "8080"),
    (lib.compose_port, {"service": "scheduler", "published": 8080}, "ningún puerto"),
    (lib.compose_port, {"service": "nope", "published": 8080}, "nope"),
    (lib.compose_build, {"services": ["db"]}, "db"),
    (lib.compose_healthchecks, {"services": ["db"]}, "db"),
    (lib.compose_depends, {"service": "api", "needs": "db", "condition": "service_started"},
     "service_healthy"),
    (lib.compose_depends, {"service": "db", "needs": "api", "condition": "service_started"},
     "None"),
    (lib.compose_depends, {"service": "nope", "needs": "db", "condition": "x"}, "nope"),
])
def test_compose_checks_say_what_is_wrong(stack, fn, params, said):
    ok, detail = fn(stack, **params)
    assert not ok and said in detail


@pytest.mark.xfail(strict=True, reason="bug: services that do not exist are skipped, so it passes")
@pytest.mark.parametrize("fn,params", [
    (lib.compose_env_set, {"keys": ["KEY"]}), (lib.compose_volume, {"target": "/data"}),
    (lib.compose_build, {}), (lib.compose_healthchecks, {})])
def test_compose_checks_notice_a_missing_service(stack, fn, params):
    ok, detail = fn(stack, services=["nope"], **params)
    assert not ok and "nope" in detail


def test_compose_valid(ctx):
    assert "no existe" in lib.compose_valid(ctx)[1]
    (ctx.workdir / "docker-compose.yaml").write_text("services: [\n")
    ctx.compose.config_error = "yaml: line 1: did not find expected node content"
    ok, detail = lib.compose_valid(ctx)
    assert not ok and "line 1" in detail


# -- containers ------------------------------------------------------------------------

def test_services_healthy(ctx):
    ok, detail = lib.services_healthy(ctx, ["db"])
    assert not ok and "docker compose up" in detail
    ctx.compose.containers = [
        {"Service": "db", "State": "running", "Health": "healthy"},
        {"Service": "plain", "State": "running", "Health": ""},
        {"Service": "slow", "State": "running", "Health": "starting"},
        {"Service": "dead", "State": "exited", "Health": "", "ExitCode": 1}]
    assert lib.services_healthy(ctx, ["db", "plain"])[0]
    ok, detail = lib.services_healthy(ctx, ["db", "slow", "dead", "nope"])
    assert not ok
    assert detail.splitlines() == [
        "slow: starting", "dead: exited (mira `docker compose logs dead`)", "nope: no está creado"]


@pytest.mark.parametrize("container,good", [
    ({"State": "exited", "ExitCode": 0}, True), ({"State": "exited", "ExitCode": 1}, False),
    ({"State": "running", "ExitCode": 0}, False)])
def test_service_completed(ctx, container, good):
    ctx.compose.containers = [{"Service": "init", **container}]
    assert lib.service_completed(ctx, "init")[0] is good
    assert not lib.service_completed(ctx, "nope")[0]


# -- DAG structure ---------------------------------------------------------------------

def _task(**over):
    return {"class": "_PythonDecoratedOperator", "taskflow": True, "trigger_rule": "all_success",
            "downstream": [], "retries": 2, "mapped": False, "outlets": [],
            "mro": ["_PythonDecoratedOperator", "BaseOperator"], **over}


@pytest.fixture
def dag(ctx):
    doc = {"import_errors": {}, "dags": {"sales": {
        "timetable": "CronDataIntervalTimetable", "catchup": False, "tags": ["core"],
        "tasks": {
            "extract": _task(downstream=["load"], mapped=True),
            "load": _task(downstream=["notify"], outlets=["s3://b/a", "s3://b/b"]),
            "notify": _task(**{"class": "BashOperator", "taskflow": False, "retries": 0,
                               "mro": ["BashOperator", "BaseOperator"],
                               "trigger_rule": "all_done"}),
        }}}}
    noise = "[2026-12-01] {dagbag.py} INFO - filling\n"
    ctx.compose.on_exec = lambda service, args: Proc(
        0, f"{noise}<<<DAGSLAB_JSON\n{json.dumps(doc)}\nDAGSLAB_JSON>>>\n", "")
    ctx.doc = doc
    return ctx


def test_dag_structure_accepts_the_right_shape(dag):
    ok, detail = lib.dag_structure(
        dag, "sales", tasks=["load", "extract", "notify"], min_tasks=3,
        edges=[["extract", "load"], ["load", "notify"]], catchup=False, tags=["core"],
        timetable="CronDataIntervalTimetable", mapped=["extract"], retries_at_least=0,
        bases={"notify": "BaseOperator"}, trigger_rules={"notify": "all_done"},
        outlets={"load": ["s3://b/b", "s3://b/a"], "notify": []})
    assert ok, detail


@pytest.mark.parametrize("params,said", [
    ({"tasks": ["extract"]}, "se esperaban ['extract']"),
    ({"min_tasks": 4}, "al menos 4"),
    ({"edges": [["load", "extract"]]}, "load >> extract"),
    ({"edges": [["nope", "load"]]}, "nope >> load"),
    ({"taskflow": True}, "notify"),
    ({"timetable": "NullTimetable"}, "CronDataIntervalTimetable"),
    ({"catchup": True}, "catchup=False"),
    ({"tags": ["finance"]}, "finance"),
    ({"retries_at_least": 1}, "notify"),
    ({"bases": {"notify": "BaseSensorOperator"}}, "BashOperator"),
    ({"bases": {"nope": "BaseOperator"}}, "nope"),
    ({"mapped": ["load"]}, "load no es una tarea mapeada"),
    ({"mapped": ["nope"]}, "nope"),
    ({"trigger_rules": {"load": "all_done"}}, "all_success"),
    ({"outlets": {"load": ["s3://b/a"]}}, "s3://b/b"),
    ({"outlets": {"extract": ["s3://b/a"]}}, "nada"),
])
def test_dag_structure_says_what_is_wrong(dag, params, said):
    ok, detail = lib.dag_structure(dag, "sales", **params)
    assert not ok and said in detail


@pytest.mark.xfail(strict=True, reason="bug: trigger_rules ignores a task that does not exist")
def test_dag_structure_trigger_rule_of_a_missing_task(dag):
    ok, detail = lib.dag_structure(dag, "sales", trigger_rules={"nope": "all_done"})
    assert not ok and "nope" in detail


def test_the_dagbag_is_inspected_once(dag):
    assert lib.dag_exists(dag, "sales")[0]
    ok, detail = lib.dag_exists(dag, "nope")
    assert not ok and "sales" in detail
    assert not lib.dag_structure(dag, "nope")[0]
    assert lib.dag_no_import_errors(dag)[0]
    assert len(dag.compose.calls) == 1


def test_import_errors_are_shown(dag):
    dag.doc["import_errors"]["/opt/airflow/dags/x.py"] = "NameError: name 'dag' is not defined"
    ok, detail = lib.dag_no_import_errors(dag)
    assert not ok and "x.py" in detail and "NameError" in detail


# -- engine ----------------------------------------------------------------------------

@pytest.mark.parametrize("check,said", [
    ({"type": "no_such_check"}, "desconocido"),
    ({"type": "file_exists", "file": "x"}, "check mal definido"),
    ({"type": "dag_exists", "dag_id": "x"}, "Docker: no pude inspeccionar"),
])
def test_run_check_turns_exceptions_into_failures(ctx, check, said):
    r = run_check(ctx, Check(**check))
    assert r.ok is False and said in r.detail
