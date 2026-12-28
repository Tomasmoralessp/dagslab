"""`dagslab validate` without Docker: what it copies, writes, runs and in which order."""

import fcntl
import io
import os
import threading
from pathlib import Path

import pytest
import yaml
from rich.console import Console

from dagslab import validation
from dagslab.checks.engine import CheckResult, Report, StepResult
from dagslab.loader import Pack, find, id_conflicts, load_pack
from dagslab.runner import Proc

OK = Proc(0, "", "")


def write(root: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)


def make_pack(root: Path, name: str, missions: dict[str, dict], order=()) -> Pack:
    write(root, {"pack.yaml": yaml.safe_dump({
        "name": name, "version": "1", "description": "d", "authors": ["a"],
        "tracks": [{"id": "t", "title": "T"}], "order": list(order)})})
    for mid, extra in missions.items():
        write(root, {f"missions/{mid}.yaml": yaml.safe_dump({
            "id": mid, "title": mid, "level": 1, "track": "t", "guidance": "free",
            "minutes": 5, "goal": "g", "criteria": [{"type": "file_exists", "path": "x"}],
            **extra})})
    pack = load_pack(root)
    assert pack.errors == []
    return pack


@pytest.fixture
def packs(tmp_path) -> list[Pack]:
    core = make_pack(tmp_path / "core", "core", {
        "stack-from-scratch": {},
        "first": {},
        "second": {"builds_on": ["first"]},
        "outage": {"guidance": "incident"},
        "own-stack": {"workspace": "project"},
        "milestone": {"workspace": "project", "folder": "shop"},
    }, order=["stack-from-scratch", "first", "second", "outage", "own-stack", "milestone"])
    write(core.root, {
        "solutions/stack-from-scratch/docker-compose.yaml": "stack",
        "solutions/stack-from-scratch/.gitignore": ".env",
        "solutions/stack-from-scratch/env.example": "# secrets\nPOSTGRES_PASSWORD=x\nAIRFLOW_UID=50000\n",
        "fixtures/first/start/data/input/orders.csv": "orders",
        "solutions/first/dags/first.py": "solved",
        "solutions/first/_before_check.sh": "true",
        "fixtures/second/start/dags/first.py": "refactor me",
        "solutions/second/dags/second.py": "solved",
        "fixtures/outage/start/dags/outage.py": "broken",
        "solutions/outage/dags/outage.py": "fixed",
        "solutions/own-stack/docker-compose.yaml": "own",
    })
    return [core]


# -- copy_solution, _write_env, workdir_name, prepare_base -------------------------------

def test_copy_solution_skips_private_files_but_not_init(tmp_path):
    write(tmp_path / "s", {"dags/a.py": "a", "_before_check.sh": "x", "dags/_notes.md": "x",
                           "plugins/shop/__init__.py": "", ".gitignore": ".env"})
    write(tmp_path / "d", {"dags/a.py": "old", "dags/mine.py": "mine"})
    validation.copy_solution(tmp_path / "s", tmp_path / "d")
    got = {str(p.relative_to(tmp_path / "d")) for p in (tmp_path / "d").rglob("*") if p.is_file()}
    assert got == {"dags/a.py", "dags/mine.py", "plugins/shop/__init__.py", ".gitignore"}
    assert (tmp_path / "d/dags/a.py").read_text() == "a"


def _env(workdir: Path) -> dict[str, str]:
    lines = (workdir / ".env").read_text().splitlines()
    keys = [ln.split("=", 1)[0] for ln in lines]
    assert len(keys) == len(set(keys)), "a repeated key"
    return dict(ln.split("=", 1) for ln in lines if not ln.startswith("#"))


@pytest.mark.parametrize("platform,uid", [("linux", str(os.getuid())), ("darwin", "50000")])
def test_write_env(tmp_path, monkeypatch, platform, uid):
    monkeypatch.setattr(validation.sys, "platform", platform)
    work = tmp_path / "own-stack"
    write(work, {".env": "TOKEN=a=b\nCOMPOSE_PROJECT_NAME=lab\n",
                 "env.example": "# comment = no\nTOKEN=changeme\nAIRFLOW_UID=50000\nNEW=1\n"})
    validation._write_env(work)
    want = {"TOKEN": "a=b", "NEW": "1", "AIRFLOW_UID": uid,
            "COMPOSE_PROJECT_NAME": "dagslab-validate-own-stack"}
    assert _env(work) == want
    validation._write_env(work)  # again, with the solution copied: nothing piles up
    assert _env(work) == want


def test_workdir_name(packs):
    names = {lm.id: validation.workdir_name(lm) for lm in packs[0].missions}
    assert names == {"stack-from-scratch": "lab", "first": "lab", "second": "lab",
                     "outage": "lab", "own-stack": "own-stack", "milestone": "shop"}


def test_prepare_base_builds_on_earlier_missions(packs, tmp_path):
    work = tmp_path / "work" / "lab"
    validation.prepare_base(packs, find(packs, "second"), work)
    assert (work / "docker-compose.yaml").read_text() == "stack"
    assert (work / "data/input/orders.csv").read_text() == "orders"
    assert (work / "dags/first.py").read_text() == "refactor me"  # its own start files win
    assert not (work / "dags/second.py").exists()  # not the solution of the mission itself
    assert not (work / "_before_check.sh").exists()
    assert all((work / d).is_dir() for d in ("dags", "logs", "plugins", "data"))
    assert _env(work)["POSTGRES_PASSWORD"] == "x"
    assert _env(work)["COMPOSE_PROJECT_NAME"] == "dagslab-validate-lab"


def test_prepare_base_keeps_a_stack_that_later_missions_changed(packs, tmp_path):
    write(tmp_path / "lab", {"docker-compose.yaml": "with postgres"})
    validation.prepare_base(packs, find(packs, "first"), tmp_path / "lab")
    assert (tmp_path / "lab/docker-compose.yaml").read_text() == "with postgres"


def test_prepare_base_of_a_project_has_no_lab_stack(packs, tmp_path):
    validation.prepare_base(packs, find(packs, "own-stack"), tmp_path / "own-stack")
    assert not (tmp_path / "own-stack/docker-compose.yaml").exists()


# -- validate_missions ------------------------------------------------------------------

class Stack:
    """Records what validation does; `verdict` decides whether the checks pass."""

    def __init__(self):
        self.log: list[str] = []
        self.verdict = lambda workdir: True
        self.up = OK
        self.script = OK

    def run(self, cmd, cwd=None, stdin=None, timeout=600):
        if cmd[0] == "bash":
            self.log.append(Path(cmd[1]).name)
            return self.script
        verb = next(v for v in ("build", "up", "down", "ps", "logs") if v in cmd)
        if verb in ("up", "down"):
            self.log.append(f"{verb} {cwd.name}")
        return self.up if verb == "up" else OK

    def checks(self, mission, workdir, fixtures):
        ok = self.verdict(workdir)
        self.log.append(f"check {mission.id}")
        return Report([StepResult("s", [CheckResult("the check", ok, "" if ok else "why")])])


@pytest.fixture
def stack(monkeypatch, tmp_path):
    s = Stack()
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    monkeypatch.setattr(validation.tempfile, "tempdir", str(tmp))
    monkeypatch.setattr(validation, "run", s.run)
    monkeypatch.setattr(validation, "run_mission", s.checks)
    monkeypatch.setattr(validation, "_port_free", lambda port: True)
    monkeypatch.setattr("dagslab.runner.run", s.run)
    s.tmp = tmp
    return s


def validate(packs, *ids, **kwargs) -> tuple[bool, str]:
    out = io.StringIO()
    console = Console(file=out, width=200)
    ok = validation.validate_missions(packs, [find(packs, i) for i in ids], console,
                                      lambda lm, report: console.print(f"report {lm.id}"), **kwargs)
    return ok, out.getvalue()


def test_lab_missions_share_a_stack_and_projects_do_not(packs, stack):
    ok, out = validate(packs, "first", "second", "own-stack")
    assert ok and "3/3" in out
    assert stack.log == ["up lab", "_before_check.sh", "check first", "up lab", "check second",
                         "down lab", "up own-stack", "check own-stack", "down own-stack"]
    assert [p.name for p in stack.tmp.iterdir() if p.is_dir()] == []  # the temp folder is gone


def _dag_is_fixed(workdir: Path) -> bool:
    return (workdir / "dags/outage.py").read_text() == "fixed"


def test_incident_is_checked_broken_and_then_fixed(packs, stack):
    write(packs[0].root, {"fixtures/outage/_before_broken.sh": "x",
                          "solutions/outage/_before_check.sh": "x"})
    stack.verdict = _dag_is_fixed
    ok, out = validate(packs, "outage")
    assert ok and "roto de partida: falla en «the check»" in out
    assert stack.log == ["up lab", "_before_broken.sh", "check outage",
                         "up lab", "_before_check.sh", "check outage", "down lab"]
    assert out.count("report outage") == 1  # the broken stage prints no report


def test_incident_that_is_not_broken_fails(packs, stack):
    ok, out = validate(packs, "outage")
    assert not ok and "el pipeline roto pasa todos los checks" in out
    assert stack.log == ["up lab", "check outage", "down lab"]


def test_incident_may_break_the_stack_itself(packs, stack, monkeypatch):
    """In the broken stage a stack that does not start is part of the incident."""
    def run(cmd, cwd=None, **kwargs):
        if "up" in cmd and not _dag_is_fixed(cwd):
            stack.log.append("up fails")
            return Proc(1, "", "unhealthy")
        return Stack.run(stack, cmd, cwd, **kwargs)
    monkeypatch.setattr(validation, "run", run)
    stack.verdict = _dag_is_fixed
    assert validate(packs, "outage")[0]
    assert stack.log[0] == "up fails"


def test_failures_are_reported_and_the_rest_still_runs(packs, stack):
    stack.verdict = lambda workdir: workdir.name != "lab"
    ok, out = validate(packs, "first", "own-stack")
    assert not ok and "1 misión(es) con fallos: core/first" in out
    assert "check own-stack" in stack.log


def test_a_stack_that_does_not_start_or_a_script_that_fails(packs, stack):
    stack.script = Proc(1, "", "no such DAG")
    ok, out = validate(packs, "first")
    assert not ok and "_before_check.sh falló" in out and "no such DAG" in out
    stack.up = Proc(1, "", "port is already allocated")
    ok, out = validate(packs, "own-stack")
    assert not ok and "port is already allocated" in out
    assert stack.log[-1] == "down own-stack"


def test_keep_leaves_the_stack_up(packs, stack):
    ok, out = validate(packs, "own-stack", keep=True)
    base = next(p for p in stack.tmp.iterdir() if p.is_dir())
    assert ok and str(base) in out and (base / "own-stack/docker-compose.yaml").exists()
    assert "down own-stack" not in stack.log


def test_nothing_runs_if_the_port_is_taken(packs, stack, monkeypatch):
    monkeypatch.setattr(validation, "_port_free", lambda port: False)
    ok, out = validate(packs, "first")
    assert not ok and "8080" in out and stack.log == []


def test_a_second_validation_waits_for_its_turn(stack):
    path = stack.tmp / f"dagslab-validate-{os.getuid()}.lock"
    waiting, done = threading.Event(), threading.Event()

    class Watcher(io.StringIO):
        def write(self, text):
            if "espero mi turno" in text:
                waiting.set()
            return super().write(text)

    def second():
        with validation._turn(Console(file=Watcher(), width=200)):
            done.set()

    t = threading.Thread(target=second, daemon=True)
    with path.open("w") as first:
        fcntl.flock(first, fcntl.LOCK_EX)
        t.start()
        assert waiting.wait(2)
        assert not done.wait(0.05)
    assert done.wait(2)
    t.join(2)
    with validation._turn(Console(file=io.StringIO())):  # and it lets go of the lock
        pass


def test_other_resources_do_not_wait(stack):
    quiet = Console(file=io.StringIO())
    with validation._turn(quiet, {"8080"}), validation._turn(quiet, {"4040", "x"}):
        pass  # would hang if they shared a lock
    assert (stack.tmp / f"dagslab-validate-{os.getuid()}-4040.lock").exists()


@pytest.mark.parametrize("line,port", [
    ('      - "8080:8080"', "8080"), ("      - 5433:5432", "5433"),
    ('      - "127.0.0.1:4040:4040"  # Spark UI', "4040"), ("        published: 9000", "9000"),
    ("      - ./data:/data", None), ('      - "8080"', None)])
def test_published_ports_pattern(line, port):
    found = {a or b for a, b in validation._PUBLISHED.findall(f"ports:\n{line}\n")}
    assert found == ({port} if port else set())


# -- loader -----------------------------------------------------------------------------

def test_id_conflicts(tmp_path):
    a = make_pack(tmp_path / "a", "a", {"one": {}, "two": {}})
    b = make_pack(tmp_path / "b", "b", {"two": {}, "three": {}})
    c = make_pack(tmp_path / "c", "c", {"four": {}})
    assert id_conflicts([a, c]) == []
    [message] = id_conflicts([a, b, c])
    assert "'two'" in message and "a, b" in message and "<pack>/two" in message
    assert find([a, b], "two").pack.name == "a"
    assert find([a, b], "b/two").pack.name == "b"


def test_missions_missing_from_the_order_go_last(tmp_path):
    pack = make_pack(tmp_path, "a", {"one": {}, "two": {}, "extra": {}}, order=["two", "one", "soon"])
    assert [lm.id for lm in pack.missions] == ["two", "one", "extra"]


@pytest.mark.parametrize("name,extra,said", [
    ("other.yaml", {}, "file name must be one.yaml"),
    ("one.yaml", {"track": "nope"}, "unknown track nope"),
    ("one.yaml", {"typo": 1}, "typo"),
    ("one.yaml", {"criteria": []}, "needs criteria"),
    ("one.yaml", {"hints": ["a"] * 4}, "hints"),
])
def test_bad_missions_are_reported_not_loaded(tmp_path, name, extra, said):
    make_pack(tmp_path, "a", {"one": {}})
    source = tmp_path / "missions/one.yaml"
    doc = {**yaml.safe_load(source.read_text()), **extra}
    source.unlink()
    write(tmp_path, {f"missions/{name}": yaml.safe_dump(doc)})
    pack = load_pack(tmp_path)
    assert pack.missions == []
    assert len(pack.errors) == 1 and said in pack.errors[0]
