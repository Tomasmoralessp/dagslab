"""User-level locations. Overridable with env vars (used by tests and `validate`)."""

from __future__ import annotations

import os
from pathlib import Path

BUNDLED_PACKS_DIR = Path(__file__).parent / "packs"
BUNDLED_PACKS = ("core", "data-transform", "data-lake")  # curriculum order
CORE_PACK_DIR = BUNDLED_PACKS_DIR / "core"
LESSONS_DIR = Path(__file__).parent / "lessons"


def data_dir() -> Path:
    env = os.environ.get("DAGSLAB_DATA_DIR")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "dagslab"


def work_dir() -> Path:
    env = os.environ.get("DAGSLAB_WORK_DIR")
    return Path(env) if env else Path.home() / "dagslab-work"


def packs_dir() -> Path:
    return data_dir() / "packs"


def progress_file() -> Path:
    return data_dir() / "progress.json"
