"""Load packs: the bundled packs plus installed packs in <data_dir>/packs."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import ValidationError

from .models import Mission, PackManifest
from .paths import BUNDLED_PACKS, BUNDLED_PACKS_DIR, packs_dir


class LoadError(Exception):
    pass


@dataclass
class LoadedMission:
    mission: Mission
    pack: Pack
    source: Path

    @property
    def id(self) -> str:
        return self.mission.id

    @property
    def global_id(self) -> str:
        return f"{self.pack.name}/{self.mission.id}"

    @property
    def fixtures(self) -> Path:
        return self.pack.root / "fixtures" / self.mission.id

    @property
    def solution(self) -> Path:
        return self.pack.root / "solutions" / self.mission.id


@dataclass
class Pack:
    root: Path
    manifest: PackManifest
    missions: list[LoadedMission] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.manifest.name

    def track_title(self, track: str) -> str:
        return next((t.title for t in self.manifest.tracks if t.id == track), track)


def _load_yaml(path: Path) -> dict:
    try:
        data = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        raise LoadError(f"{path}: invalid YAML: {e}") from e
    if not isinstance(data, dict):
        raise LoadError(f"{path}: expected a mapping")
    return data


def load_pack(root: Path) -> Pack:
    mpath = root / "pack.yaml"
    if not mpath.is_file():
        raise LoadError(f"{root}: no pack.yaml")
    try:
        manifest = PackManifest(**_load_yaml(mpath))
    except ValidationError as e:
        raise LoadError(f"{mpath}: {e}") from e
    pack = Pack(root, manifest)
    tracks = {t.id for t in manifest.tracks}
    seen: set[str] = set()
    for f in sorted((root / "missions").rglob("*.yaml")):
        try:
            m = Mission(**_load_yaml(f))
        except (LoadError, ValidationError) as e:
            pack.errors.append(f"{f.relative_to(root)}: {e}")
            continue
        if f.stem != m.id:
            pack.errors.append(f"{f.relative_to(root)}: file name must be {m.id}.yaml")
        elif m.id in seen:
            pack.errors.append(f"{f.relative_to(root)}: duplicate id {m.id}")
        elif m.track not in tracks:
            pack.errors.append(f"{f.relative_to(root)}: unknown track {m.track}")
        else:
            seen.add(m.id)
            pack.missions.append(LoadedMission(m, pack, f))
    if manifest.order:
        rank = {mid: i for i, mid in enumerate(manifest.order)}
        pack.missions.sort(key=lambda lm: rank.get(lm.id, len(rank)))
    else:
        track_rank = {t.id: i for i, t in enumerate(manifest.tracks)}
        pack.missions.sort(key=lambda lm: (track_rank[lm.mission.track], lm.mission.level))
    return pack


def load_all(extra: list[Path] | None = None) -> tuple[list[Pack], list[str]]:
    roots = [BUNDLED_PACKS_DIR / name for name in BUNDLED_PACKS]
    installed = packs_dir()
    if installed.is_dir():
        roots += sorted(p for p in installed.iterdir() if (p / "pack.yaml").is_file())
    roots += list(extra or [])
    packs, errors = [], []
    for r in roots:
        try:
            p = load_pack(r)
        except LoadError as e:
            errors.append(str(e))
            continue
        packs.append(p)
        errors += [f"{p.name}: {e}" for e in p.errors]
    errors += id_conflicts(packs)
    return packs, errors


def id_conflicts(packs: list[Pack]) -> list[str]:
    """Mission ids used by more than one pack: the bare id would only reach the first one."""
    owners: dict[str, list[str]] = {}
    for p in packs:
        for lm in p.missions:
            owners.setdefault(lm.id, []).append(p.name)
    return [f"id repetido {mid!r} en {', '.join(names)}: usa <pack>/{mid}"
            for mid, names in owners.items() if len(names) > 1]


def find(packs: list[Pack], ref: str) -> LoadedMission | None:
    """Find by `pack/id` or bare `id` (first match)."""
    for p in packs:
        for lm in p.missions:
            if ref in (lm.id, lm.global_id):
                return lm
    return None
