"""Rendering for the command line: everything the learner sees, separate from the commands.

Mission texts, check titles, logs, diffs and paths come from outside, so they are always
put in `Text` objects and never parsed as Rich markup: a log line with `[/foo]` or `[red]`
must come out exactly as it is.
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import TracebackType
from typing import Any, ClassVar

from pygments.token import (  # type: ignore[import-untyped]
    Comment,
    Keyword,
    Name,
    Number,
    Operator,
    String,
)
from rich.console import (
    Console,
    ConsoleOptions,
    Group,
    JustifyMethod,
    RenderableType,
    RenderResult,
)
from rich.markdown import CodeBlock, Heading, Markdown
from rich.panel import Panel
from rich.progress import Progress as LiveProgress
from rich.progress import SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.rule import Rule
from rich.style import Style
from rich.syntax import ANSISyntaxTheme, Syntax
from rich.table import Column, Table
from rich.text import Text
from rich.theme import Theme

from .banner import BLUE, GRAY, logo
from .checks.engine import CheckResult, Report, title_of
from .loader import LoadedMission, Pack, find
from .models import GUIDANCE_LABEL, GUIDANCE_MARK, Mission
from .progress import Progress

# Same mid-tones as scriptlab: enough contrast on light and on dark backgrounds.
GREEN = "#388e40"
RED = "#d04f4f"
AMBER = "#9b7815"
TEAL = "#1b8c80"
VIOLET = "#896ad6"
ORANGE = "#b46b23"

TEXT_WIDTH = 100  # panels and tables
READ_WIDTH = 88   # lessons

STATUS = {"new": ("○", GRAY), "started": ("◐", AMBER), "passed": ("●", GREEN)}
HINT_NAMES = ("Empujón", "Herramientas", "Esqueleto")

# Rich's defaults paint inline code on a black background, a dark slab in light terminals.
THEME = Theme({
    "markdown.code": Style(color=TEAL, bold=True),
    "markdown.h1": Style(color=BLUE, bold=True),
    "markdown.h2": Style(color=BLUE, bold=True),
    "markdown.h3": Style(bold=True),
    "markdown.list": Style(),
    "markdown.item.bullet": Style(color=GRAY),
    "markdown.item.number": Style(color=GRAY),
    "markdown.block_quote": Style(color=GRAY),
    "markdown.table.border": Style(color=GRAY),
    "markdown.table.header": Style(bold=True),
    "markdown.link": Style(color=BLUE),
    "markdown.link_url": Style(color=BLUE, underline=True),
})

CODE_THEME = ANSISyntaxTheme({
    Comment: Style(color=GRAY, italic=True),
    Keyword: Style(color=VIOLET, bold=True),
    Name.Decorator: Style(color=ORANGE),
    Name.Function: Style(color=BLUE),
    Name.Class: Style(color=BLUE, bold=True),
    Name.Builtin: Style(color=TEAL),
    Name.Tag: Style(color=BLUE),
    Name.Attribute: Style(color=BLUE),
    String: Style(color=GREEN),
    Number: Style(color=ORANGE),
    Operator.Word: Style(color=VIOLET, bold=True),
})


def make_console(**kwargs: Any) -> Console:
    return Console(highlight=False, emoji=False, theme=THEME, **kwargs)


# -- small pieces -------------------------------------------------------------------

def clean(text: str) -> str:
    """External text without ANSI codes or other control characters."""
    return Text.from_ansi(text).plain


def tilde(path: Path) -> str:
    try:
        return f"~/{path.relative_to(Path.home())}"
    except ValueError:
        return str(path)


def fmt_minutes(minutes: int) -> str:
    if minutes < 120:
        return f"{minutes} min"
    hours, rest = divmod(minutes, 60)
    return f"{hours} h {rest}" if rest else f"{hours} h"


def fmt_seconds(seconds: float) -> str:
    if seconds < 1:
        return "menos de 1 s"
    if round(seconds) < 60:
        return f"{seconds:.0f} s"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest:02d} s"


def bar(done: int, total: int, width: int = 10) -> Text:
    """Uses two different characters, so that it also reads without colour."""
    filled = round(width * done / total) if total else 0
    if 0 < done < total:
        filled = min(max(filled, 1), width - 1)
    return Text.assemble(("█" * filled, GREEN), ("░" * (width - filled), GRAY))


def reflow(text: str) -> str:
    """Join lines that the author wrapped by hand, so that they fit any width. A short line,
    an indented one or a list item keeps its own line."""
    out: list[str] = []
    previous = ""
    for line in text.strip().split("\n"):
        wrapped = len(previous) >= 60 and not previous.startswith((" ", "\t"))
        own_line = not line.strip() or re.match(r"\s|[-*•|]\s|\d+[.)]\s", line)
        if wrapped and not own_line:
            out[-1] = f"{out[-1].rstrip()} {line}"
        else:
            out.append(line)
        previous = line
    return "\n".join(out)


def prose(text: str) -> Text:
    """Author text with its `code` highlighted (the backticks stay: they read without colour)."""
    out = Text(reflow(text))
    out.highlight_regex(r"`[^`\n]+`", TEAL)
    return out


def print_indented(console: Console, text: str, indent: str = "  ") -> None:
    """Prose wrapped by words, and its indented lines (commands, code) whole, with nothing
    around them: no borders and no trailing spaces, so that they can be copied."""
    for line in prose(text).split("\n", allow_blank=True):
        if line.plain.startswith((" ", "\t")):
            console.print(Text(indent).append_text(line), soft_wrap=True)
            continue
        for part in line.wrap(console, _width(console) - len(indent)) or [Text()]:
            part.rstrip()
            console.print(Text(indent).append_text(part) if part else part, soft_wrap=True)


def bullets(items: Iterable[Text]) -> Table:
    grid = Table.grid(padding=(0, 1))
    grid.add_column(style=GRAY, no_wrap=True)
    grid.add_column(overflow="fold")
    for item in items:
        grid.add_row("•", item)
    return grid


def _panel(body: RenderableType, title: str, color: str) -> Panel:
    return Panel(body, title=Text(title, style=f"bold {color}"), title_align="left",
                 border_style=color, padding=(0, 1), width=None)


def _width(console: Console, limit: int = TEXT_WIDTH) -> int:
    return min(console.width, limit)


def status_mark(prog: Progress, lm: LoadedMission) -> Text:
    mp = prog.peek(lm.global_id)
    return Text.assemble(STATUS.get(mp.status, STATUS["new"]), ("◆", AMBER) if mp.assisted else " ")


def facts(lm: LoadedMission) -> str:
    m = lm.mission
    return f"{GUIDANCE_LABEL[m.guidance]} · nivel {m.level} · ~{fmt_minutes(m.minutes)}"


# -- curriculum ---------------------------------------------------------------------

def passed(prog: Progress, missions: Iterable[LoadedMission]) -> int:
    return sum(prog.peek(lm.global_id).status == "passed" for lm in missions)


def ref_of(packs: list[Pack], lm: LoadedMission) -> str:
    """What to type to reach a mission: its id, or pack/id when another pack shadows it."""
    return lm.id if find(packs, lm.id) is lm else lm.global_id


def next_mission(packs: list[Pack], prog: Progress,
                 after: LoadedMission | None = None) -> LoadedMission | None:
    """First pending mission: the rest of the pack you are in, then the whole curriculum."""
    order = [lm for p in packs for lm in p.missions]
    if after is not None:
        order = after.pack.missions[after.pack.missions.index(after) + 1:] + order
    return next((lm for lm in order if lm is not after
                 and prog.peek(lm.global_id).status != "passed"), None)


def _print_tracks(console: Console, pack: Pack, prog: Progress, current: LoadedMission | None,
                  nxt: LoadedMission | None, show_all: bool) -> None:
    width = _width(console)
    ids = max(len(lm.id) for lm in pack.missions)
    empty = []
    for track in pack.manifest.tracks:
        missions = [lm for lm in pack.missions if lm.mission.track == track.id]
        if not missions:
            empty.append(track.title)
            continue
        done = passed(prog, missions)
        finished = done == len(missions)
        console.print(Text.assemble("  ", (track.title, "bold"), (f"  {done}/{len(missions)}", GRAY),
                                    (" ✓", GREEN) if finished else ""))
        if finished and not show_all and current not in missions:
            continue
        grid = Table.grid(padding=(0, 1), expand=True)
        grid.add_column(width=1)
        grid.add_column(width=2, no_wrap=True)
        grid.add_column(width=2, no_wrap=True)
        grid.add_column(width=ids, no_wrap=True)
        grid.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
        grid.add_column(width=6, no_wrap=True, justify="right")
        for lm in missions:
            here = lm is current
            pointer = ("▶", BLUE) if here else (("→", BLUE) if lm is nxt else "")
            m = lm.mission
            grid.add_row(Text.assemble(pointer), status_mark(prog, lm),
                         Text(f"{GUIDANCE_MARK[m.guidance]}{m.level}", style=GRAY),
                         Text(lm.id, style=f"bold {BLUE}" if here else ""),
                         Text(m.title, style=GRAY), Text(fmt_minutes(m.minutes), style=GRAY))
        console.print(grid, width=width)
    if empty:
        console.print(Text(f"  En preparación: {', '.join(empty)}", style=GRAY), width=width)


def _pack_row(pack: Pack, prog: Progress, name_width: int, opened: bool) -> Table:
    total, done = len(pack.missions), passed(prog, pack.missions)
    row = Table.grid(padding=(0, 1), expand=True)
    row.add_column(width=1)
    row.add_column(width=name_width, no_wrap=True)
    row.add_column(ratio=1, no_wrap=True, overflow="ellipsis")
    row.add_column(no_wrap=True)
    row.add_column(no_wrap=True, justify="right", min_width=5)
    marker = Text("▾" if opened else ("✓" if total and done == total else "▸"),
                  style=GREEN if total and done == total else GRAY)
    row.add_row(marker, Text(pack.name, style=f"bold {BLUE}" if total else GRAY),
                Text(pack.manifest.description, style=GRAY),
                bar(done, total) if total else "",
                Text(f"{done}/{total}", style="bold") if total
                else Text("en preparación", style=GRAY))
    return row


def print_curriculum(console: Console, packs: list[Pack], prog: Progress, *,
                     only: str | None = None, show_all: bool = False) -> None:
    current = find(packs, prog.current) if prog.current else None
    nxt = next_mission(packs, prog, current)
    missions = [lm for p in packs for lm in p.missions]
    width = _width(console)
    done = passed(prog, missions)
    console.print(Text.assemble(("dagslab  ", "bold"), bar(done, len(missions), 20),
                                (f"  {done}/{len(missions)}", "bold"),
                                (" misiones superadas", GRAY)))
    name_width = max((len(p.name) for p in packs), default=0)
    folded, was_open = False, True
    for pack in packs:
        if only not in (None, pack.name):
            continue
        active = (current in pack.missions or nxt in pack.missions
                  or any(prog.peek(lm.global_id).status == "started" for lm in pack.missions)
                  or 0 < passed(prog, pack.missions) < len(pack.missions))
        opened = bool(pack.missions) and (show_all or only is not None or active)
        folded |= bool(pack.missions) and not opened
        if opened or was_open:
            console.print()
        was_open = opened
        console.print(_pack_row(pack, prog, name_width, opened), width=width)
        if not opened:
            continue
        _print_tracks(console, pack, prog, current, nxt, show_all or only is not None)
    console.print()
    for label, lm in (("▶ actual     ", current), ("→ siguiente  ", nxt)):
        if lm is not None:
            console.print(Text.assemble((label, BLUE), (ref_of(packs, lm), "bold")))
    console.print(Text("○ nueva  ◐ empezada  ● superada  ◆ con la solución vista\n"
                       "G guiado  S semi-guiado  L libre  I incidente, con su nivel (1-5)",
                       style=GRAY))
    if folded:
        console.print(Text("Para abrir los packs plegados: dagslab list --all, "
                           "o --pack <nombre>", style=GRAY))


# -- home ---------------------------------------------------------------------------

def print_home(console: Console, packs: list[Pack], prog: Progress) -> None:
    console.print(logo(console.width))
    console.print()
    missions = [lm for p in packs for lm in p.missions]
    done = passed(prog, missions)
    table = Table.grid(padding=(0, 2))
    table.add_row("", Text("total", style="bold"), bar(done, len(missions), 20),
                  Text(f"{done}/{len(missions)} misiones", style="bold"))
    for pack in packs:
        if pack.missions:
            n = passed(prog, pack.missions)
            table.add_row("", pack.name, bar(n, len(pack.missions), 20),
                          Text(f"{n}/{len(pack.missions)}", style=GRAY))
    console.print(table)
    current = find(packs, prog.current) if prog.current else None
    working = current is not None and prog.peek(current.global_id).status != "passed"
    nxt = next_mission(packs, prog, current)
    info = Table.grid(padding=(0, 2))
    info.add_column(width=0)
    info.add_column(style=GRAY, no_wrap=True)
    info.add_column()

    def mission_row(label: str, lm: LoadedMission) -> None:
        info.add_row("", label, Text(lm.mission.title, style=f"bold {BLUE}"))
        info.add_row("", "", Text(f"{lm.global_id} · {facts(lm)}", style=GRAY))

    if working and current is not None:
        m, mp = current.mission, prog.peek(current.global_id)
        mission_row("ahora", current)
        if m.steps and mp.best_steps < len(m.steps):
            info.add_row("", "paso", Text(f"{mp.best_steps + 1}/{len(m.steps)}  "
                                          f"{m.steps[mp.best_steps].title}"))
        info.add_row("", "sigue con", Text("dagslab show · dagslab check · dagslab hint", style="bold"))
        if nxt is not None:
            info.add_row("", "después", Text(ref_of(packs, nxt), style=GRAY))
    elif nxt is not None:
        if current is not None:
            info.add_row("", "superada", Text(current.mission.title, style=GRAY))
        mission_row("siguiente", nxt)
        info.add_row("", "empieza con", Text(f"dagslab start {ref_of(packs, nxt)}", style="bold"))
    elif missions:
        info.add_row("", "", Text("Has superado todas las misiones.", style=f"bold {GREEN}"))
    console.print()
    console.print(info)
    console.print(Text("\n  dagslab list · dagslab learn · dagslab doctor · dagslab --help",
                       style=GRAY))


# -- one mission ----------------------------------------------------------------------

def _print_steps(console: Console, m: Mission, prog: Progress, gid: str) -> None:
    mp = prog.peek(gid)
    done = min(mp.best_steps, len(m.steps))
    console.print(Text.assemble(("PASOS ", f"bold {BLUE}"), (f"{done}/{len(m.steps)}", GRAY)))
    for i, step in enumerate(m.steps):
        if i < done:
            mark, style = "✓", GREEN
        elif i == done and mp.status == "started":
            mark, style = "▶", BLUE
        else:
            mark, style = "○", GRAY
        console.print(Text.assemble((f"{mark} ", style), (f"{i + 1}. {step.title}", "bold")))
        print_indented(console, step.explain, "     ")
        console.print()


def print_mission(console: Console, packs: list[Pack], lm: LoadedMission, prog: Progress,
                  folder: Path) -> None:
    m, mp, width = lm.mission, prog.peek(lm.global_id), _width(console)
    console.print(Text(m.title, style=f"bold {BLUE}"))
    console.print(Text(f"{lm.global_id} · {facts(lm)} · {lm.pack.track_title(m.track)}", style=GRAY))
    console.print()
    console.print(_panel(prose(m.goal), "OBJETIVO", TEAL), width=width)
    if m.rules:
        console.print(_panel(bullets(prose(r) for r in m.rules), "REGLAS", AMBER), width=width)
    if m.steps:
        console.print()
        _print_steps(console, m, prog, lm.global_id)
    else:
        # some checks run twice (before and after a repeated run): name them once
        titles = dict.fromkeys(title_of(c) for c in m.criteria)
        console.print(_panel(bullets(Text(t) for t in titles), "CRITERIOS DE ACEPTACIÓN", BLUE),
                      width=width)
        console.print()
    if m.expected.strip():
        console.print(Text("RESULTADO ESPERADO", style=f"bold {GREEN}"))
        for line in m.expected.strip("\n").split("\n"):
            console.print(Text(f"  {line}"), soft_wrap=True)
        console.print()
    if m.reading:
        console.print(Text("PARA LEER", style=f"bold {VIOLET}"))
        for r in m.reading:
            console.print(Text(f"• {r.title}"))
            console.print(Text.assemble("  ", (r.url, BLUE)), soft_wrap=True)
    foot = Table.grid(padding=(0, 2))
    foot.add_column(style=GRAY, no_wrap=True)
    foot.add_column(overflow="fold")
    foot.add_row("carpeta", Text(tilde(folder), style="bold"))
    if m.builds_on:
        deps = Text()
        for dep in m.builds_on:
            other = find(packs, f"{lm.pack.name}/{dep}")
            deps.append(", " if deps else "")
            deps.append(dep)
            if other is not None and prog.peek(other.global_id).status == "passed":
                deps.append(" ✓", style=GREEN)
        foot.add_row("parte de", deps)
    if m.lesson:
        foot.add_row("lección", Text(f"dagslab learn {m.lesson}"))
    if m.hints:
        foot.add_row("pistas", Text(f"{min(mp.hints, len(m.hints))}/{len(m.hints)} vistas · dagslab hint"))
    console.print()
    console.print(foot)


def print_hints(console: Console, hints: Sequence[str], shown: int) -> None:
    for i, hint in enumerate(hints[:shown]):
        name = f". {HINT_NAMES[i]}" if i < len(HINT_NAMES) else ""
        console.print(Text(f"PISTA {i + 1}{name}",
                           style=f"bold {VIOLET}" if i == shown - 1 else f"bold {GRAY}"))
        print_indented(console, hint)
        console.print()


# -- check results ------------------------------------------------------------------------

DIFF_HEADER = re.compile(r"^--- .*\n\+\+\+ .*\n(?=@@ )", re.M)
DIFF_LIMIT = 20  # checks/library.py cuts diffs at this many lines, headers included
HUNK = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def split_diff(detail: str) -> tuple[str, list[str]]:
    """The explanation and the lines of the unified diff after it (empty if there is none)."""
    m = DIFF_HEADER.search(detail)
    if m is None:
        return detail, []
    return detail[:m.start()].rstrip("\n"), detail[m.end():].split("\n")


def diff_view(lines: list[str]) -> Group:
    """Expected lines in green and the learner's in red, whatever their sign."""
    grid = Table.grid(padding=(0, 1))
    grid.add_column(no_wrap=True)
    grid.add_column(overflow="fold")
    styles = {"-": GREEN, "+": RED}
    for line in lines:
        hunk = HUNK.match(line)
        if hunk:
            grid.add_row("", Text(f"línea {hunk[1]} de lo esperado, {hunk[2]} de la tuya",
                                  style=f"italic {GRAY}"))
            continue
        sign, body = line[:1], line[1:]
        style = styles.get(sign, GRAY)
        grid.add_row(Text(sign, style=f"bold {style}"), Text(body, style=style))
    legend = Text.assemble(("- ", f"bold {GREEN}"), ("se esperaba y no está en tu salida", GREEN),
                           "\n", ("+ ", f"bold {RED}"), ("está en tu salida y no se esperaba", RED),
                           "\n")
    parts: list[RenderableType] = [legend, grid]
    if len(lines) + 2 >= DIFF_LIMIT:
        parts.append(Text("\nEl diff se corta aquí: puede haber más diferencias.", style=GRAY))
    return Group(*parts)


def print_detail(console: Console, detail: str) -> None:
    """Why a check failed. No side borders, so that it can be copied. After a line ending in
    a colon comes program output (a traceback, SQL): it is printed verbatim."""
    width = _width(console)
    explanation, diff = split_diff(clean(detail).strip("\n"))
    console.print(Rule(Text("qué ha fallado", style=RED), align="left", style=RED), width=width)
    verbatim = False
    for line in explanation.split("\n"):
        if verbatim or line.startswith((" ", "\t")):
            console.print(Text(line), soft_wrap=True)
        else:
            console.print(Text(line), width=width)
            verbatim = line.endswith(":")
    if diff:
        console.print()
        console.print(diff_view(diff), width=width)
    console.print(Rule(style=RED), width=width)


@dataclass
class CheckView:
    """Prints each check as it finishes. On an interactive terminal, a live line below shows
    the one that is running; anywhere else only the results are written."""

    console: Console
    mission: Mission
    started: float = field(default_factory=time.monotonic)

    def __post_init__(self) -> None:
        groups = ([(s.title, s.checks) for s in self.mission.steps] if self.mission.steps
                  else [("", self.mission.criteria)])
        self._plan = [(i, title, clean(title_of(c)))
                      for i, (title, checks) in enumerate(groups, 1) for c in checks]
        self._done = 0
        self._step = 0
        self._last = self.started
        self._live = LiveProgress(
            SpinnerColumn(style=BLUE),
            TextColumn("{task.completed:.0f}/{task.total:.0f}", style=GRAY),
            TextColumn("{task.fields[title]}", markup=False,
                       table_column=Column(ratio=1, no_wrap=True, overflow="ellipsis")),
            TimeElapsedColumn(),
            console=self.console, transient=True, expand=True,
            disable=not self.console.is_interactive)
        self._task = self._live.add_task("", total=len(self._plan), title=self._running())

    def _running(self) -> str:
        return self._plan[self._done][2] if self._done < len(self._plan) else ""

    @property
    def elapsed(self) -> float:
        return time.monotonic() - self.started

    def __enter__(self) -> CheckView:
        self._live.start()
        return self

    def __exit__(self, kind: type[BaseException] | None, value: BaseException | None,
                 tb: TracebackType | None) -> None:
        self._live.stop()

    def on_check(self, _step: str, result: CheckResult) -> None:
        now = time.monotonic()
        number, title, _ = self._plan[self._done]
        if number != self._step:
            self._step = number
            if self.mission.steps:
                self.console.print(Text(f"{number}. {title}", style="bold"))
        self._print_result(result, now - self._last)
        self._last = now
        self._done += 1
        self._live.update(self._task, completed=self._done, refresh=True,
                          title="" if result.ok is False else self._running())

    def _print_result(self, result: CheckResult, seconds: float) -> None:
        row = Table.grid(padding=(0, 1))
        row.add_column(width=1)
        row.add_column(no_wrap=True)
        row.add_column(overflow="fold")
        title = Text(clean(result.title), style="" if result.ok else f"bold {RED}")
        if seconds >= 1:
            title.append(f"  {fmt_seconds(seconds)}", style=f"not bold {GRAY}")
        row.add_row("", Text("✓", style=GREEN) if result.ok else Text("✗", style=f"bold {RED}"), title)
        self.console.print(row)
        if not result.ok and result.detail:
            print_detail(self.console, result.detail)

    def print_pending(self, report: Report) -> None:
        """What a failure left unchecked."""
        left = sum(c.ok is None for s in report.steps for c in s.checks)
        if not left:
            return
        if self.mission.steps:
            for i, step in enumerate(report.steps, 1):
                if all(c.ok is None for c in step.checks):
                    self.console.print(Text(f"· {i}. {step.title}", style=GRAY))
        self.console.print(Text(f"{left} check{'s' if left > 1 else ''} sin comprobar: "
                                "se para en el primer fallo.", style=GRAY))


def print_report(console: Console, lm: LoadedMission, report: Report) -> None:
    """A finished report, all at once (`dagslab validate`)."""
    view = CheckView(console, lm.mission)
    for step in report.steps:
        for result in step.checks:
            if result.ok is not None:
                view._last = time.monotonic()  # no timings: the checks ran earlier
                view.on_check(step.title, result)
    view.print_pending(report)


def print_check_header(console: Console, lm: LoadedMission) -> None:
    console.print(Rule(Text(lm.mission.title, style="bold"), style=BLUE), width=_width(console))


def print_outcome(console: Console, packs: list[Pack], lm: LoadedMission, report: Report,
                  prog: Progress, seconds: float) -> None:
    took = f" · {fmt_seconds(seconds)}"
    console.print()
    if report.passed:
        console.print(Text.assemble(("✓ Misión superada", f"bold {GREEN}"), (took, GRAY)))
        nxt = next_mission(packs, prog, lm)
        if nxt is not None:
            console.print(Text.assemble(("  siguiente  ", GRAY), nxt.mission.title))
            console.print(Text.assemble(("             ", ""),
                                        (f"dagslab start {ref_of(packs, nxt)}", "bold")))
        return
    if lm.mission.steps:
        count = f"{report.steps_passed}/{len(report.steps)} pasos superados"
    else:
        checks = [c for s in report.steps for c in s.checks]
        count = f"{sum(c.ok is True for c in checks)}/{len(checks)} checks superados"
    console.print(Text.assemble(("✗ ", f"bold {RED}"), (count, "bold"), (took, GRAY)))
    ideas = (["dagslab hint"] if lm.mission.hints else [])
    if lm.mission.lesson:
        ideas.append(f"dagslab learn {lm.mission.lesson}")
    failed = next((c for s in report.steps for c in s.checks if c.ok is False), None)
    if failed is not None and failed.detail.startswith("Docker: "):
        ideas.insert(0, "dagslab doctor")
    if ideas:
        console.print(Text(f"  ¿Atascado? {' · '.join(ideas)}", style=GRAY))


# -- lessons ----------------------------------------------------------------------------

@dataclass
class Lesson:
    topic: str
    title: str
    path: Path
    missions: list[LoadedMission]


def load_lessons(folder: Path, packs: list[Pack]) -> list[Lesson]:
    out = []
    for f in sorted(folder.glob("*.md")):
        first = next(iter(f.read_text().splitlines()), "")
        out.append(Lesson(f.stem, first.lstrip("# ") or f.stem, f,
                          [lm for p in packs for lm in p.missions if lm.mission.lesson == f.stem]))
    return out


def print_lessons(console: Console, lessons: list[Lesson], packs: list[Pack], prog: Progress) -> None:
    """Grouped under the track of the first mission that uses each one, in curriculum order."""
    groups: dict[str, list[Lesson]] = {}
    for pack in packs:
        for lm in pack.missions:
            for lesson in lessons:
                if lesson.missions and lesson.missions[0] is lm:
                    name = f"{pack.name} · {pack.track_title(lm.mission.track)}"
                    groups.setdefault(name, []).append(lesson)
    unused = [lesson for lesson in lessons if not lesson.missions]
    if unused:
        groups["Otras"] = unused
    name_width = max((len(lesson.topic) for lesson in lessons), default=0)
    for name, members in groups.items():
        console.print(Text(name, style=f"bold {BLUE}"))
        grid = Table.grid(padding=(0, 2))
        grid.add_column(width=0)
        grid.add_column(width=name_width, no_wrap=True)
        grid.add_column()
        for lesson in members:
            grid.add_row("", Text(lesson.topic, style="bold"), Text(lesson.title))
            if lesson.missions:
                used = Text(style=GRAY)
                for i, lm in enumerate(lesson.missions):
                    used.append("  " if i else "")
                    used.append_text(Text.assemble(STATUS.get(prog.peek(lm.global_id).status,
                                                              STATUS["new"]), f"\u00a0{lm.id}"))
                grid.add_row("", "", used)
        console.print(grid, width=_width(console))
        console.print()
    console.print(Text("dagslab learn <tema>, con --pager para leerla por páginas", style=GRAY))


class _LeftHeading(Heading):
    LEVEL_ALIGN: ClassVar[dict[str, JustifyMethod]] = {}


class _PlainCodeBlock(CodeBlock):
    """Code without background, borders or trailing spaces: it is there to be copied. Long
    lines are left whole, because a diagram wrapped by words is unreadable."""

    def __rich_console__(self, console: Console, options: ConsoleOptions) -> RenderResult:
        code = Syntax("", self.lexer_name, theme=CODE_THEME).highlight(str(self.text).rstrip())
        code.rstrip()
        lines = code.split("\n", allow_blank=True)
        fits = max(line.cell_len for line in lines) + 2 <= console.width
        for line in lines:
            if fits and line:
                line = Text("  ").append_text(line)
            yield from console.render(line, options.update(no_wrap=True, overflow="ignore"))


class LessonMarkdown(Markdown):
    elements = {**Markdown.elements, "heading_open": _LeftHeading,
                "fence": _PlainCodeBlock, "code_block": _PlainCodeBlock}


def print_lesson(console: Console, lesson: Lesson, packs: list[Pack], prog: Progress) -> None:
    # hyperlinks=False writes the URL too: not every terminal can open a hidden link
    console.print(LessonMarkdown(lesson.path.read_text(), hyperlinks=False),
                  width=_width(console, READ_WIDTH), crop=False)
    if not lesson.missions:
        return
    console.print()
    console.print(Rule(Text("para practicarlo", style=BLUE), align="left", style=GRAY),
                  width=_width(console, READ_WIDTH))
    grid = Table.grid(padding=(0, 1))
    for column in ({"width": 2}, {"no_wrap": True}, {}):
        grid.add_column(**column)
    for lm in lesson.missions:
        grid.add_row(status_mark(prog, lm), Text(ref_of(packs, lm), style="bold"),
                     Text(lm.mission.title, style=GRAY))
    console.print(grid)
    first = next((lm for lm in lesson.missions
                  if prog.peek(lm.global_id).status != "passed"), lesson.missions[0])
    console.print(Text(f"\ndagslab start {ref_of(packs, first)}", style=GRAY))


# -- solution and doctor ------------------------------------------------------------------

LEXERS = {".py": "python", ".yaml": "yaml", ".yml": "yaml", ".sql": "sql", ".sh": "bash",
          ".toml": "toml", ".json": "json", ".md": "markdown"}


def print_file(console: Console, name: str, path: Path) -> None:
    console.print(Rule(Text(name, style=f"bold {BLUE}"), align="left", style=GRAY),
                  width=_width(console))
    try:
        code = path.read_text()
    except UnicodeDecodeError:
        console.print(Text(f"(fichero binario, {path.stat().st_size} bytes)\n", style=GRAY))
        return
    lexer = "docker" if path.name.startswith("Dockerfile") else LEXERS.get(path.suffix, "text")
    text = Syntax("", lexer, theme=CODE_THEME).highlight(code)
    text.rstrip()
    console.print(text, soft_wrap=True)
    console.print()


@dataclass
class Probe:
    """One line of `doctor`. ok: True, False (dagslab cannot work), None (optional, missing)
    or "warn" (it works, but look at it)."""

    ok: bool | None | str
    name: str
    detail: str


PROBE_MARKS = {True: ("✓", GREEN), False: ("✗", f"bold {RED}"), None: ("·", GRAY),
               "warn": ("!", f"bold {AMBER}")}


def print_doctor(console: Console, sections: list[tuple[str, list[Probe]]], folder: Path) -> None:
    names = max(len(p.name) for _, probes in sections for p in probes)
    for title, probes in sections:
        console.print(Text(title, style=f"bold {BLUE}"))
        grid = Table.grid(padding=(0, 1))
        grid.add_column(width=1)
        grid.add_column(width=1)
        grid.add_column(width=names + 1, no_wrap=True)
        grid.add_column()
        for p in probes:
            grid.add_row("", Text(*PROBE_MARKS[p.ok]), Text(p.name),
                         Text(p.detail, style=RED if p.ok is False else GRAY))
        console.print(grid, width=_width(console))
        console.print()
    probes = [p for _, group in sections for p in group]
    failed, warned = (sum(p.ok == v for p in probes) for v in (False, "warn"))
    if failed:
        console.print(Text(f"✗ {failed} por arreglar antes de empezar", style=f"bold {RED}"))
    else:
        console.print(Text("✓ Todo listo", style=f"bold {GREEN}")
                      .append(f", con {warned} aviso(s)" if warned else "", style=GRAY))
    console.print(Text.assemble(("espacio de trabajo  ", GRAY), tilde(folder)), soft_wrap=True)
