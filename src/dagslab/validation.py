"""`dagslab validate`: run reference solutions through their checks in throwaway stacks.

One stack is up at a time per process, and concurrent validations (other worktrees, other
terminals) take turns only for what they would fight over: the published ports and the
compose project name. So a kata without Airflow can run next to an Airflow stack. Compose
projects get their own name: `down -v` here must never reach the learner's own `lab` stack.
"""

from __future__ import annotations

import fcntl
import os
import re
import shutil
import socket
import sys
import tempfile
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from itertools import groupby
from pathlib import Path

from rich.console import Console
from rich.markup import escape
from rich.rule import Rule

from .checks.engine import Report, run_mission
from .loader import LoadedMission, Pack, find
from .runner import Compose, Proc, run

PROJECT_PREFIX = "dagslab-validate-"
PrintReport = Callable[[LoadedMission, Report], None]


AIRFLOW_PORT = "8080"
_PUBLISHED = re.compile(r"""^\s*-\s*["']?(?:[\d.]+:)?(\d+):\d+(?:/\w+)?["']?\s*(?:#.*)?$"""
                        r"""|^\s*published:\s*["']?(\d+)""", re.M)


@contextmanager
def _turn(console: Console, resources: Iterable[str] = (AIRFLOW_PORT,)) -> Iterator[None]:
    """Hold one lock per resource. Always taken in the same order, so two validations that
    share several resources cannot block each other for ever."""
    held = []
    try:
        for name in sorted(resources):
            suffix = "" if name == AIRFLOW_PORT else f"-{name}"
            path = Path(tempfile.gettempdir()) / f"dagslab-validate-{os.getuid()}{suffix}.lock"
            f = path.open("w")
            held.append(f)
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                console.print("[dim]otra validación en curso: espero mi turno...[/]")
                fcntl.flock(f, fcntl.LOCK_EX)
        yield
    finally:
        for f in held:
            f.close()


def published_ports(packs: list[Pack], missions: list[LoadedMission]) -> set[str]:
    """Host ports of every compose file these missions may start, before preparing them."""
    ports: set[str] = set()
    for lm in missions:
        sources = [lm, *(find(packs, f"{lm.pack.name}/{dep}") for dep in lm.mission.builds_on)]
        if lm.mission.workspace == "lab":
            sources.append(find(packs, "core/stack-from-scratch"))
            ports.add(AIRFLOW_PORT)
        for src in sources:
            if src is None:
                continue
            for folder in (src.fixtures / "start", src.solution):
                for name in ("docker-compose.yaml", "compose.yaml"):
                    if (folder / name).is_file():
                        found = _PUBLISHED.findall((folder / name).read_text())
                        ports |= {a or b for a, b in found}
    return ports


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def copy_solution(src: Path, dst: Path) -> None:
    for f in src.rglob("*"):
        if f.is_file() and not f.name.startswith("_") or f.name == "__init__.py":
            t = dst / f.relative_to(src)
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, t)


def _copy_start(lm: LoadedMission, workdir: Path) -> None:
    start = lm.fixtures / "start"
    if start.is_dir():
        shutil.copytree(start, workdir, dirs_exist_ok=True)


def workdir_name(lm: LoadedMission) -> str:
    if lm.mission.workspace == "lab":
        return "lab"
    return lm.mission.folder or lm.id


def _write_env(workdir: Path) -> None:
    """.env = what is there + keys of env.example that are missing + validation overrides."""
    env = workdir / ".env"
    lines = env.read_text().splitlines() if env.exists() else []
    example = workdir / "env.example"
    if example.exists():
        have = {ln.split("=", 1)[0] for ln in lines if "=" in ln}
        lines += [ln for ln in example.read_text().splitlines()
                  if "=" in ln and not ln.startswith("#") and ln.split("=", 1)[0] not in have]
    override = {"COMPOSE_PROJECT_NAME": PROJECT_PREFIX + workdir.name}
    if sys.platform == "linux":  # bind mounts keep host ownership: run as the host user
        override["AIRFLOW_UID"] = str(os.getuid())
    lines = [ln for ln in lines if ln.split("=", 1)[0] not in override]
    env.write_text("\n".join([*lines, *(f"{k}={v}" for k, v in override.items())]) + "\n")


def prepare_base(packs: list[Pack], lm: LoadedMission, workdir: Path) -> None:
    """Everything the learner has before starting `lm`: earlier missions + its start files."""
    workdir.mkdir(parents=True, exist_ok=True)
    if lm.mission.workspace == "lab":
        # lab missions build on each other: the stack is the first one's solution
        first = find(packs, "core/stack-from-scratch")
        if first and not (workdir / "docker-compose.yaml").exists():
            copy_solution(first.solution, workdir)
    for dep in lm.mission.builds_on:
        d = find(packs, f"{lm.pack.name}/{dep}")
        if d is not None:
            _copy_start(d, workdir)
            copy_solution(d.solution, workdir)
    _copy_start(lm, workdir)
    for name in ("dags", "logs", "plugins", "data"):
        (workdir / name).mkdir(exist_ok=True)
    _write_env(workdir)


def _up(workdir: Path) -> Proc:
    build = run(["docker", "compose", "build", "--quiet"], cwd=workdir, timeout=1800)
    if not build.ok:
        return build
    return run(["docker", "compose", "up", "-d", "--wait", "--wait-timeout", "300"],
               cwd=workdir, timeout=900)


def _down(workdir: Path) -> None:
    run(["docker", "compose", "down", "-v", "--remove-orphans"], cwd=workdir, timeout=300)


def _why_not_up(workdir: Path, p: Proc) -> str:
    text = (p.err + p.out).strip()[-1200:]
    for c in Compose(workdir).ps():
        if c.get("Health") == "unhealthy" or c.get("ExitCode"):
            logs = run(["docker", "compose", "logs", "--no-color", "--tail", "15", c["Service"]],
                       cwd=workdir, timeout=60)
            text += f"\n\n--- {c['Service']}\n{(logs.out + logs.err).strip()[-1200:]}"
    return text


def _validate_one(packs: list[Pack], lm: LoadedMission, workdir: Path, console: Console,
                  print_report: PrintReport) -> bool:
    prepare_base(packs, lm, workdir)
    stages = ["solution"]
    if lm.mission.guidance == "incident":  # the broken pipeline must really be broken
        stages.insert(0, "broken")
    for stage in stages:
        if stage == "solution":
            copy_solution(lm.solution, workdir)
            _write_env(workdir)
        with console.status(f"docker compose up ({stage}) ..."):
            p = _up(workdir)
        if not p.ok and stage == "solution":
            console.print(f"[red]✗[/] el stack no arranca:\n{escape(_why_not_up(workdir, p))}")
            return False
        before = (lm.fixtures / "_before_broken.sh" if stage == "broken"
                  else lm.solution / "_before_check.sh")
        if before.is_file():
            with console.status(f"preparando ({before.name}) ..."):
                p = run(["bash", str(before)], cwd=workdir, timeout=900)
            if not p.ok:
                console.print(f"[red]✗[/] {before.name} falló:\n{escape((p.err or p.out)[-1500:])}")
                return False
        with console.status(f"comprobando ({stage}) ..."):
            report = run_mission(lm.mission, workdir, lm.fixtures)
        if stage == "broken":
            if report.passed:
                console.print("[red]✗[/] el pipeline roto pasa todos los checks")
                return False
            caught = next((c.title for s in report.steps for c in s.checks if c.ok is False), "")
            console.print(f"[green]✓[/] roto de partida: falla en «{escape(caught)}»")
            continue
        print_report(lm, report)
    return report.passed


def validate_missions(packs: list[Pack], targets: list[LoadedMission], console: Console,
                      print_report: PrintReport, keep: bool = False) -> bool:
    failures: list[str] = []
    base = Path(tempfile.mkdtemp(prefix="dagslab-validate-"))
    try:
        for name, group in groupby(targets, key=workdir_name):
            missions = list(group)
            ports = published_ports(packs, missions)
            workdir = base / name
            with _turn(console, {*ports, PROJECT_PREFIX + name}):
                busy = [p for p in sorted(ports) if not _port_free(int(p))]
                if busy:
                    console.print(f"[red]Puerto ocupado: {', '.join(busy)}.[/] "
                                  f"Para lo que lo usa antes de validar {name}.")
                    failures += [lm.global_id for lm in missions]
                    continue
                last = missions[-1] is targets[-1]
                try:
                    for lm in missions:
                        console.print(Rule(lm.global_id))
                        if not _validate_one(packs, lm, workdir, console, print_report):
                            failures.append(lm.global_id)
                finally:
                    if not (keep and last) and workdir.is_dir():
                        with console.status("docker compose down -v ..."):
                            _down(workdir)
    finally:
        if keep:
            console.print(f"[dim]stack temporal en {base}[/]")
        else:
            shutil.rmtree(base, ignore_errors=True)
    console.print()
    if failures:
        console.print(f"[red]{len(failures)} misión(es) con fallos:[/] {', '.join(failures)}")
        return False
    console.print(f"[green]{len(targets)}/{len(targets)} misiones OK[/]")
    return True
