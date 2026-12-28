"""The coloured ASCII logo: a flask holding a small DAG, then the wordmark."""

from __future__ import annotations

from rich.text import Text

from . import AIRFLOW_VERSION, __version__

# Mid-tones that stay readable on light and dark terminals. Whatever has no colour here
# uses the terminal's own foreground.
BLUE = "#2f8cff"
GRAY = "#7d7d7d"
PLAIN = ""

LOGO_WIDTH = 76

# Each flask line is a list of (text, style) pieces, 13 cells wide.
_N = ("●", BLUE)   # a node
_O = ("○", PLAIN)  # an upstream node
_F = lambda s: (s, GRAY)  # noqa: E731  frame
_E = lambda s: (s, BLUE)  # noqa: E731  edges

FLASK: list[list[tuple[str, str]]] = [
    [_F("    ╭───╮    ")],
    [_F("    │ "), _O, _F(" │    ")],
    [_F("   ╱  "), _E("↓"), _F("  ╲   ")],
    [_F("  ╱   "), _N, _F("   ╲  ")],
    [_F(" ╱  "), _E("↙"), ("   ", ""), _E("↘"), _F("  ╲ ")],
    [_F("╰─"), _N, _E("···"), _O, _E("···"), _N, _F("─╯")],
]

DAGS = [
    "██████╗  █████╗  ██████╗ ███████╗",
    "██╔══██╗██╔══██╗██╔════╝ ██╔════╝",
    "██║  ██║███████║██║  ███╗███████╗",
    "██║  ██║██╔══██║██║   ██║╚════██║",
    "██████╔╝██║  ██║╚██████╔╝███████║",
    "╚═════╝ ╚═╝  ╚═╝ ╚═════╝ ╚══════╝",
]
LAB = [
    "██╗      █████╗ ██████╗ ",
    "██║     ██╔══██╗██╔══██╗",
    "██║     ███████║██████╔╝",
    "██║     ██╔══██║██╔══██╗",
    "███████╗██║  ██║██████╔╝",
    "╚══════╝╚═╝  ╚═╝╚═════╝ ",
]


def logo(width: int = 80) -> Text:
    """The full logo, or two plain lines when the terminal is too narrow for it."""
    versions = f"v{__version__} · Airflow {AIRFLOW_VERSION}"
    out = Text()
    if width < LOGO_WIDTH:
        out.append("dags", style="bold")
        out.append("lab", style=f"bold {BLUE}")
        out.append(f"\n{versions}", style=GRAY)
        return out
    for i in range(6):
        for piece, style in FLASK[i]:
            out.append(piece, style=style)
        out.append("   ")
        out.append(DAGS[i], style="bold")
        out.append(LAB[i], style=f"bold {BLUE}")
        if i == 5:
            out.append("▁▁▁", style=f"bold {GRAY}")
        out.append("\n")
    out.append(" " * 16)
    out.append(f"DAG ORCHESTRATION LAB   {versions}", style=GRAY)
    return out
