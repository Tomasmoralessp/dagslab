"""Thin wrapper over `docker compose`, always run in the learner's project directory.

dagslab never starts or stops the learner's stack on its own during `check`: bringing it up
is part of what they practise. It only reads its state and runs commands inside it.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class DockerError(RuntimeError):
    pass


@dataclass
class Proc:
    code: int
    out: str
    err: str

    @property
    def ok(self) -> bool:
        return self.code == 0


def run(cmd: list[str], cwd: Path | None = None, stdin: str | None = None,
        timeout: int = 600) -> Proc:
    try:
        p = subprocess.run(cmd, cwd=cwd, input=stdin, capture_output=True, text=True,
                           timeout=timeout)
    except FileNotFoundError:
        raise DockerError(f"command not found: {cmd[0]}") from None
    except subprocess.TimeoutExpired:
        return Proc(124, "", f"timeout after {timeout}s: {' '.join(cmd)}")
    return Proc(p.returncode, p.stdout, p.stderr)


def docker_available() -> bool:
    return shutil.which("docker") is not None and run(["docker", "info"], timeout=20).ok


class Compose:
    def __init__(self, project_dir: Path, exec_service: str = "airflow-scheduler"):
        self.dir = project_dir
        self.exec_service = exec_service
        self._config: dict | None = None

    def cmd(self, *args: str, stdin: str | None = None, timeout: int = 600) -> Proc:
        return run(["docker", "compose", *args], cwd=self.dir, stdin=stdin, timeout=timeout)

    def config(self) -> dict:
        """Resolved compose file (env vars, anchors and merges applied)."""
        if self._config is None:
            p = self.cmd("config", "--format", "json", timeout=60)
            if not p.ok:
                raise DockerError(p.err.strip() or p.out.strip())
            self._config = json.loads(p.out)
        config: dict = self._config or {}
        return config

    def ps(self) -> list[dict]:
        p = self.cmd("ps", "--all", "--format", "json", timeout=60)
        if not p.ok:
            raise DockerError(p.err.strip())
        text = p.out.strip()
        if not text:
            return []
        if text.startswith("["):
            containers: list[dict] = json.loads(text)
            return containers
        return [json.loads(line) for line in text.splitlines() if line.strip()]

    def exec(self, *args: str, stdin: str | None = None, service: str | None = None,
             timeout: int = 600) -> Proc:
        return self.cmd("exec", "-T", service or self.exec_service, *args, stdin=stdin,
                        timeout=timeout)

    def airflow(self, *args: str, timeout: int = 600) -> Proc:
        return self.exec("airflow", *args, timeout=timeout)

    def airflow_json(self, *args: str, timeout: int = 120) -> Any:
        p = self.airflow(*args, "-o", "json", timeout=timeout)
        if not p.ok:
            raise DockerError((p.err or p.out).strip()[-800:])
        return parse_json_tail(p.out)


def parse_json_tail(text: str) -> Any:
    """Airflow prints log lines (which may contain brackets) before the JSON document:
    try each line that opens a JSON value, from the last one up."""
    lines = text.splitlines()
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].lstrip()[:1] in "[{":
            try:
                return json.loads("\n".join(lines[i:]))
            except json.JSONDecodeError:
                continue
    if not text.strip():
        return []
    raise DockerError(f"respuesta inesperada de airflow: {text.strip()[-300:]}")
