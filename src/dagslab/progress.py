"""Progress per mission, stored as JSON in <data_dir>/progress.json."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date

from .paths import progress_file


@dataclass
class MissionProgress:
    status: str = "new"  # new | started | passed
    hints: int = 0
    best_steps: int = 0
    assisted: bool = False
    runs: int = 0
    passed_on: str | None = None


@dataclass
class Progress:
    current: str | None = None
    missions: dict[str, MissionProgress] = field(default_factory=dict)

    @classmethod
    def load(cls) -> "Progress":
        f = progress_file()
        if not f.is_file():
            return cls()
        raw = json.loads(f.read_text())
        return cls(current=raw.get("current"),
                   missions={k: MissionProgress(**v) for k, v in raw.get("missions", {}).items()})

    def save(self) -> None:
        f = progress_file()
        f.parent.mkdir(parents=True, exist_ok=True)
        data = {"current": self.current,
                "missions": {k: asdict(v) for k, v in self.missions.items()}}
        f.write_text(json.dumps(data, indent=2))

    def get(self, gid: str) -> MissionProgress:
        return self.missions.setdefault(gid, MissionProgress())

    def peek(self, gid: str) -> MissionProgress:
        return self.missions.get(gid, MissionProgress())

    def record_run(self, gid: str, passed: bool, steps: int) -> None:
        mp = self.get(gid)
        mp.runs += 1
        mp.best_steps = max(mp.best_steps, steps)
        if passed and mp.status != "passed":
            mp.status = "passed"
            mp.passed_on = date.today().isoformat()
        elif mp.status == "new":
            mp.status = "started"
