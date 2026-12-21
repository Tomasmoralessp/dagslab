"""Where the learner works.

- `lab` missions share one Airflow project: ~/dagslab-work/lab/ (the stack written in the
  first mission, growing over time).
- `project` missions get their own repo: ~/dagslab-work/projects/<mission-id>/.

Starting a mission copies the pack's `fixtures/<id>/start/` tree (input data, a DAG to
refactor...) into the working directory, never overwriting the learner's files.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from .loader import LoadedMission
from .paths import work_dir


def mission_dir(lm: LoadedMission) -> Path:
    if lm.mission.workspace == "lab":
        return work_dir() / "lab"
    return work_dir() / "projects" / (lm.mission.folder or lm.id)


def prepare(lm: LoadedMission) -> tuple[Path, list[Path]]:
    target = mission_dir(lm)
    target.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    start = lm.fixtures / "start"
    if start.is_dir():
        for src in sorted(start.rglob("*")):
            if src.is_dir():
                continue
            dst = target / src.relative_to(start)
            if dst.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            created.append(dst)
    return target, created
