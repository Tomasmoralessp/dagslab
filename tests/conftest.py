"""Shared test doubles. No test in this suite needs Docker."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from dagslab.checks.library import Ctx
from dagslab.runner import Compose, DockerError, Proc

OK = Proc(0, "", "")


class FakeCompose(Compose):
    """Compose with everything above `docker compose` real and the command itself faked.

    `services` is the resolved compose file, `containers` what `ps` lists, and `on_exec`
    plays the container: it gets (service, args) and may write files in the project folder.
    """

    def __init__(self, project_dir: Path):
        super().__init__(project_dir)
        self.services: dict[str, dict] = {}
        self.containers: list[dict] = []
        self.config_error: str | None = None
        self.on_exec: Callable[[str, tuple[str, ...]], Proc] = lambda service, args: OK
        self.calls: list[tuple[str, tuple[str, ...]]] = []
        self.active_dags: set[str] = set()
        self.scheduling: list[str] = []  # pauses and unpauses, apart from `calls`

    def cmd(self, *args: str, stdin: str | None = None, timeout: int = 600) -> Proc:
        if args[0] == "config":
            if self.config_error:
                return Proc(1, "", self.config_error)
            return Proc(0, json.dumps({"services": self.services}), "")
        if args[0] == "ps":
            return Proc(0, "\n".join(json.dumps(c) for c in self.containers), "")
        if args[:2] == ("exec", "-T"):
            service, command = args[2], args[3:]
            if command[:3] in (("airflow", "dags", "pause"), ("airflow", "dags", "unpause")):
                return self._schedule(command[2], command[3])
            self.calls.append((service, command))
            return self.on_exec(service, command)
        raise DockerError(f"unexpected docker compose {' '.join(args)}")

    def _schedule(self, action: str, dag_id: str) -> Proc:
        self.scheduling.append(f"{action} {dag_id}")
        if (dag_id in self.active_dags) == (action == "unpause"):
            return Proc(0, "[]", "")  # nothing to change
        self.active_dags ^= {dag_id}
        return Proc(0, json.dumps([{"dag_id": dag_id, "is_paused": action == "unpause"}]), "")


@pytest.fixture
def ctx(tmp_path: Path) -> Ctx:
    workdir, fixtures = tmp_path / "work", tmp_path / "fixtures"
    workdir.mkdir()
    fixtures.mkdir()
    return Ctx(workdir=workdir, fixtures=fixtures, compose=FakeCompose(workdir))
