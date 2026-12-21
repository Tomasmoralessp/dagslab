"""dagslab command line."""

from __future__ import annotations

import shutil
import socket
import tempfile
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from rich.tree import Tree

from . import AIRFLOW_IMAGE
from .banner import BLUE, GRAY, logo
from .checks.engine import CheckResult, Report, run_mission
from .loader import LoadedMission, Pack, find, load_all
from .models import GUIDANCE_LABEL, GUIDANCE_MARK
from .paths import LESSONS_DIR, work_dir
from .progress import Progress
from .runner import run
from .workspace import mission_dir, prepare

app = typer.Typer(add_completion=False, no_args_is_help=False, rich_markup_mode=None,
                  help="dagslab: aprende Airflow 3.4 construyendo pipelines completos.")
pack_app = typer.Typer(help="Packs de misiones.")
app.add_typer(pack_app, name="pack")
console = Console(highlight=False)

OK, FAIL, SKIP = "[green]✓[/]", "[red]✗[/]", "[dim]·[/]"
MARKS = {"new": "[dim]○[/]", "started": f"[{BLUE}]◐[/]", "passed": "[green]●[/]"}


def _load() -> list[Pack]:
    packs, errors = load_all()
    for e in errors:
        console.print(f"[yellow]aviso:[/] {e}")
    return packs


def _mission(ref: Optional[str], prog: Progress, packs: list[Pack]) -> LoadedMission:
    ref = ref or prog.current
    if not ref:
        console.print("No hay misión actual. Empieza con [bold]dagslab start stack-from-scratch[/].")
        raise typer.Exit(1)
    lm = find(packs, ref)
    if lm is None:
        console.print(f"[red]No existe la misión {ref!r}.[/] Mira [bold]dagslab list[/].")
        raise typer.Exit(1)
    return lm


def _mark(prog: Progress, lm: LoadedMission) -> str:
    mp = prog.peek(lm.global_id)
    mark = MARKS[mp.status]
    return mark + ("[yellow]◆[/]" if mp.assisted else "")


def _next_mission(packs: list[Pack], prog: Progress) -> LoadedMission | None:
    for p in packs:
        for lm in p.missions:
            if prog.peek(lm.global_id).status != "passed":
                return lm
    return None


# -- home ---------------------------------------------------------------------------

@app.callback(invoke_without_command=True)
def home(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand:
        return
    console.print(logo())
    console.print()
    packs = _load()
    prog = Progress.load()
    total = sum(len(p.missions) for p in packs)
    passed = sum(1 for p in packs for lm in p.missions
                 if prog.peek(lm.global_id).status == "passed")
    cur = find(packs, prog.current) if prog.current else None
    nxt = cur or _next_mission(packs, prog)
    lines = Text()
    lines.append(f"  {passed}/{total} misiones superadas", style="bold")
    if nxt:
        mp = prog.peek(nxt.global_id)
        lines.append("\n  ahora: ", style=GRAY)
        lines.append(f"{nxt.mission.title}", style=f"bold {BLUE}")
        lines.append(f"  ({nxt.global_id} · {GUIDANCE_LABEL[nxt.mission.guidance]}"
                     f" · ~{nxt.mission.minutes} min)", style=GRAY)
        if mp.status == "new" and nxt is not cur:
            lines.append(f"\n  empieza con: dagslab start {nxt.id}", style="bold")
        else:
            lines.append("\n  sigue con:   dagslab show · dagslab check · dagslab hint", style="bold")
    console.print(lines)
    console.print(f"\n  [dim]dagslab list · dagslab learn · dagslab doctor · dagslab --help[/]")


# -- doctor -------------------------------------------------------------------------

def _port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


@app.command()
def doctor() -> None:
    """Comprueba Docker, Compose, recursos y herramientas opcionales."""
    t = Table(show_header=False, box=None, padding=(0, 1))
    ok_all = True

    def row(ok: bool | None, name: str, detail: str) -> None:
        nonlocal ok_all
        mark = OK if ok else (SKIP if ok is None else FAIL)
        if ok is False:
            ok_all = False
        t.add_row(mark, name, f"[dim]{detail}[/]")

    has_docker = shutil.which("docker") is not None
    info = run(["docker", "info", "--format", "{{.ServerVersion}} {{.MemTotal}} {{.NCPU}}"],
               timeout=20) if has_docker else None
    if info and info.ok:
        ver, mem, cpus = info.out.split()
        gb = int(mem) / 1024**3
        row(True, "docker", f"servidor {ver}")
        row(gb >= 8, "memoria para Docker", f"{gb:.1f} GB (mínimo 8 GB; producción y k8s piden más)")
        row(int(cpus) >= 4, "CPUs para Docker", cpus)
    else:
        row(False, "docker", "no responde: arranca Docker Desktop u OrbStack")
    comp = run(["docker", "compose", "version", "--short"], timeout=20) if has_docker else None
    row(bool(comp and comp.ok), "docker compose", comp.out.strip() if comp and comp.ok else "falta Compose v2")
    img = run(["docker", "image", "inspect", AIRFLOW_IMAGE], timeout=20) if has_docker else None
    row(True if img and img.ok else None, AIRFLOW_IMAGE,
        "descargada" if img and img.ok else f"no descargada aún (docker pull {AIRFLOW_IMAGE})")
    lab = work_dir() / "lab"
    up = (lab / "docker-compose.yaml").is_file()
    row(_port_free(8080) or up, "puerto 8080",
        "libre" if _port_free(8080) else "en uso (¿tu stack del lab?)")
    for tool, why in [("kubectl", "track kubernetes"), ("kind", "track kubernetes"),
                      ("helm", "track kubernetes"), ("terraform", "track aws"),
                      ("aws", "track aws")]:
        row(True if shutil.which(tool) else None, tool,
            "instalado" if shutil.which(tool) else f"no instalado (lo necesitarás en el {why})")
    console.print(t)
    console.print(f"\n  espacio de trabajo: [bold]{str(work_dir()).replace(str(Path.home()), '~')}[/]")
    if not ok_all:
        raise typer.Exit(1)


# -- list / show ----------------------------------------------------------------------

@app.command("list")
def list_cmd() -> None:
    """El currículo, por pack y track, con tu estado."""
    packs = _load()
    prog = Progress.load()
    root = Tree(f"[bold]dagslab[/]  [dim]G guiado · S semi · L libre · I incidente[/]")
    for p in packs:
        done = sum(1 for lm in p.missions if prog.peek(lm.global_id).status == "passed")
        pnode = root.add(f"[bold {BLUE}]{p.name}[/] [dim]{done}/{len(p.missions)} · {p.manifest.description}[/]")
        for t in p.manifest.tracks:
            ms = [lm for lm in p.missions if lm.mission.track == t.id]
            if not ms:
                pnode.add(f"[dim]{t.id} · {t.title} (próximamente)[/]")
                continue
            tdone = sum(1 for lm in ms if prog.peek(lm.global_id).status == "passed")
            tnode = pnode.add(f"[bold]{t.id}[/] [dim]{t.title} {tdone}/{len(ms)}[/]")
            for lm in ms:
                m = lm.mission
                cur = " [bold]← actual[/]" if prog.current == lm.global_id else ""
                tnode.add(f"{_mark(prog, lm)} [dim]{GUIDANCE_MARK[m.guidance]} L{m.level}[/] "
                          f"{lm.id}  [dim]{m.title} · ~{m.minutes} min[/]{cur}")
    console.print(root)


def _mission_view(lm: LoadedMission, prog: Progress, report: Report | None = None) -> Group:
    m = lm.mission
    mp = prog.peek(lm.global_id)
    head = Text()
    head.append(f"{m.title}\n", style=f"bold {BLUE}")
    head.append(f"{lm.global_id} · L{m.level} · {GUIDANCE_LABEL[m.guidance]} · ~{m.minutes} min"
                f" · {lm.pack.track_title(m.track)}", style=GRAY)
    parts: list = [head, Text()]
    parts.append(Panel(m.goal.strip(), title="OBJETIVO", title_align="left",
                       border_style="cyan", padding=(0, 1)))
    if m.rules:
        parts.append(Panel("\n".join(f"• {r}" for r in m.rules), title="REGLAS",
                           title_align="left", border_style="yellow", padding=(0, 1)))
    if m.steps:
        body = Text()
        for i, s in enumerate(m.steps, 1):
            sr = report.steps[i - 1] if report else None
            if sr is not None:
                mark = "✓" if sr.ok else ("✗" if sr.ok is False else "·")
                style = "green" if sr.ok else ("red" if sr.ok is False else GRAY)
            else:
                done = i <= mp.best_steps
                mark, style = ("✓", "green") if done else ("○", GRAY)
            body.append(f"{mark} {i}. {s.title}\n", style=f"bold {style}")
            body.append("   " + s.explain.strip().replace("\n", "\n   ") + "\n\n", style="")
        body.rstrip()
        parts.append(Panel(body, title=f"PASOS ({mp.best_steps}/{len(m.steps)})",
                           title_align="left", border_style=BLUE, padding=(0, 1)))
    else:
        from .checks.engine import title_of
        crit = "\n".join(f"• {title_of(c)}" for c in m.criteria)
        parts.append(Panel(crit, title="CRITERIOS DE ACEPTACIÓN", title_align="left",
                           border_style=BLUE, padding=(0, 1)))
    where = mission_dir(lm)
    foot = Text()
    foot.append("carpeta  ", style=GRAY)
    foot.append(str(where).replace(str(Path.home()), "~"), style="bold")
    if m.lesson:
        foot.append(f"\nlección  dagslab learn {m.lesson}", style=GRAY)
    foot.append(f"\npistas   {mp.hints}/{len(m.hints)} vistas · dagslab hint", style=GRAY)
    parts.append(foot)
    return Group(*parts)


@app.command()
def show(mission: Optional[str] = typer.Argument(None, help="id de la misión (por defecto, la actual)")) -> None:
    """Enseña la misión: objetivo, reglas y pasos o criterios."""
    packs = _load()
    prog = Progress.load()
    console.print(_mission_view(_mission(mission, prog, packs), prog))


@app.command()
def start(mission: str = typer.Argument(..., help="id de la misión")) -> None:
    """Prepara la carpeta de la misión y la marca como actual."""
    packs = _load()
    prog = Progress.load()
    lm = _mission(mission, prog, packs)
    target, created = prepare(lm)
    prog.current = lm.global_id
    mp = prog.get(lm.global_id)
    if mp.status == "new":
        mp.status = "started"
    prog.save()
    console.print(_mission_view(lm, prog))
    if created:
        console.print(f"\n[dim]copiados {len(created)} ficheros de partida en {target}:[/]")
        for c in created:
            console.print(f"  [dim]{c.relative_to(target)}[/]")
    console.print(f"\n[bold]cd {str(target).replace(str(Path.home()), '~')}[/] y a escribir. "
                  f"Cuando quieras: [bold]dagslab check[/].")


# -- check ------------------------------------------------------------------------------

def _print_report(lm: LoadedMission, report: Report) -> None:
    m = lm.mission
    for i, sr in enumerate(report.steps, 1):
        if sr.ok is None and not any(c.ok is not None for c in sr.checks):
            console.print(f"{SKIP} [dim]{i}. {sr.title}[/]" if m.steps else "")
            continue
        mark = OK if sr.ok else FAIL
        label = f"{i}. {sr.title}" if m.steps else sr.title
        console.print(f"{mark} [bold]{label}[/]")
        for c in sr.checks:
            if c.ok is None:
                continue
            console.print(f"    {OK if c.ok else FAIL} {c.title}")
            if not c.ok and c.detail:
                console.print(Panel(c.detail, border_style="red", padding=(0, 1)),
                              style="", width=min(console.width, 110))


@app.command()
def check(mission: Optional[str] = typer.Argument(None, help="id (por defecto, la actual)")) -> None:
    """Ejecuta los checks de la misión contra tu carpeta y tu stack."""
    packs = _load()
    prog = Progress.load()
    lm = _mission(mission, prog, packs)
    workdir = mission_dir(lm)
    if not workdir.is_dir():
        console.print(f"No existe {workdir}. Empieza con [bold]dagslab start {lm.id}[/].")
        raise typer.Exit(1)
    console.print(Rule(f"[bold]{lm.mission.title}[/]", style=BLUE))
    with console.status("comprobando...", spinner="dots") as status:
        def progress(step: str, r: CheckResult) -> None:
            status.update(f"comprobando: {step}")
        report = run_mission(lm.mission, workdir, lm.fixtures, on_check=progress)
    _print_report(lm, report)
    prog.record_run(lm.global_id, report.passed, report.steps_passed)
    prog.save()
    console.print()
    if report.passed:
        nxt = _next_mission(packs, prog)
        msg = f"[bold green]✓ Misión superada.[/]"
        if nxt:
            msg += f"  Siguiente: [bold]dagslab start {nxt.id}[/]"
        console.print(msg)
    else:
        total = len(report.steps)
        console.print(f"[bold]{report.steps_passed}/{total}[/] "
                      f"{'pasos' if lm.mission.steps else 'grupos'} superados. "
                      f"[dim]Atascado: dagslab hint · dagslab learn {lm.mission.lesson or ''}[/]")
        raise typer.Exit(1)


# -- hints, lessons, solution -----------------------------------------------------------------

@app.command()
def hint(mission: Optional[str] = typer.Argument(None)) -> None:
    """Revela la siguiente pista (empujón, herramientas, esqueleto). Nunca la solución."""
    packs = _load()
    prog = Progress.load()
    lm = _mission(mission, prog, packs)
    hints = lm.mission.hints
    mp = prog.get(lm.global_id)
    if not hints:
        console.print("Esta misión no tiene pistas.")
        return
    mp.hints = min(mp.hints + 1, len(hints))
    prog.save()
    names = ["Empujón", "Herramientas", "Esqueleto"]
    for i in range(mp.hints):
        console.print(Panel(hints[i].strip(), title=f"{i + 1}. {names[i]}", title_align="left",
                            border_style="magenta" if i == mp.hints - 1 else GRAY,
                            padding=(0, 1)))
    if mp.hints < len(hints):
        console.print(f"[dim]{len(hints) - mp.hints} pista(s) más: dagslab hint[/]")


@app.command()
def learn(topic: Optional[str] = typer.Argument(None, help="tema; sin él, lista los temas")) -> None:
    """Lecciones cortas: qué es, modelo mental, ejemplo mínimo, errores típicos."""
    lessons = sorted(LESSONS_DIR.glob("*.md"))
    if not topic:
        t = Table(show_header=False, box=None, padding=(0, 2))
        for f in lessons:
            first = f.read_text().splitlines()[0].lstrip("# ")
            t.add_row(f"[bold]{f.stem}[/]", f"[dim]{first}[/]")
        console.print(t)
        console.print("\n[dim]dagslab learn <tema>[/]")
        return
    f = LESSONS_DIR / f"{topic}.md"
    if not f.is_file():
        console.print(f"[red]No hay lección {topic!r}.[/] Mira [bold]dagslab learn[/].")
        raise typer.Exit(1)
    console.print(Markdown(f.read_text(), code_theme="monokai"))


@app.command()
def solution(mission: Optional[str] = typer.Argument(None),
             yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Enseña la solución de referencia (marca la misión como asistida)."""
    packs = _load()
    prog = Progress.load()
    lm = _mission(mission, prog, packs)
    if not lm.solution.is_dir():
        console.print("Esta misión no tiene solución de referencia.")
        return
    if not yes and not typer.confirm("¿Ver la solución? La misión quedará marcada como asistida",
                                     default=False):
        raise typer.Exit(0)
    prog.get(lm.global_id).assisted = True
    prog.save()
    for f in sorted(lm.solution.rglob("*")):
        if f.is_file() and not f.name.startswith("_"):
            rel = f.relative_to(lm.solution)
            lexer = {"py": "python", "yaml": "yaml", "txt": "text"}.get(f.suffix.lstrip("."), "text")
            if f.name == "Dockerfile":
                lexer = "docker"
            from rich.syntax import Syntax
            console.print(Panel(Syntax(f.read_text(), lexer, theme="monokai", word_wrap=True),
                                title=str(rel), title_align="left", border_style=GRAY))


# -- validate (authors) -----------------------------------------------------------------------

def _copy_solution(src: Path, dst: Path) -> None:
    for f in src.rglob("*"):
        if f.is_file() and not f.name.startswith("_"):
            t = dst / f.relative_to(src)
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, t)


@app.command()
def validate(mission: Optional[str] = typer.Option(None, "--mission", "-m"),
             keep: bool = typer.Option(False, "--keep", help="no parar el stack al acabar")) -> None:
    """(Autores) Pasa las soluciones de referencia por sus checks, en un stack temporal."""
    packs = _load()
    targets = [lm for p in packs for lm in p.missions if mission in (None, lm.id, lm.global_id)
               and lm.solution.is_dir()]  # free missions of personal packs have no solution
    if not targets:
        console.print(f"[red]no hay misiones que validar[/]")
        raise typer.Exit(1)
    if not _port_free(8080):
        console.print("[red]El puerto 8080 está ocupado.[/] Para tu stack del lab antes de validar.")
        raise typer.Exit(1)
    base = Path(tempfile.mkdtemp(prefix="dagslab-validate-"))
    failures = 0
    lab_up: Path | None = None
    try:
        for lm in targets:
            workdir = base / ("lab" if lm.mission.workspace == "lab" else lm.id)
            workdir.mkdir(parents=True, exist_ok=True)
            if lm.mission.workspace == "lab":
                # lab missions build on each other: the stack is the first one's solution
                first = find(packs, "core/stack-from-scratch")
                if first and not (workdir / "docker-compose.yaml").exists():
                    _copy_solution(first.solution, workdir)
            for dep in lm.mission.builds_on:
                d = find(packs, f"{lm.pack.name}/{dep}")
                if d is None:
                    continue
                if (d.fixtures / "start").is_dir():
                    _copy_solution(d.fixtures / "start", workdir)
                _copy_solution(d.solution, workdir)
            start = lm.fixtures / "start"
            if start.is_dir():
                _copy_solution(start, workdir)
            _copy_solution(lm.solution, workdir)
            for d in ("dags", "logs", "plugins", "data"):
                (workdir / d).mkdir(exist_ok=True)
            example = workdir / "env.example"
            if example.exists():  # add keys that later missions introduce
                env = workdir / ".env"
                have = env.read_text() if env.exists() else ""
                keys = {ln.split("=", 1)[0] for ln in have.splitlines() if "=" in ln}
                extra = [ln for ln in example.read_text().splitlines()
                         if "=" in ln and ln.split("=", 1)[0] not in keys]
                if extra:
                    env.write_text(have + ("" if not have or have.endswith("\n") else "\n")
                                   + "\n".join(extra) + "\n")
            console.print(Rule(f"{lm.global_id}", style=BLUE))
            if True:  # every mission may add services; up is a no-op when nothing changed
                with console.status("docker compose up --build --wait ..."):
                    p = run(["docker", "compose", "up", "-d", "--build", "--wait",
                             "--wait-timeout", "300"], cwd=workdir, timeout=900)
                if not p.ok:
                    console.print(f"{FAIL} el stack no arranca:\n{(p.err + p.out).strip()[-1500:]}")
                    failures += 1
                    continue
                lab_up = workdir
            before = lm.solution / "_before_check.sh"
            if before.is_file():
                with console.status("preparando (_before_check.sh) ..."):
                    p = run(["bash", str(before)], cwd=workdir, timeout=900)
                if not p.ok:
                    console.print(f"{FAIL} _before_check.sh falló:\n{(p.err or p.out)[-1500:]}")
                    failures += 1
                    continue
            with console.status("comprobando ..."):
                report = run_mission(lm.mission, workdir, lm.fixtures)
            _print_report(lm, report)
            if not report.passed:
                failures += 1
    finally:
        if lab_up and not keep:
            with console.status("docker compose down -v ..."):
                for d in base.iterdir():
                    if (d / "docker-compose.yaml").is_file():
                        run(["docker", "compose", "down", "-v", "--remove-orphans"], cwd=d, timeout=300)
            shutil.rmtree(base, ignore_errors=True)
        elif keep:
            console.print(f"[dim]stack temporal en {base}[/]")
    console.print()
    if failures:
        console.print(f"[red]{failures} misión(es) con fallos[/]")
        raise typer.Exit(1)
    console.print(f"[green]{len(targets)}/{len(targets)} misiones OK[/]")


# -- packs ---------------------------------------------------------------------------------------

@pack_app.command("list")
def pack_list() -> None:
    """Packs instalados."""
    for p in _load():
        console.print(f"[bold]{p.name:<16}[/] {p.manifest.version:<8} "
                      f"{len(p.missions):>3} misiones  [dim]{p.root}[/]")


PACK_TEMPLATE = """name: {name}
version: 0.1.0
description: Mi pack de misiones.
authors: [yo]
license: MIT
tracks:
  - {{id: {name}, title: "{name}"}}
"""


@pack_app.command("init")
def pack_init(path: Path = typer.Argument(..., help="carpeta del pack nuevo"),
              name: Optional[str] = typer.Option(None, help="nombre (por defecto, el de la carpeta)")) -> None:
    """Crea un pack vacío: pack.yaml, missions/, solutions/, fixtures/."""
    from .models import ID_RE
    name = name or path.name
    if not ID_RE.match(name):
        console.print(f"[red]el nombre debe ser kebab-case: {name!r}[/]")
        raise typer.Exit(1)
    if (path / "pack.yaml").exists():
        console.print(f"[red]{path} ya tiene un pack.yaml[/]")
        raise typer.Exit(1)
    for d in ("missions", "solutions", "fixtures"):
        (path / d).mkdir(parents=True, exist_ok=True)
    (path / "pack.yaml").write_text(PACK_TEMPLATE.format(name=name))
    console.print(f"pack [bold]{name}[/] creado en {path}. Instálalo con "
                  f"[bold]dagslab pack install {path}[/]")


@pack_app.command("install")
def pack_install(source: str = typer.Argument(..., help="carpeta o URL de git"),
                 yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Instala un pack (copia) en ~/.local/share/dagslab/packs, enseñando antes lo que ejecuta."""
    from .loader import LoadError, load_pack
    from .paths import packs_dir
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(source).expanduser()
        if not src.is_dir():
            dest = Path(tmp) / "pack"
            p = run(["git", "clone", "--depth", "1", source, str(dest)], timeout=300)
            if not p.ok:
                console.print(f"[red]no pude clonar {source}:[/] {p.err.strip()}")
                raise typer.Exit(1)
            src = dest
        try:
            pack = load_pack(src)
        except LoadError as e:
            console.print(f"[red]{e}[/]")
            raise typer.Exit(1)
        if pack.name == "core":
            console.print("[red]un pack no puede llamarse core[/]")
            raise typer.Exit(1)
        console.print(f"Pack [bold]{pack.name}[/] {pack.manifest.version}: "
                      f"{len(pack.missions)} misiones")
        runs = sorted(f for f in src.rglob("*") if f.is_file() and ".git" not in f.parts
                      and (f.suffix in (".sh", ".py") or f.name in ("Dockerfile", "docker-compose.yaml")))
        cmds = [(lm.id, c.params.get("command")) for lm in pack.missions
                for c in lm.mission.all_checks() if c.type == "command_ok"]
        if runs or cmds:
            console.print("Partes que se ejecutarán en tu máquina:")
            for f in runs:
                console.print(f"  [yellow]fichero[/]  {f.relative_to(src)}")
            for mid, cmd in cmds:
                console.print(f"  [yellow]comando[/]  {mid}: {cmd}")
        for e in pack.errors:
            console.print(f"  [yellow]aviso:[/] {e}")
        if not yes and not typer.confirm("¿Instalar este pack?", default=False):
            raise typer.Exit(1)
        target = packs_dir() / pack.name
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, target, ignore=shutil.ignore_patterns(".git"))
    console.print(f"[green]instalado[/] {pack.name} en {target}")


@pack_app.command("remove")
def pack_remove(name: str, yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Desinstala un pack (tu trabajo en ~/dagslab-work no se toca)."""
    from .paths import packs_dir
    target = packs_dir() / name
    if name == "core" or not (target / "pack.yaml").is_file():
        console.print(f"[red]no hay un pack instalado llamado {name!r}[/]")
        raise typer.Exit(1)
    if not yes and not typer.confirm(f"¿Desinstalar {name}?", default=False):
        raise typer.Exit(1)
    shutil.rmtree(target)
    console.print(f"desinstalado {name}")


if __name__ == "__main__":
    app()
