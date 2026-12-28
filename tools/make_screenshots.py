"""Regenerate docs/images/cli-*.svg from the real CLI: python tools/make_screenshots.py

It runs each command in a temporary home with an invented progress, so nothing of yours is
read or shown. It needs Docker running (no stack is started) and, for `doctor` to come out
clean, port 8080 free.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
from pathlib import Path

import typer
from rich.terminal_theme import MONOKAI

from dagslab import cli, ui
from dagslab.paths import CORE_PACK_DIR

IMAGES = Path(__file__).parents[1] / "docs" / "images"
WIDTH = 100
FIRST = "stack-from-scratch"
PROGRESS = {
    "current": "core/daily-partitions",
    "missions": {
        "core/stack-from-scratch": {"status": "passed", "best_steps": 7, "runs": 9},
        "core/first-taskflow": {"status": "passed", "best_steps": 4, "runs": 3},
        "core/daily-partitions": {"status": "started", "best_steps": 2, "runs": 2},
    },
}


def shoot(name: str, args: list[str]) -> None:
    # Not interactive: the live line of `check` would be recorded as well
    cli.console = ui.make_console(record=True, width=WIDTH, force_terminal=True,
                                  force_interactive=False, color_system="truecolor",
                                  file=io.StringIO())
    with contextlib.suppress(typer.Exit):
        cli.app(args, standalone_mode=False)
    command = " ".join(["dagslab", *args])
    cli.console.save_svg(str(IMAGES / f"cli-{name}.svg"), title=command, theme=MONOKAI,
                         unique_id=f"dagslab-{name}")
    print(f"cli-{name}.svg  {command}")


def broken_stack(lab: Path) -> None:
    """The reference stack with the wrong executor, to show a failing check."""
    shutil.copytree(CORE_PACK_DIR / "solutions" / FIRST, lab, dirs_exist_ok=True)
    for folder in ("dags", "data"):
        (lab / folder).mkdir(exist_ok=True)
    if not (lab / ".env").exists():
        shutil.copy(lab / "env.example", lab / ".env")
    compose = lab / "docker-compose.yaml"
    text = compose.read_text()
    broken = text.replace("LocalExecutor", "CeleryExecutor")
    if broken == text:
        raise SystemExit(f"{compose}: nothing to break, update broken_stack()")
    compose.write_text(broken)


def main() -> None:
    # docker finds its context and plugins in the real home
    os.environ.setdefault("DOCKER_CONFIG", str(Path.home() / ".docker"))
    os.environ.pop("NO_COLOR", None)
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        os.environ["HOME"] = tmp
        os.environ["DAGSLAB_WORK_DIR"] = str(home / "dagslab-work")
        data = home / "data"
        os.environ["DAGSLAB_DATA_DIR"] = str(data)
        data.mkdir()
        progress = data / "progress.json"
        progress.write_text(json.dumps(PROGRESS))
        shoot("home", [])
        shoot("list", ["list"])
        shoot("doctor", ["doctor"])
        shoot("show", ["show", "first-taskflow"])
        broken_stack(home / "dagslab-work" / "lab")
        progress.unlink()
        shoot("check", ["check", FIRST])


if __name__ == "__main__":
    main()
