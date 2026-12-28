"""Runs a mission's checks, fail-fast: the first failing check stops the run, because the
later ones (a healthy stack, a DAG run) depend on the earlier ones."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..models import Check, Mission
from ..runner import Compose, DockerError
from .library import CHECKS, TITLES, Ctx


@dataclass
class CheckResult:
    title: str
    ok: bool | None  # None: not run
    detail: str = ""


@dataclass
class StepResult:
    title: str
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def ok(self) -> bool | None:
        if any(c.ok is False for c in self.checks):
            return False
        if all(c.ok for c in self.checks):
            return True
        return None


@dataclass
class Report:
    steps: list[StepResult]

    @property
    def passed(self) -> bool:
        return all(s.ok for s in self.steps)

    @property
    def steps_passed(self) -> int:
        return sum(1 for s in self.steps if s.ok)


def title_of(c: Check) -> str:
    if c.title:
        return c.title
    fn = TITLES.get(c.type)
    try:
        return fn(**c.params) if fn else c.type
    except TypeError:
        return c.type


def run_check(ctx: Ctx, c: Check) -> CheckResult:
    fn = CHECKS.get(c.type)
    if fn is None:
        return CheckResult(title_of(c), False, f"tipo de check desconocido: {c.type}")
    params = c.params
    try:
        ok, detail = fn(ctx, **params)
    except DockerError as e:
        ok, detail = False, f"Docker: {e}"
    except TypeError as e:
        ok, detail = False, f"check mal definido ({c.type}): {e}"
    except Exception as e:  # noqa: BLE001  a bug in a check must not crash the run
        ok, detail = False, f"error interno de dagslab en {c.type}: {type(e).__name__}: {e}"
    return CheckResult(title_of(c), ok, "" if ok else detail)


def run_mission(mission: Mission, workdir: Path, fixtures: Path,
                on_check: Callable[[str, CheckResult], None] | None = None) -> Report:
    ctx = Ctx(workdir=workdir, fixtures=fixtures, compose=Compose(workdir))
    groups = ([(s.title, s.checks) for s in mission.steps] if mission.steps
              else [("Criterios de aceptación", mission.criteria)])
    steps: list[StepResult] = []
    failed = False
    for title, checks in groups:
        sr = StepResult(title)
        for c in checks:
            if failed:
                sr.checks.append(CheckResult(title_of(c), None))
                continue
            r = run_check(ctx, c)
            sr.checks.append(r)
            if on_check:
                on_check(title, r)
            if not r.ok:
                failed = True
        steps.append(sr)
    return Report(steps)
