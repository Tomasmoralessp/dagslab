"""Checks that run something in the stack: scenarios, SQL, Spark, dbt artefacts.

`ctx.compose.on_exec` plays the container: it reads and writes the project folder as the
learner's code would through a bind mount.
"""

import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from dagslab.checks import library as lib
from dagslab.checks.engine import run_check
from dagslab.models import Check
from dagslab.runner import Proc

FAILED = Proc(1, "", "Traceback\nValueError: boom")
SILENT = Proc(0, "", "")
OK_RUN = Proc(0, "DagRun Finished: dag_id=d, run_id=r, state=success, x=1", "")


def snapshot(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(folder)): p.read_text() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def scenario(ctx):
    """The learner's own input, a hidden variant and what must come out of it."""
    (ctx.workdir / "in").mkdir()
    (ctx.workdir / "in" / "a.csv").write_text("mine\n")
    (ctx.fixtures / "variant.csv").write_text("hidden\n")
    (ctx.fixtures / "want.csv").write_text("HIDDEN\n")
    return ctx


def upper(ctx, answer=SILENT, mode="w"):
    """A container command that writes in/a.csv in upper case to out/a.csv."""
    def run(service, args):
        out = ctx.workdir / "out" / "a.csv"
        out.parent.mkdir(exist_ok=True)
        with out.open(mode) as f:
            f.write((ctx.workdir / "in" / "a.csv").read_text().upper())
        return answer
    return run


KATA = {"command": "python job.py", "service": "lab", "expect": {"out/a.csv": "want.csv"},
        "input": {"variant.csv": "in/a.csv"}}
SCENARIO = {"dag_id": "d", "dates": ["2026-12-01"], "expect": {"out/a.csv": "want.csv"},
            "input": {"variant.csv": "in/a.csv"}}


# -- command_output --------------------------------------------------------------------

def test_command_output_runs_on_the_variant_and_restores_the_input(scenario):
    scenario.compose.on_exec = upper(scenario)
    ok, detail = lib.command_output(scenario, **KATA)
    assert ok, detail
    assert scenario.compose.calls == [("lab", ("bash", "-c", "python job.py"))]
    # outputs stay for the learner to look at, their input is back, no backups are left
    assert snapshot(scenario.workdir) == {"in/a.csv": "mine\n", "out/a.csv": "HIDDEN\n"}


def test_command_output_restores_inputs_when_the_command_fails(scenario):
    scenario.compose.on_exec = lambda service, args: FAILED
    ok, detail = lib.command_output(scenario, **KATA)
    assert not ok and "boom" in detail
    assert snapshot(scenario.workdir) == {"in/a.csv": "mine\n"}


def test_command_output_restores_inputs_when_a_fixture_is_missing(scenario):
    inputs = {"variant.csv": "in/a.csv", "nope.csv": "in/b.csv"}
    with pytest.raises(FileNotFoundError):
        lib.command_output(scenario, **{**KATA, "input": inputs})
    assert snapshot(scenario.workdir) == {"in/a.csv": "mine\n"}


def test_command_output_removes_inputs_the_learner_did_not_have(scenario):
    scenario.compose.on_exec = upper(scenario)
    params = {**KATA, "input": {"variant.csv": "in/a.csv", "want.csv": "new/dir/b.csv"}}
    assert lib.command_output(scenario, **params)[0]
    assert not (scenario.workdir / "new/dir/b.csv").exists()


def test_command_output_shows_a_diff(scenario):
    (scenario.fixtures / "want.csv").write_text("OTHER\n")
    scenario.compose.on_exec = upper(scenario)
    ok, detail = lib.command_output(scenario, **KATA)
    assert not ok and "-OTHER" in detail and "+HIDDEN" in detail


def test_command_output_detects_output_that_is_not_idempotent(scenario):
    scenario.compose.on_exec = upper(scenario, mode="a")
    assert lib.command_output(scenario, **KATA, clean=["out"])[0]  # one run looks fine
    ok, detail = lib.command_output(scenario, **KATA, clean=["out"], twice=True)
    assert not ok and "idempotente" in detail


def test_command_output_cleans_before_running(scenario):
    (scenario.workdir / "out").mkdir()
    (scenario.workdir / "out/a.csv").write_text("HIDDEN\n")  # stale but correct
    ok, detail = lib.command_output(scenario, **KATA, clean=["out"])
    assert not ok and "no existe out/a.csv" in detail


def test_clean_accepts_a_pattern_that_matches_a_folder_and_its_content(scenario):
    (scenario.workdir / "out").mkdir()
    (scenario.workdir / "out/old.csv").write_text("x\n")
    scenario.compose.on_exec = upper(scenario)
    assert lib.command_output(scenario, **KATA, clean=["ou*", "out/*"])[0]
    (scenario.workdir / "out/dt=1").mkdir()
    (scenario.workdir / "out/dt=1/old.csv").write_text("x\n")
    assert lib.command_output(scenario, **KATA, clean=["out/**/*"])[0]


@pytest.mark.xfail(strict=True, reason="bug: if the previous check was killed, the backup with "
                                       "the learner's file is overwritten with the fixture")
def test_a_backup_left_by_a_killed_check_is_not_lost(scenario):
    (scenario.workdir / "in/a.csv").write_text("hidden\n")
    (scenario.workdir / "in/a.csv.dagslab-bak").write_text("mine\n")
    scenario.compose.on_exec = upper(scenario)
    assert lib.command_output(scenario, **KATA)[0]
    assert (scenario.workdir / "in/a.csv").read_text() == "mine\n"


@pytest.mark.xfail(strict=True, reason="bug: UnicodeDecodeError ends as an internal error that "
                                       "does not say which file is wrong")
def test_output_in_another_encoding_is_explained(scenario):
    def latin1(service, args):
        (scenario.workdir / "out").mkdir()
        (scenario.workdir / "out/a.csv").write_bytes("ESPAÑA\n".encode("latin-1"))
        return Proc(0, "", "")
    scenario.compose.on_exec = latin1
    r = run_check(scenario, Check(type="command_output", **KATA))
    assert r.ok is False and "out/a.csv" in r.detail and "error interno" not in r.detail


# -- dag_test, dag_output --------------------------------------------------------------

@pytest.mark.parametrize("proc,state", [
    (OK_RUN, "success"),
    (Proc(0, "DagRun Finished: dag_id=d, state=failed, x", ""), "failed"),
    (FAILED, "failed"),
    (Proc(0, "nothing useful", ""), "unknown"),
])
def test_dag_test_reads_the_final_state(ctx, proc, state):
    ctx.compose.on_exec = lambda service, args: proc
    ok, detail = lib.dag_test_check(ctx, "d", "2026-12-01")
    assert ok is (state == "success") and state in detail
    service, args = ctx.compose.calls[0]
    assert (service, args) == ("airflow-scheduler", ("airflow", "dags", "test", "d", "2026-12-01"))


def test_dag_output_cleans_and_restores(scenario):
    scenario.compose.on_exec = upper(scenario, OK_RUN)
    ok, detail = lib.dag_output(scenario, **SCENARIO, clean=["out"], twice=True)
    assert ok, detail
    assert len(scenario.compose.calls) == 2
    assert snapshot(scenario.workdir) == {"in/a.csv": "mine\n"}


@pytest.mark.parametrize("mode,extra,said", [
    ("a", {"twice": True}, "idempotente"),
    ("w", {"absent": ["out/*.csv"]}, "no debería existir"),
    ("w", {"log_contains": "deferred"}, "deferred"),
    ("w", {"log_contains": "deferred", "log_explain": "usa defer()"}, "usa defer()"),
    ("w", {"expect": {"out/b.csv": "want.csv"}}, "no existe out/b.csv"),
])
def test_dag_output_failures(scenario, mode, extra, said):
    scenario.compose.on_exec = upper(scenario, OK_RUN, mode)
    ok, detail = lib.dag_output(scenario, **{**SCENARIO, "clean": ["out"], **extra})
    assert not ok and said in detail
    assert snapshot(scenario.workdir) == {"in/a.csv": "mine\n"}


def test_dag_output_stops_at_the_first_failed_date(scenario):
    scenario.compose.on_exec = lambda service, args: FAILED
    ok, detail = lib.dag_output(scenario, **{**SCENARIO, "dates": ["2026-12-01", "2026-12-02"]})
    assert not ok and "2026-12-01" in detail and "ValueError: boom" in detail
    assert len(scenario.compose.calls) == 1
    assert snapshot(scenario.workdir) == {"in/a.csv": "mine\n"}


def test_dag_output_files_that_arrive_while_the_run_waits(scenario):
    marker = scenario.workdir / "landing" / "_SUCCESS"
    marker.parent.mkdir()
    marker.write_text("from an earlier try")
    seen = []

    def sensor(service, args):
        seen.append(marker.exists())
        for _ in range(200):
            if marker.exists():
                return OK_RUN
            lib.time.sleep(0.005)
        return FAILED

    scenario.compose.on_exec = sensor
    ok, detail = lib.dag_output(scenario, "d", ["2026-12-01"], arrive_after=0.02,
                                arrive_later={"want.csv": "landing/_SUCCESS"})
    assert ok, detail
    assert seen == [False]  # it was not there when the run started
    assert not marker.exists()


# -- scheduler -------------------------------------------------------------------------

@pytest.fixture
def scheduler(ctx, monkeypatch):
    """Airflow whose `list-runs` answers are `ctx.answers`, one per call."""
    monkeypatch.setattr(lib.time, "sleep", lambda s: None)
    ctx.answers = []

    def airflow(service, args):
        if "trigger" in args:
            return Proc(0, 'log [x]\n[{"dag_run_id": "manual__1"}]', "")
        if "list-runs" in args:
            runs = ctx.answers.pop(0) if len(ctx.answers) > 1 else ctx.answers[0]
            return Proc(0, json.dumps(runs), "")
        return Proc(0, "", "")

    ctx.compose.on_exec = airflow
    return ctx


def _run(run_id, state, **extra):
    return {"run_id": run_id, "state": state, **extra}


@pytest.mark.parametrize("final", ["success", "failed"])
def test_dag_scheduled_run_waits_for_its_own_run(scheduler, final):
    other = _run("scheduled__0", "success")
    scheduler.answers = [[other], [other, _run("manual__1", "running")],
                         [other, _run("manual__1", final)]]
    ok, detail = lib.dag_scheduled_run(scheduler, "d", unpause_also=["consumer"])
    assert ok is (final == "success") and final in detail
    unpaused = [a[-1] for _, a in scheduler.compose.calls if "unpause" in a]
    assert unpaused == ["consumer", "d"]


def test_dag_scheduled_run_times_out(scheduler):
    ok, detail = lib.dag_scheduled_run(scheduler, "d", timeout=0)
    assert not ok and "queued" in detail


@pytest.mark.parametrize("runs,good,said", [
    ([], False, "no hay runs de backfill"),
    ([_run("manual__1", "success", run_after="2026-12-01")], False, "no hay runs de backfill"),
    ([_run("backfill__1", "success", run_after="2026-11-01")], False, "ninguno entre"),
    ([_run("backfill__1", "success", run_after="2026-12-01T00:00")], True, ""),
    ([_run("backfill__1", "success", run_after="2027-01-01", logical_date="2026-12-01")], True, ""),
    ([_run("backfill__1", "success", run_after="2026-12-01"),
      _run("backfill__2", "failed", run_after="2026-12-02")], False, "backfill__2: failed"),
])
def test_backfill_done(scheduler, runs, good, said):
    scheduler.answers = [runs]
    ok, detail = lib.backfill_done(scheduler, "d", "2026-12-01", "2026-12-07")
    assert ok is good and said in detail


def test_asset_triggered(scheduler):
    scheduler.answers = [[_run("manual__1", "success")], [_run("asset_triggered__1", "running")],
                         [_run("asset_triggered__1", "success")]]
    assert lib.asset_triggered(scheduler, "d")[0]
    scheduler.answers = [[_run("asset_triggered__1", "failed")]]
    assert not lib.asset_triggered(scheduler, "d")[0]
    ok, detail = lib.asset_triggered(scheduler, "d", timeout=0)
    assert not ok and "outlets" in detail


def test_dag_recent_success(scheduler):
    now = dt.datetime.now(dt.UTC)
    old = (now - dt.timedelta(hours=30)).isoformat()
    scheduler.answers = [[_run("a", "failed", end_date=now.isoformat()),
                          _run("b", "success", end_date=old), _run("c", "success", end_date=None)]]
    assert not lib.dag_recent_success(scheduler, "d")[0]
    assert lib.dag_recent_success(scheduler, "d", within_hours=48)[0]


# -- tests_catch -----------------------------------------------------------------------

@pytest.fixture
def suite(ctx):
    (ctx.workdir / "hooks.py").write_text("good")
    (ctx.fixtures / "broken.py").write_text("broken")
    return ctx


def test_tests_catch(suite):
    seen = []

    def pytest_run(code):
        def run(service, args):
            seen.append(snapshot(suite.workdir))
            return Proc(code, "", "")
        return run

    params = {"label": "x", "swap": {"broken.py": "hooks.py"}, "command": "pytest"}
    suite.compose.on_exec = pytest_run(1)
    assert lib.tests_catch(suite, **params)[0]
    assert seen[0]["hooks.py"] == "broken"
    suite.compose.on_exec = pytest_run(0)
    ok, detail = lib.tests_catch(suite, **params)
    assert not ok and "añade un test" in detail
    # a file that the learner does not have is removed afterwards
    assert not lib.tests_catch(suite, **{**params, "swap": {"broken.py": "new.py"}})[0]
    assert snapshot(suite.workdir) == {"hooks.py": "good"}


@pytest.mark.xfail(strict=True, reason="bug: any non-zero exit counts as a caught bug, also "
                                       "'command not found' and 'no tests collected'")
@pytest.mark.parametrize("code", [127, 5])
def test_tests_catch_needs_tests_that_really_ran(suite, code):
    suite.compose.on_exec = lambda service, args: Proc(code, "", "")
    assert not lib.tests_catch(suite, "x", {"broken.py": "hooks.py"}, "pytest")[0]


# -- SQL -------------------------------------------------------------------------------

def test_sql_assert(ctx):
    ctx.compose.on_exec = lambda service, args: Proc(0, "t\n", "")
    assert lib.sql_assert(ctx, "db", "select true", user="u", db="d")[0]
    assert ctx.compose.calls == [("db", ("psql", "-U", "u", "-d", "d", "-tAc", "select true"))]
    ok, detail = lib.sql_assert(ctx, "db", "select 1", expect="2")
    assert not ok and "'t'" in detail and "'2'" in detail
    assert lib.sql_assert(ctx, "db", "select 1", expect="2", explain="hay duplicados")[1] \
        == "hay duplicados"
    ctx.compose.on_exec = lambda service, args: Proc(1, "", 'relation "x" does not exist')
    ok, detail = lib.sql_assert(ctx, "db", "select 1", explain="hay duplicados")
    assert not ok and "does not exist" in detail
    assert "oracle" in lib.sql_assert(ctx, "db", "select 1", engine="oracle")[1]


def test_duckdb_assert_runs_in_the_service_asked_for(ctx):
    ctx.compose.on_exec = lambda service, args: Proc(0, "a warning\nTrue\n", "")
    assert lib.duckdb_assert(ctx, "select true", database="/data/w.duckdb", service="dbt")[0]
    service, args = ctx.compose.calls[0]
    assert service == "dbt" and args[:2] == ("python", "-c")
    assert args[3:] == ("/data/w.duckdb", "select true")
    compile(args[2], "duckdb_assert", "exec")
    lib.duckdb_assert(ctx, "select true")
    assert ctx.compose.calls[1][0] == "airflow-scheduler"


@pytest.mark.parametrize("proc,said", [
    (Proc(0, "False\n", ""), "'False'"), (Proc(0, "", ""), "''"),
    (Proc(1, "", "Catalog Error: no such table"), "Catalog Error")])
def test_duckdb_assert_failures(ctx, proc, said):
    ctx.compose.on_exec = lambda service, args: proc
    ok, detail = lib.duckdb_assert(ctx, "select false")
    assert not ok and said in detail


# -- Spark and Delta -------------------------------------------------------------------

def spark_says(ctx, rows, noise="WARN NativeCodeLoader\n"):
    ctx.compose.on_exec = lambda service, args: Proc(
        0, f"{noise}<<<DAGSLAB_ROWS{json.dumps(rows)}\n", "")


@pytest.mark.parametrize("rows,expect,good", [
    ([{"ok": True}], "true", True), ([{"ok": False}], "true", False), ([{"n": 3}], "3", True),
    ([{"x": None}], "None", True), ([], "true", False)])
def test_spark_assert(ctx, rows, expect, good):
    spark_says(ctx, rows)
    ok, detail = lib.spark_assert(ctx, "select 1", expect=expect, service="spark", python="py3")
    assert ok is good
    service, args = ctx.compose.calls[0]
    assert service == "spark" and args[0] == "py3" and args[-1] == "select 1"
    if not good:
        assert repr(expect) in detail
        assert lib.spark_assert(ctx, "select 1", expect=expect, explain="usa MERGE")[1] == "usa MERGE"


def test_spark_query_that_fails(ctx):
    ctx.compose.on_exec = lambda service, args: Proc(1, "", "[PATH_NOT_FOUND] /data/silver")
    r = run_check(ctx, Check(type="spark_assert", query="select 1"))
    assert r.ok is False and "PATH_NOT_FOUND" in r.detail


STUB_PYSPARK = """
import datetime, decimal
class Row(dict):
    asDict = dict.copy
class SparkSession:
    class builder:
        getOrCreate = staticmethod(lambda: SparkSession())
    def sql(self, query):
        self.query = query
        return self
    def collect(self):
        print("a line printed by Spark")
        return [Row(q=self.query, d=datetime.date(2026, 12, 1), n=decimal.Decimal("1.50"))]
"""


def test_the_code_sent_to_spark_prints_rows_as_json(ctx, tmp_path):
    (tmp_path / "stub" / "pyspark").mkdir(parents=True)
    (tmp_path / "stub" / "pyspark" / "__init__.py").touch()
    (tmp_path / "stub" / "pyspark" / "sql.py").write_text(STUB_PYSPARK)

    def python(service, args):
        p = subprocess.run([sys.executable, *args[1:]], capture_output=True, text=True,
                           cwd=tmp_path / "stub", env={"PYTHONPATH": str(tmp_path / "stub")})
        return Proc(p.returncode, p.stdout, p.stderr)

    ctx.compose.on_exec = python
    query = "select 'ñ' from delta.`/data/x`"
    assert lib._spark_rows(ctx, query, None, "python") == [
        {"q": query, "d": "2026-12-01", "n": "1.50"}]


HISTORY = [{"version": 2, "operation": "MERGE"}, {"version": 1, "operation": "WRITE"},
           {"version": 0, "operation": "CREATE TABLE"}]


def test_delta_history(ctx):
    spark_says(ctx, HISTORY)
    ok, detail = lib.delta_history(ctx, "delta.`/t`", operations=["MERGE"],
                                   forbidden=["DELETE"], min_versions=3)
    assert ok, detail
    assert ctx.compose.calls[0][1][-1] == "describe history delta.`/t`"


@pytest.mark.parametrize("params,said", [
    ({"operations": ["OPTIMIZE"]}, "falta una operación OPTIMIZE"),
    ({"forbidden": ["WRITE"]}, "no debería haber WRITE"),
    ({"min_versions": 4}, "3 versiones"),
    ({"min_versions": 4, "explain": "usa MERGE"}, "usa MERGE"),
])
def test_delta_history_failures(ctx, params, said):
    spark_says(ctx, HISTORY)
    ok, detail = lib.delta_history(ctx, "t", **params)
    assert not ok and said in detail
    assert "historial: CREATE TABLE, WRITE, MERGE" in detail  # oldest first


# -- dbt -------------------------------------------------------------------------------

@pytest.fixture
def dbt(ctx):
    """Artefacts written by dbt 1.12.8 with dbt-duckdb, trimmed to the keys that matter."""
    shutil.copytree(Path(__file__).parent / "data" / "dbt", ctx.workdir / "dbt")
    return ctx


def test_dbt_results(dbt):
    nodes = ["fct_orders", "customers_snapshot", "raw_orders", "customer_totals"]
    ok, detail = lib.dbt_results(dbt, nodes=nodes, min_tests=5)  # four data tests, one unit test
    assert ok, detail
    ok, detail = lib.dbt_results(dbt, nodes=["nope"], min_tests=6)
    assert not ok and "no se ha ejecutado nope" in detail and "5 tests" in detail


def test_dbt_results_of_a_failed_build(dbt):
    target = dbt.workdir / "dbt/target"
    (target / "run_results_failed.json").replace(target / "run_results.json")
    ok, detail = lib.dbt_results(dbt)
    assert not ok
    assert "unique_fct_orders_order_id" in detail and "Got 1 result" in detail
    assert "model.shop.totals_report: skipped" in detail


@pytest.mark.xfail(strict=True, reason="bug: a unit test of a model counts as the model being run")
def test_dbt_results_model_with_only_its_unit_test_run(dbt):
    path = dbt.workdir / "dbt/target/run_results.json"
    doc = json.loads(path.read_text())
    doc["results"] = [r for r in doc["results"] if r["unique_id"].startswith("unit_test.")]
    path.write_text(json.dumps(doc))
    assert not lib.dbt_results(dbt, nodes=["dim_customers"])[0]


def test_dbt_checks_without_artefacts(ctx):
    for ok, detail in (lib.dbt_results(ctx), lib.dbt_model(ctx, "x", project="transform")):
        assert not ok and "dbt build" in detail


@pytest.mark.parametrize("params", [
    {"model": "fct_orders", "materialized": "incremental", "contract": False,
     "tests": ["unique", "relationships"], "depends_on": ["stg_orders"]},
    {"model": "dim_customers", "materialized": "table", "contract": True,
     "tests": ["unique", "not_null"]},
    {"model": "stg_orders", "materialized": "view", "depends_on": ["raw_orders"]},
    {"model": "customers_snapshot", "materialized": "snapshot", "depends_on": ["dim_customers"]},
])
def test_dbt_model(dbt, params):
    ok, detail = lib.dbt_model(dbt, **params)
    assert ok, detail


@pytest.mark.parametrize("params,said", [
    ({"model": "nope"}, "nope"),
    ({"model": "raw_orders"}, "raw_orders"),  # a seed is not a model
    ({"model": "fct_orders", "materialized": "table"}, "incremental"),
    ({"model": "fct_orders", "contract": True}, "contract.enforced es False"),
    ({"model": "fct_orders", "tests": ["not_null"]}, "falta un test not_null"),
    ({"model": "fct_orders", "depends_on": ["raw_orders"]}, "no depende de raw_orders"),
])
def test_dbt_model_failures(dbt, params, said):
    ok, detail = lib.dbt_model(dbt, **params)
    assert not ok and said in detail


@pytest.mark.xfail(strict=True, reason="bug: a relationships test counts for the model it points "
                                       "to; the manifest says the right one in attached_node")
def test_dbt_model_does_not_borrow_the_tests_of_its_children(dbt):
    assert not lib.dbt_model(dbt, "dim_customers", tests=["relationships"])[0]


@pytest.mark.xfail(strict=True, reason="bug: the last part of model.shop.customer_totals.v2 is "
                                       "the version, not the name")
def test_dbt_model_depends_on_a_versioned_model(dbt):
    assert lib.dbt_model(dbt, "totals_report", depends_on=["customer_totals"])[0]


# -- the rest --------------------------------------------------------------------------

def test_command_ok(ctx):
    (ctx.workdir / "x").touch()
    assert lib.command_ok(ctx, "test -f x")[0]  # on the host, in the project folder
    assert not lib.command_ok(ctx, ["test", "-f", "y"])[0]
    assert ctx.compose.calls == []
    ctx.compose.on_exec = lambda service, args: FAILED
    ok, detail = lib.command_ok(ctx, "pytest", service="lab")
    assert not ok and "boom" in detail
    assert ctx.compose.calls == [("lab", ("bash", "-c", "pytest"))]


def test_http_checks(ctx):
    url = 'data:application/json,{"scheduler":{"status":"healthy"}}'
    assert lib.http_json(ctx, url, {"scheduler.status": "healthy"})[0]
    ok, detail = lib.http_json(ctx, url, {"scheduler.status.x": 1, "triggerer.status": "healthy"})
    assert not ok and "triggerer.status = None" in detail
    assert lib.http_ok(ctx, url, contains="healthy")[0]
    assert not lib.http_ok(ctx, url, contains="nope")[0]
    assert "no responde" in lib.http_ok(ctx, "data:broken")[1]


def test_file_equals_ignores_line_endings_and_glob_count(ctx):
    (ctx.workdir / "a.csv").write_bytes(b"x,1 \r\ny,2\r\n\r\n")
    (ctx.fixtures / "want.csv").write_text("x,1\ny,2\n")
    assert lib.file_equals(ctx, "a.csv", "want.csv")[0]
    (ctx.fixtures / "want.csv").write_text("y,2\nx,1\n")
    assert not lib.file_equals(ctx, "a.csv", "want.csv")[0]
    assert lib.glob_count(ctx, "*.csv", 1)[0]
    assert "hay 1 ficheros" in lib.glob_count(ctx, "*.csv", 2)[1]
