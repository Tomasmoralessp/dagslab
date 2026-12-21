"""The coloured ASCII logo: a flask holding a small DAG, then the wordmark."""

from __future__ import annotations

from rich.text import Text

from . import __version__, AIRFLOW_VERSION

BLUE = "#2f8cff"
WHITE = "#f2f4f8"
GRAY = "#8a8f98"
DIM = "#4a4f58"

# Each flask line is a list of (text, style) pieces, 13 cells wide.
_N = ("●", BLUE)   # a node
_O = ("○", WHITE)  # an upstream node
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


def logo() -> Text:
    out = Text()
    for i in range(6):
        for piece, style in FLASK[i]:
            out.append(piece, style=style)
        out.append("   ")
        out.append(DAGS[i], style=f"bold {WHITE}")
        out.append(LAB[i], style=f"bold {BLUE}")
        if i == 5:
            out.append("▁▁▁", style=f"bold {GRAY}")
        out.append("\n")
    out.append(" " * 16)
    out.append("D A G   O R C H E S T R A T I O N   L A B", style=GRAY)
    out.append(f"   v{__version__} · Airflow {AIRFLOW_VERSION}", style=DIM)
    return out
