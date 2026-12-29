"""The check catalogue. Each check takes the context and its YAML parameters and returns
(ok, detail). `detail` explains a failure in a way the learner can act on.

Paths are relative to the mission's working directory (where the learner's
docker-compose.yaml lives). Fixtures and expected outputs come from the pack:
<pack>/fixtures/<mission-id>/...
"""

from __future__ import annotations

import difflib
import json
import re
import shutil
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC
from pathlib import Path
from typing import Any

import yaml

from ..runner import Compose, DockerError

INSPECTOR = Path(__file__).with_name("inspector.py")


@dataclass
class Ctx:
    workdir: Path
    fixtures: Path  # <pack>/fixtures/<mission-id>
    compose: Compose
    cache: dict[str, Any] = field(default_factory=dict)


Result = tuple[bool, str]
CHECKS: dict[str, Callable[..., Result]] = {}
TITLES: dict[str, Callable[..., str]] = {}


def check(name: str, title: Callable[..., str]
          ) -> Callable[[Callable[..., Result]], Callable[..., Result]]:
    def deco(fn: Callable[..., Result]) -> Callable[..., Result]:
        CHECKS[name] = fn
        TITLES[name] = title
        return fn
    return deco


def _read(ctx: Ctx, path: str) -> str | None:
    p = ctx.workdir / path
    return p.read_text(errors="replace") if p.is_file() else None


def _missing(path: str) -> Result:
    return False, f"no existe {path}"


# -- files ---------------------------------------------------------------------

@check("file_exists", lambda path, **_: f"existe {path}")
def file_exists(ctx: Ctx, path: str) -> Result:
    return ((ctx.workdir / path).exists(), f"no existe {path}")


@check("file_matches", lambda path, message=None, **_: message or f"{path} contiene lo pedido")
def file_matches(ctx: Ctx, path: str, pattern: str, message: str | None = None,
                 explain: str = "") -> Result:
    text = _read(ctx, path)
    if text is None:
        return _missing(path)
    ok = re.search(pattern, text, re.M) is not None
    return ok, explain or f"{path} no contiene lo esperado (patrón: {pattern})"


@check("file_not_matches", lambda path, message=None, **_: message or f"{path} no contiene lo prohibido")
def file_not_matches(ctx: Ctx, path: str, pattern: str, message: str | None = None,
                     explain: str = "") -> Result:
    text = _read(ctx, path)
    if text is None:
        return _missing(path)
    m = re.search(pattern, text, re.M)
    if m is None:
        return True, ""
    line = text[: m.start()].count("\n") + 1
    where = f"{path}:{line}: {text.splitlines()[line - 1].strip()}"
    return False, f"{where}\n{explain}" if explain else where


@check("yaml_valid", lambda path, **_: f"{path} es YAML válido")
def yaml_valid(ctx: Ctx, path: str) -> Result:
    text = _read(ctx, path)
    if text is None:
        return _missing(path)
    try:
        yaml.safe_load(text)
    except yaml.YAMLError as e:
        return False, f"YAML inválido: {e}"
    return True, ""


def _env_file(ctx: Ctx, path: str) -> dict[str, str] | None:
    text = _read(ctx, path)
    if text is None:
        return None
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("'\"")
    return out


@check("env_keys", lambda keys, path=".env", **_: f"{path} define {', '.join(keys)}")
def env_keys(ctx: Ctx, keys: list[str], path: str = ".env") -> Result:
    env = _env_file(ctx, path)
    if env is None:
        return _missing(path)
    missing = [k for k in keys if not env.get(k)]
    return not missing, f"faltan o están vacías en {path}: {', '.join(missing)}"


@check("dockerfile_from", lambda image, path="Dockerfile", **_: f"{path} parte de {image}")
def dockerfile_from(ctx: Ctx, image: str, path: str = "Dockerfile") -> Result:
    text = _read(ctx, path)
    if text is None:
        return _missing(path)
    froms = re.findall(r"^\s*FROM\s+(?:--platform=\S+\s+)?(\S+)", text, re.M | re.I)
    if not froms:
        return False, f"{path} no tiene ninguna línea FROM"
    return froms[0] == image, f"la imagen base es {froms[0]}, se esperaba {image}"


@check("requirements_pinned", lambda path="requirements.txt", **_: f"{path} fija cada versión con ==")
def requirements_pinned(ctx: Ctx, path: str = "requirements.txt") -> Result:
    text = _read(ctx, path)
    if text is None:
        return _missing(path)
    lines = [ln.split("#")[0].strip() for ln in text.splitlines()]
    reqs = [ln for ln in lines if ln and not ln.startswith("-")]
    if not reqs:
        return False, f"{path} está vacío"
    loose = [r for r in reqs if "==" not in r]
    return not loose, f"sin versión fija: {', '.join(loose)}"


# -- compose (static: resolved config) -----------------------------------------

def _config(ctx: Ctx) -> dict:
    return ctx.compose.config()


def _services(ctx: Ctx, services: list[str] | None) -> dict[str, dict]:
    all_services: dict[str, dict] = _config(ctx).get("services", {})
    if services is None:
        return all_services
    return {s: all_services[s] for s in services if s in all_services}


def _absent(ctx: Ctx, services: list[str]) -> list[str]:
    return [f"{s}: no existe" for s in services if s not in _services(ctx, None)]


@check("compose_valid", lambda **_: "docker compose config acepta tu compose")
def compose_valid(ctx: Ctx) -> Result:
    if not (ctx.workdir / "docker-compose.yaml").is_file() and \
            not (ctx.workdir / "compose.yaml").is_file():
        return _missing("docker-compose.yaml")
    try:
        _config(ctx)
    except DockerError as e:
        return False, str(e)
    return True, ""


@check("compose_services", lambda services, **_: f"servicios: {', '.join(services)}")
def compose_services(ctx: Ctx, services: list[str]) -> Result:
    have = set(_config(ctx).get("services", {}))
    missing = [s for s in services if s not in have]
    return not missing, (f"faltan servicios: {', '.join(missing)} "
                         f"(tienes: {', '.join(sorted(have)) or 'ninguno'})")


def _command(svc: dict) -> str:
    cmd = svc.get("command")
    return " ".join(cmd) if isinstance(cmd, list) else (cmd or "")


@check("compose_commands", lambda commands, **_: "cada servicio arranca el componente correcto")
def compose_commands(ctx: Ctx, commands: dict[str, str]) -> Result:
    svcs = _services(ctx, None)
    bad = []
    for name, expected in commands.items():
        got = _command(svcs.get(name, {}))
        if expected not in got:
            bad.append(f"{name}: command es {got!r}, debería incluir {expected!r}")
    return not bad, "\n".join(bad)


@check("compose_env", lambda key, value, **_: f"{key}={value} en los servicios de Airflow")
def compose_env(ctx: Ctx, key: str, value: str, services: list[str]) -> Result:
    bad = []
    for name, svc in _services(ctx, services).items():
        env = svc.get("environment") or {}
        if str(env.get(key)) != str(value):
            bad.append(f"{name}: {key}={env.get(key)!r}")
    bad += _absent(ctx, services)
    return not bad, "\n".join(bad)


@check("compose_env_set", lambda keys, **_: f"{', '.join(keys)} definidas en Airflow")
def compose_env_set(ctx: Ctx, keys: list[str], services: list[str]) -> Result:
    bad = []
    for name, svc in _services(ctx, services).items():
        env = svc.get("environment") or {}
        for k in keys:
            if not env.get(k):
                bad.append(f"{name}: falta {k}")
    bad += _absent(ctx, services)
    return not bad, "\n".join(bad)


@check("compose_volume", lambda target, **_: f"{target} montado como volumen")
def compose_volume(ctx: Ctx, target: str, services: list[str]) -> Result:
    bad = []
    for name, svc in _services(ctx, services).items():
        targets = [v.get("target") for v in svc.get("volumes", []) if isinstance(v, dict)]
        if target not in targets:
            bad.append(f"{name}: no monta nada en {target}")
    bad += _absent(ctx, services)
    return not bad, "\n".join(bad)


@check("compose_port", lambda service, published, **_: f"{service} publica el puerto {published}")
def compose_port(ctx: Ctx, service: str, published: int) -> Result:
    svc = _services(ctx, None).get(service)
    if svc is None:
        return False, f"no existe el servicio {service}"
    ports = [str(p.get("published")) for p in svc.get("ports", [])]
    return str(published) in ports, f"{service} publica {ports or 'ningún puerto'}"


@check("compose_build", lambda services, **_: "los servicios de Airflow usan tu imagen (build)")
def compose_build(ctx: Ctx, services: list[str]) -> Result:
    bad = [n for n, s in _services(ctx, services).items() if "build" not in s]
    bad += _absent(ctx, services)
    return not bad, f"sin build (usan una imagen ya hecha): {', '.join(bad)}"


@check("compose_healthchecks", lambda services, **_: "cada servicio tiene healthcheck")
def compose_healthchecks(ctx: Ctx, services: list[str]) -> Result:
    bad = [n for n, s in _services(ctx, services).items() if not s.get("healthcheck")]
    bad += _absent(ctx, services)
    return not bad, f"sin healthcheck: {', '.join(bad)}"


@check("compose_depends", lambda service, needs, condition, **_:
       f"{service} espera a {needs} ({condition})")
def compose_depends(ctx: Ctx, service: str, needs: str, condition: str) -> Result:
    svc = _services(ctx, None).get(service)
    if svc is None:
        return False, f"no existe el servicio {service}"
    dep = (svc.get("depends_on") or {}).get(needs)
    got = dep.get("condition") if isinstance(dep, dict) else None
    return got == condition, f"{service}.depends_on.{needs}.condition es {got!r}, se esperaba {condition!r}"


# -- running stack ---------------------------------------------------------------

@check("services_healthy", lambda services, **_: "servicios arriba y healthy")
def services_healthy(ctx: Ctx, services: list[str]) -> Result:
    try:
        ps = {c.get("Service"): c for c in ctx.compose.ps()}
    except DockerError as e:
        return False, str(e)
    if not ps:
        return False, "no hay contenedores: ¿has hecho `docker compose up -d`?"
    bad = []
    for s in services:
        c = ps.get(s)
        if c is None:
            bad.append(f"{s}: no está creado")
        elif c.get("State") != "running":
            bad.append(f"{s}: {c.get('State')} (mira `docker compose logs {s}`)")
        elif c.get("Health") not in ("healthy", ""):
            bad.append(f"{s}: {c.get('Health')}")
    return not bad, "\n".join(bad)


@check("service_completed", lambda service, **_: f"{service} terminó bien (exit 0)")
def service_completed(ctx: Ctx, service: str) -> Result:
    ps = {c.get("Service"): c for c in ctx.compose.ps()}
    c = ps.get(service)
    if c is None:
        return False, f"{service} no está creado"
    if c.get("State") != "exited":
        return False, f"{service} está {c.get('State')}"
    return c.get("ExitCode") == 0, f"{service} salió con código {c.get('ExitCode')}"


@check("http_json", lambda url, **_: f"{url} responde")
def http_json(ctx: Ctx, url: str, expect: dict[str, Any] | None = None) -> Result:
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = json.loads(r.read().decode())
    except Exception as e:  # noqa: BLE001
        return False, f"no responde: {e}"
    bad = []
    for dotted, want in (expect or {}).items():
        cur: Any = body
        for part in dotted.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur != want:
            bad.append(f"{dotted} = {cur!r}, se esperaba {want!r}")
    return not bad, "\n".join(bad)


@check("python_import", lambda module, **_: f"`import {module}` funciona dentro de tu imagen")
def python_import(ctx: Ctx, module: str, service: str | None = None) -> Result:
    p = ctx.compose.exec("python", "-c", f"import {module}", service=service)
    return p.ok, (p.err or p.out).strip()[-400:]


# -- DAGs ---------------------------------------------------------------------------

def inspect(ctx: Ctx) -> dict:
    if "inspect" not in ctx.cache:
        p = ctx.compose.exec("python", "-", stdin=INSPECTOR.read_text(), timeout=180)
        m = re.search(r"<<<DAGSLAB_JSON\n(.*)\nDAGSLAB_JSON>>>", p.out, re.S)
        if not m:
            raise DockerError("no pude inspeccionar los DAGs dentro del contenedor:\n"
                              + (p.err or p.out).strip()[-800:])
        ctx.cache["inspect"] = json.loads(m.group(1))
    doc: dict = ctx.cache["inspect"]
    return doc


@check("dag_no_import_errors", lambda **_: "ningún DAG tiene errores al importarse")
def dag_no_import_errors(ctx: Ctx) -> Result:
    errs = inspect(ctx)["import_errors"]
    if not errs:
        return True, ""
    return False, "\n\n".join(f"{f}:\n{e.strip()[-600:]}" for f, e in errs.items())


def _dag(ctx: Ctx, dag_id: str) -> dict | None:
    dag: dict | None = inspect(ctx)["dags"].get(dag_id)
    return dag


@check("dag_exists", lambda dag_id, **_: f"existe el DAG {dag_id}")
def dag_exists(ctx: Ctx, dag_id: str) -> Result:
    dags = inspect(ctx)["dags"]
    return dag_id in dags, f"no encuentro {dag_id}; DAGs cargados: {', '.join(dags) or 'ninguno'}"


@check("dag_structure", lambda dag_id, **_: f"{dag_id} tiene la forma pedida")
def dag_structure(ctx: Ctx, dag_id: str, tasks: list[str] | None = None,
                  edges: list[list[str]] | None = None, taskflow: bool | None = None,
                  timetable: str | None = None, catchup: bool | None = None,
                  tags: list[str] | None = None, min_tasks: int | None = None,
                  retries_at_least: int | None = None, bases: dict[str, str] | None = None,
                  mapped: list[str] | None = None, trigger_rules: dict[str, str] | None = None,
                  outlets: dict[str, list[str]] | None = None) -> Result:
    d = _dag(ctx, dag_id)
    if d is None:
        return False, f"no existe el DAG {dag_id}"
    bad = []
    have = d["tasks"]
    if tasks is not None and sorted(tasks) != sorted(have):
        bad.append(f"tareas: {sorted(have)}, se esperaban {sorted(tasks)}")
    if min_tasks is not None and len(have) < min_tasks:
        bad.append(f"tiene {len(have)} tareas, se esperaban al menos {min_tasks}")
    for a, b in edges or []:
        if b not in have.get(a, {}).get("downstream", []):
            bad.append(f"falta la dependencia {a} >> {b}")
    if taskflow:
        plain = [t for t, info in have.items() if not info["taskflow"]]
        if plain:
            bad.append(f"no son TaskFlow (@task): {', '.join(plain)}")
    if timetable is not None and d["timetable"] != timetable:
        bad.append(f"timetable {d['timetable']}, se esperaba {timetable}")
    if catchup is not None and d["catchup"] != catchup:
        bad.append(f"catchup={d['catchup']}, se esperaba {catchup}")
    for t in tags or []:
        if t not in d["tags"]:
            bad.append(f"falta el tag {t!r}")
    if retries_at_least is not None:
        low = [t for t, i in have.items() if (i["retries"] or 0) < retries_at_least]
        if low:
            bad.append(f"con menos de {retries_at_least} retries: {', '.join(low)}")
    for t, base in (bases or {}).items():
        if t not in have:
            bad.append(f"falta la tarea {t}")
        elif base not in have[t]["mro"]:
            bad.append(f"{t} es {have[t]['class']}, se esperaba un {base}")
    for t in mapped or []:
        if t in have and not have[t]["mapped"]:
            bad.append(f"{t} no es una tarea mapeada (.expand)")
        elif t not in have:
            bad.append(f"falta la tarea mapeada {t}")
    for t, rule in (trigger_rules or {}).items():
        if t not in have:
            bad.append(f"falta la tarea {t}")
        elif have[t]["trigger_rule"] != rule:
            bad.append(f"{t} tiene trigger_rule {have[t]['trigger_rule']}, se esperaba {rule}")
    for t, uris in (outlets or {}).items():
        got = have.get(t, {}).get("outlets", [])
        if sorted(uris) != got:
            bad.append(f"{t} publica {got or 'nada'}, se esperaba {sorted(uris)}")
    return not bad, "\n".join(bad)


_FINISHED = re.compile(r"DagRun Finished: .*?\bstate=(\w+)")


@contextmanager
def _paused(ctx: Ctx, dag_id: str | None) -> Iterator[None]:
    """Keep the scheduler away from `dag_id` while `airflow dags test` runs it.

    `dags test` creates a real DAG run. If the DAG is active, the scheduler may pick up the
    same task instance, and one of the two fails with "TI was not in a state where it could
    be marked as running". The DAG is left as it was: active DAGs are activated again."""
    was_active = False
    if dag_id:
        try:
            old = ctx.compose.airflow_json("dags", "pause", dag_id)
            was_active = any(str(d.get("is_paused")).lower() == "false" for d in old)
        except (DockerError, AttributeError):
            pass  # no such DAG, or no stack: the run itself will say so
    try:
        yield
    finally:
        if was_active and dag_id:
            ctx.compose.airflow("dags", "unpause", dag_id, timeout=120)


def dag_test(ctx: Ctx, dag_id: str, date: str) -> tuple[str, str]:
    """Run `airflow dags test` inside the stack; returns (state, tail of output)."""
    p = ctx.compose.airflow("dags", "test", dag_id, date, timeout=600)
    text = p.out + p.err
    ctx.cache["last_dag_test_log"] = text
    m = _FINISHED.search(text)
    state = m.group(1) if m else ("failed" if not p.ok else "unknown")
    errors = [ln for ln in text.splitlines() if "Error" in ln or "Traceback" in ln]
    tail = "\n".join(errors[-8:]) or text.strip()[-800:]
    return state, tail


@check("dag_test", lambda dag_id, date, **_: f"`airflow dags test {dag_id} {date}` acaba en success")
def dag_test_check(ctx: Ctx, dag_id: str, date: str) -> Result:
    with _paused(ctx, dag_id):
        state, tail = dag_test(ctx, dag_id, date)
    return state == "success", f"el run acabó en {state}:\n{tail}"


@check("dag_scheduled_run", lambda dag_id, **_: f"el scheduler ejecuta {dag_id} hasta success")
def dag_scheduled_run(ctx: Ctx, dag_id: str, timeout: int = 240,
                      unpause_also: list[str] | None = None) -> Result:
    try:
        ctx.compose.airflow("dags", "reserialize", timeout=300)  # don't wait for the dag-processor
        for other in [*(unpause_also or []), dag_id]:  # e.g. asset consumers, before the producer runs
            ctx.compose.airflow("dags", "unpause", other, timeout=120)
        trig = ctx.compose.airflow_json("dags", "trigger", dag_id)
        run_id = trig[0]["dag_run_id"] if isinstance(trig, list) else trig["dag_run_id"]
    except (DockerError, KeyError, IndexError) as e:
        return False, f"no pude lanzar el DAG: {e}"
    deadline = time.time() + timeout
    state = "queued"
    while time.time() < deadline:
        runs = ctx.compose.airflow_json("dags", "list-runs", dag_id)
        state = next((r["state"] for r in runs if r["run_id"] == run_id), "queued")
        if state in ("success", "failed"):
            break
        time.sleep(3)
    return state == "success", (f"el run {run_id} quedó en {state}. Mira la UI "
                                f"(http://localhost:8080) o los logs del scheduler")


@check("backfill_done", lambda dag_id, start, end, **_:
       f"backfill de {dag_id} del {start} al {end} en success")
def backfill_done(ctx: Ctx, dag_id: str, start: str, end: str) -> Result:
    runs = ctx.compose.airflow_json("dags", "list-runs", dag_id)
    back = [r for r in runs if r["run_id"].startswith("backfill__")]
    if not back:
        return False, (f"no hay runs de backfill de {dag_id}; lánzalo con "
                       f"`airflow backfill create` dentro del stack")
    in_range = [r for r in back if start <= r["run_after"][:10] <= end
                or start <= (r.get("logical_date") or "")[:10] <= end]
    not_ok = [f"{r['run_id']}: {r['state']}" for r in in_range if r["state"] != "success"]
    if not in_range:
        return False, f"hay backfills, pero ninguno entre {start} y {end}"
    return not not_ok, "runs que no acabaron en success:\n" + "\n".join(not_ok)


@check("asset_triggered", lambda dag_id, **_: f"{dag_id} arranca solo cuando se actualiza su asset")
def asset_triggered(ctx: Ctx, dag_id: str, timeout: int = 180) -> Result:
    ctx.compose.airflow("dags", "unpause", dag_id, timeout=120)
    deadline = time.time() + timeout
    runs: list[dict] = []
    while time.time() < deadline:
        runs = [r for r in ctx.compose.airflow_json("dags", "list-runs", dag_id)
                if r["run_id"].startswith("asset_triggered__")]
        if any(r["state"] in ("success", "failed") for r in runs):
            break
        time.sleep(3)
    if not runs:
        return False, (f"{dag_id} no tiene runs lanzados por un asset. ¿Su schedule es el "
                       f"asset y el productor lo declara en outlets?")
    states = {r["state"] for r in runs}
    return "success" in states, f"runs por asset: {', '.join(sorted(states))}"


@check("file_equals", lambda path, **_: f"{path} es correcto")
def file_equals(ctx: Ctx, path: str, expected: str) -> Result:
    problem = _compare(ctx.workdir / path, ctx.fixtures / expected, path)
    return problem is None, problem or ""


@check("tests_catch", lambda label, **_: f"tus tests detectan: {label}")
def tests_catch(ctx: Ctx, label: str, swap: dict[str, str], command: str,
                service: str = "airflow-scheduler") -> Result:
    """Swap files of the learner's code for broken versions; their test suite must fail."""
    backups = []
    try:
        for src, dst in swap.items():
            target = ctx.workdir / dst
            bak = target.with_name(target.name + ".dagslab-bak")
            if target.exists() and not bak.exists():  # it exists if a check was killed
                shutil.copy2(target, bak)
            backups.append((target, bak))
            shutil.copy2(ctx.fixtures / src, target)
        p = ctx.compose.exec("bash", "-c", command, service=service, timeout=600)
        if p.code in (4, 5, 124, 126, 127):  # pytest usage error, no tests; timeout; no command
            return False, f"no he podido pasar tus tests:\n{(p.out + p.err).strip()[-800:]}"
        return not p.ok, ("tus tests siguen pasando con el código roto; añade un test que "
                          "compruebe ese comportamiento")
    finally:
        for target, bak in backups:
            if bak.exists():
                shutil.move(bak, target)
            else:  # the file did not exist before the swap
                target.unlink(missing_ok=True)


# -- contracts (free missions) -------------------------------------------------------

_SQL_CLIENTS = {
    "postgres": lambda user, db, q: ["psql", "-U", user, "-d", db, "-tAc", q],
    "clickhouse": lambda user, db, q: ["clickhouse-client", "--user", user, "--database", db,
                                       "--query", q],
}


@check("sql_assert", lambda query, **_: f"SQL: {query.strip().splitlines()[0][:100]}")
def sql_assert(ctx: Ctx, service: str, query: str, expect: str = "t", engine: str = "postgres",
               user: str = "postgres", db: str = "postgres", explain: str = "") -> Result:
    """Run a query inside a database service of the learner's stack; its single value must
    equal `expect` (psql prints booleans as t/f)."""
    client = _SQL_CLIENTS.get(engine)
    if client is None:
        return False, f"motor SQL desconocido: {engine}"
    p = ctx.compose.exec(*client(user, db, query), service=service, timeout=120)
    if not p.ok:
        return False, f"la consulta falla en {service}:\n{(p.err or p.out).strip()[-600:]}"
    got = p.out.strip()
    return got == expect, explain or f"la consulta devuelve {got!r}, se esperaba {expect!r}"


@check("duckdb_assert", lambda query, **_: f"DuckDB: {query.strip().splitlines()[0][:100]}")
def duckdb_assert(ctx: Ctx, query: str, database: str = ":memory:", expect: str = "True",
                  explain: str = "", service: str | None = None) -> Result:
    """Run a DuckDB query inside the Airflow image, or in another service that has duckdb
    (paths as the container sees them)."""
    code = ("import duckdb,sys; con=duckdb.connect(sys.argv[1], read_only=sys.argv[1]!=':memory:');"
            "print(con.execute(sys.argv[2]).fetchone()[0])")
    p = ctx.compose.exec("python", "-c", code, database, query, service=service, timeout=180)
    if not p.ok:
        return False, f"la consulta falla:\n{(p.err or p.out).strip()[-600:]}"
    got = p.out.strip().splitlines()[-1] if p.out.strip() else ""
    return got == expect, explain or f"la consulta devuelve {got!r}, se esperaba {expect!r}"


@check("command_ok", lambda command, **_:
       f"`{command if isinstance(command, str) else ' '.join(command)}` acaba bien")
def command_ok(ctx: Ctx, command: str | list[str], service: str | None = None,
               timeout: int = 900, pause: str | None = None) -> Result:
    """Run a command in the project folder (host, through bash) or inside a service.
    `pause`: a DAG that the command runs with `airflow dags test` (see `_paused`)."""
    if service:
        args = ["bash", "-c", command] if isinstance(command, str) else command
        with _paused(ctx, pause):
            p = ctx.compose.exec(*args, service=service, timeout=timeout)
    else:
        from ..runner import run
        cmd = ["bash", "-c", command] if isinstance(command, str) else command
        p = run(cmd, cwd=ctx.workdir, timeout=timeout)
    return p.ok, (p.out + p.err).strip()[-1200:]


@check("dag_recent_success", lambda dag_id, within_hours=26, **_:
       f"{dag_id} tiene un run en success de las últimas {within_hours} h")
def dag_recent_success(ctx: Ctx, dag_id: str, within_hours: int = 26) -> Result:
    from datetime import datetime, timedelta
    runs = ctx.compose.airflow_json("dags", "list-runs", dag_id)
    limit = datetime.now(UTC) - timedelta(hours=within_hours)
    ok = [r for r in runs if r["state"] == "success" and r.get("end_date")
          and datetime.fromisoformat(r["end_date"]) >= limit]
    last = runs[0]["state"] if runs else "ninguno"
    return bool(ok), f"ningún run en success en las últimas {within_hours} h (el último: {last})"


@check("http_ok", lambda url, **_: f"{url} responde")
def http_ok(ctx: Ctx, url: str, contains: str | None = None) -> Result:
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            body = r.read().decode(errors="replace")
    except Exception as e:  # noqa: BLE001
        return False, f"no responde: {e}"
    if contains and contains not in body:
        return False, f"responde, pero no contiene {contains!r}"
    return True, ""


# -- outputs -----------------------------------------------------------------------

@check("glob_count", lambda pattern, at_least, **_: f"al menos {at_least} ficheros {pattern}")
def glob_count(ctx: Ctx, pattern: str, at_least: int) -> Result:
    found = sorted(ctx.workdir.glob(pattern))
    return len(found) >= at_least, f"hay {len(found)} ficheros {pattern}, se esperaban {at_least}"


def _norm(text: str) -> list[str]:
    return [ln.rstrip() for ln in text.replace("\r\n", "\n").strip().splitlines()]


def _compare(got_path: Path, want_path: Path, label: str) -> str | None:
    if not got_path.is_file():
        return f"no existe {label}"
    try:
        got = _norm(got_path.read_text(encoding="utf-8"))
    except UnicodeDecodeError:
        return f"{label} no es texto UTF-8"
    want = _norm(want_path.read_text(encoding="utf-8"))
    if got == want:
        return None
    diff = difflib.unified_diff(want, got, "esperado", "tu salida", lineterm="", n=1)
    return f"{label} no coincide:\n" + "\n".join(list(diff)[:20])


def _place(ctx: Ctx, files: dict[str, str], backups: list[tuple[Path, Path | None]]) -> None:
    """Copy fixtures over the learner's files. `backups` is filled as it goes, so that a
    failure half way can still be undone with `_restore`."""
    for src, dst in files.items():
        target = ctx.workdir / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        bak = None
        saved = target.with_name(target.name + ".dagslab-bak")
        if saved.exists():  # an earlier check was killed: that is still the learner's file
            bak = saved
        elif target.exists():
            bak = saved
            shutil.copy2(target, bak)
        backups.append((target, bak))
        shutil.copy2(ctx.fixtures / src, target)


def _restore(backups: list[tuple[Path, Path | None]]) -> None:
    for target, bak in backups:
        if bak is not None:
            shutil.move(bak, target)
        else:
            target.unlink(missing_ok=True)


def _arrive_later(ctx: Ctx, files: dict[str, str], delay: float) -> threading.Timer:
    def place() -> None:
        for src, dst in files.items():
            target = ctx.workdir / dst
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ctx.fixtures / src, target)
    timer = threading.Timer(delay, place)
    timer.start()
    return timer


@check("dag_output", lambda dag_id, **_: f"{dag_id} produce la salida esperada")
def dag_output(ctx: Ctx, dag_id: str, dates: list[str], expect: dict[str, str] | None = None,
               input: dict[str, str] | None = None, clean: list[str] | None = None,
               twice: bool = False, absent: list[str] | None = None,
               arrive_later: dict[str, str] | None = None, arrive_after: float = 15,
               log_contains: str | None = None, log_explain: str = "") -> Result:
    """Run a scenario: place inputs, clean outputs, run the DAG on each date (twice if
    asked, to prove idempotency), compare outputs with fixtures, restore inputs.
    `arrive_later` files are copied in while the run is waiting (for sensors);
    `absent` paths must not exist afterwards; `log_contains` must appear in the run log."""
    backups: list[tuple[Path, Path | None]] = []
    expect = expect or {}
    timer = None
    try:
        _place(ctx, input or {}, backups)
        for pattern in clean or []:
            for p in ctx.workdir.glob(pattern):
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        with _paused(ctx, dag_id):
            for run in range(2 if twice else 1):
                for date in dates:
                    if arrive_later:
                        for dst in arrive_later.values():
                            (ctx.workdir / dst).unlink(missing_ok=True)
                        timer = _arrive_later(ctx, arrive_later, arrive_after)
                    state, tail = dag_test(ctx, dag_id, date)
                    if timer:
                        timer.cancel()
                    if state != "success":
                        return False, f"el run de {date} acabó en {state}:\n{tail}"
                    if log_contains and log_contains not in ctx.cache.get("last_dag_test_log", ""):
                        return False, log_explain or f"el log del run no contiene {log_contains!r}"
                for path in absent or []:
                    if list(ctx.workdir.glob(path)):
                        return False, f"{path} no debería existir"
                for got, want in expect.items():
                    problem = _compare(ctx.workdir / got, ctx.fixtures / want, got)
                    if problem:
                        prefix = "tras repetir los mismos runs (¿no es idempotente?), " if run else ""
                        return False, prefix + problem
        return True, ""
    finally:
        if timer:
            timer.cancel()
        for dst in (arrive_later or {}).values():
            (ctx.workdir / dst).unlink(missing_ok=True)
        _restore(backups)
        for pattern in clean or []:
            for p in ctx.workdir.glob(pattern):
                shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink(missing_ok=True)


@check("command_output", lambda command, **_: f"`{command}` produce la salida esperada")
def command_output(ctx: Ctx, command: str, service: str, expect: dict[str, str],
                   input: dict[str, str] | None = None, clean: list[str] | None = None,
                   twice: bool = False, timeout: int = 600, pause: str | None = None) -> Result:
    """`dag_output` for katas, without Airflow: place inputs, clean outputs, run a command
    inside a service (twice if asked, to prove idempotency), compare the files it writes
    with fixtures and restore the inputs. Outputs are left for the learner to look at."""
    backups: list[tuple[Path, Path | None]] = []
    try:
        _place(ctx, input or {}, backups)
        for pattern in clean or []:
            for p in ctx.workdir.glob(pattern):
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        for attempt in range(2 if twice else 1):
            with _paused(ctx, pause):
                r = ctx.compose.exec("bash", "-c", command, service=service, timeout=timeout)
            if not r.ok:
                return False, f"el comando falla:\n{(r.out + r.err).strip()[-1200:]}"
            for got, want in expect.items():
                problem = _compare(ctx.workdir / got, ctx.fixtures / want, got)
                if problem:
                    prefix = "al ejecutarlo dos veces (¿no es idempotente?), " if attempt else ""
                    return False, prefix + problem
        return True, ""
    finally:
        _restore(backups)


# -- Spark and Delta Lake ------------------------------------------------------------

_SPARK_CODE = """
import json, sys
from pyspark.sql import SparkSession
spark = SparkSession.builder.getOrCreate()
rows = [r.asDict() for r in spark.sql(sys.argv[1]).collect()]
print("<<<DAGSLAB_ROWS" + json.dumps(rows, default=str))
"""


def _spark_rows(ctx: Ctx, query: str, service: str | None, python: str) -> list[dict[str, Any]]:
    """Run Spark SQL with the service's own Python; SPARK_REMOTE picks a Connect server."""
    p = ctx.compose.exec(python, "-c", _SPARK_CODE, query, service=service, timeout=300)
    m = re.search(r"^<<<DAGSLAB_ROWS(.*)$", p.out, re.M)
    if not p.ok or not m:
        raise DockerError(f"la consulta de Spark falla:\n{(p.err or p.out).strip()[-800:]}")
    rows: list[dict[str, Any]] = json.loads(m.group(1))
    return rows


@check("spark_assert", lambda query, **_: f"Spark: {query.strip().splitlines()[0][:100]}")
def spark_assert(ctx: Ctx, query: str, expect: str = "true", service: str | None = None,
                 python: str = "python", explain: str = "") -> Result:
    """The single value returned by a Spark SQL query must equal `expect` (booleans are
    true/false). Name Delta tables by path: delta.`/path/to/table`."""
    rows = _spark_rows(ctx, query, service, python)
    value = next(iter(rows[0].values())) if rows else None
    got = str(value).lower() if isinstance(value, bool) else str(value)
    return got == expect, explain or f"la consulta devuelve {got!r}, se esperaba {expect!r}"


@check("delta_history", lambda table, **_: f"el historial de {table} es el esperado")
def delta_history(ctx: Ctx, table: str, operations: list[str] | None = None,
                  forbidden: list[str] | None = None, min_versions: int = 1,
                  service: str | None = None, python: str = "python",
                  explain: str = "") -> Result:
    """Look at DESCRIBE HISTORY: operations that must (or must not) appear."""
    rows = _spark_rows(ctx, f"describe history {table}", service, python)
    seen = [str(r["operation"]) for r in rows]
    bad = [f"falta una operación {op}" for op in operations or [] if op not in seen]
    bad += [f"no debería haber {op}" for op in forbidden or [] if op in seen]
    if len(rows) < min_versions:
        bad.append(f"tiene {len(rows)} versiones, se esperaban al menos {min_versions}")
    detail = "\n".join([*bad, f"historial: {', '.join(reversed(seen)) or 'vacío'}"])
    return not bad, f"{explain}\n{detail}" if explain else detail


# -- dbt -------------------------------------------------------------------------------

def _dbt_artifact(ctx: Ctx, project: str, name: str) -> dict | None:
    text = _read(ctx, f"{project}/target/{name}")
    return json.loads(text) if text is not None else None


@check("dbt_results", lambda **_: "el último `dbt build` acabó sin errores")
def dbt_results(ctx: Ctx, project: str = "dbt", nodes: list[str] | None = None,
                min_tests: int = 0) -> Result:
    """Read target/run_results.json: nothing failed, `nodes` (by name) ran, enough tests."""
    doc = _dbt_artifact(ctx, project, "run_results.json")
    if doc is None:
        return False, f"no existe {project}/target/run_results.json: ¿has ejecutado `dbt build`?"
    results = doc.get("results", [])
    bad = [f"{r['unique_id']}: {r['status']} {r.get('message') or ''}".strip()
           for r in results if r["status"] not in ("success", "pass", "warn", "no-op")]
    tests = sum(r["unique_id"].startswith(("test.", "unit_test.")) for r in results)
    ran = {r["unique_id"].split(".")[2] for r in results
           if not r["unique_id"].startswith(("test.", "unit_test."))}
    bad += [f"no se ha ejecutado {n}" for n in nodes or [] if n not in ran]
    if tests < min_tests:
        bad.append(f"se ejecutaron {tests} tests, se esperaban al menos {min_tests}")
    return not bad, "\n".join(bad)


@check("dbt_model", lambda model, **_: f"el modelo {model} está bien definido en dbt")
def dbt_model(ctx: Ctx, model: str, project: str = "dbt", materialized: str | None = None,
              contract: bool | None = None, tests: list[str] | None = None,
              depends_on: list[str] | None = None) -> Result:
    """Read target/manifest.json. `model` may be a snapshot; `tests` are generic test names
    (unique, not_null, relationships...); `depends_on` are model, source or snapshot names."""
    doc = _dbt_artifact(ctx, project, "manifest.json")
    if doc is None:
        return False, f"no existe {project}/target/manifest.json: ¿has ejecutado `dbt build`?"
    nodes = doc.get("nodes", {})
    uid = next((k for k, n in nodes.items() if n.get("name") == model
                and n.get("resource_type") in ("model", "snapshot")), None)
    if uid is None:
        return False, f"dbt no conoce ningún modelo ni snapshot {model}"
    node, bad = nodes[uid], []
    config = node.get("config") or {}
    if materialized is not None and config.get("materialized") != materialized:
        bad.append(f"materialized es {config.get('materialized')}, se esperaba {materialized}")
    enforced = bool((config.get("contract") or {}).get("enforced"))
    if contract is not None and enforced != contract:
        bad.append(f"contract.enforced es {enforced}, se esperaba {contract}")
    have = {(n.get("test_metadata") or {}).get("name") for n in nodes.values()
            if n.get("resource_type") == "test" and n.get("attached_node") == uid}
    bad += [f"falta un test {t}" for t in tests or [] if t not in have]
    known = {**nodes, **doc.get("sources", {})}  # the id of a versioned model ends in .v2
    parents = {known[p]["name"] for p in (node.get("depends_on") or {}).get("nodes", [])
               if p in known}
    bad += [f"no depende de {d} (¿ref() o source()?)" for d in depends_on or [] if d not in parents]
    return not bad, "\n".join(bad)
