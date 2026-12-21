"""Mission and pack formats (schema_version 1). Unknown fields are errors."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

Guidance = Literal["guided", "semi", "free", "incident"]
GUIDANCE_MARK = {"guided": "G", "semi": "S", "free": "L", "incident": "I"}
GUIDANCE_LABEL = {"guided": "guiado", "semi": "semi-guiado", "free": "libre",
                  "incident": "incidente"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Check(BaseModel):
    """One check: `type` picks the function, every other key is its parameter."""

    model_config = ConfigDict(extra="allow")
    type: str
    title: str | None = None  # what the learner sees; defaults to one built by the check

    @property
    def params(self) -> dict[str, Any]:
        return dict(self.model_extra or {})


class Step(Strict):
    title: str
    explain: str
    checks: list[Check] = Field(min_length=1)


class Reading(Strict):
    title: str
    url: str


class Mission(Strict):
    schema_version: Literal[1] = 1
    id: str
    title: str
    level: int = Field(ge=1, le=5)
    track: str
    guidance: Guidance
    minutes: int = Field(gt=0)
    workspace: Literal["lab", "project"] = "lab"
    folder: str | None = None  # project folder shared by several missions (milestones)
    builds_on: list[str] = []  # missions whose code this one reuses (ids in the same pack)
    lesson: str | None = None  # topic for `dagslab learn`
    goal: str
    rules: list[str] = []
    steps: list[Step] = []       # guided missions
    criteria: list[Check] = []   # semi-guided, free and incident missions
    hints: list[str] = Field(default=[], max_length=3)
    reading: list[Reading] = []
    expected: str = ""

    @field_validator("id")
    @classmethod
    def _kebab(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"id must be kebab-case: {v!r}")
        return v

    @model_validator(mode="after")
    def _shape(self) -> "Mission":
        if self.guidance == "guided" and not self.steps:
            raise ValueError("a guided mission needs steps")
        if self.guidance != "guided" and not self.criteria:
            raise ValueError("a non-guided mission needs criteria")
        return self

    def all_checks(self) -> list[Check]:
        return [c for s in self.steps for c in s.checks] + list(self.criteria)


class Track(Strict):
    id: str
    title: str


class PackManifest(Strict):
    name: str
    version: str
    description: str
    authors: list[str]
    license: str = "MIT"
    tracks: list[Track]
    order: list[str] = []  # mission ids in curriculum order (default: file order)

    @field_validator("name")
    @classmethod
    def _kebab(cls, v: str) -> str:
        if not ID_RE.match(v):
            raise ValueError(f"pack name must be kebab-case: {v!r}")
        return v
