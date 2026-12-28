"""dagslab command line."""

from __future__ import annotations

import difflib
import json
import os
import platform
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from contextlib import AbstractContextManager, nullcontext
from pathlib import Path

import typer
from rich.markup import escape
from rich.pager import Pager
from rich.text import Text

from . import AIRFLOW_IMAGE, ui
from .banner import BLUE, GRAY
from .checks.engine import Report, run_mission
from .loader import LoadedMission, Pack, find, load_all
from .paths import BUNDLED_PACKS, LESSONS_DIR, progress_file, work_dir
from .progress import Progress
from .runner import DockerError, run
from .workspace import mission_dir, prepare

app = typer.Typer(add_completion=False, no_args_is_help=False, rich_markup_mode=None,
                  help="dagslab: aprende Airflow 3.4 construyendo pipelines completos.")
pack_app = typer.Typer(help="Packs de misiones.")
app.add_typer(pack_app, name="pack")
console = ui.make_console()


# -- shared by the commands -------------------------------------------------------------
# Anything that comes from outside (ids, paths, errors) is escaped or put in a Text.

def _load() -> list[Pack]:
    packs, errors = load_all()
    for e in errors:
        console.print(f"[yellow]aviso:[/] {escape(e)}")
    return packs


def _read_progress() -> Progress:
    """Raises ValueError when the file is not what dagslab writes."""
    try:
        prog = Progress.load()
        for mp in prog.missions.values():
            if not (mp.status in ui.STATUS and isinstance(mp.hints, int)
                    and isinstance(mp.best_steps, int) and isinstance(mp.runs, int)):
                raise ValueError("valores inesperados")
        if not isinstance(prog.current, str | None):
            raise ValueError("valores inesperados")
    except json.JSONDecodeError as e:
        raise ValueError(f"no es JSON válido: {e}") from e
    except (AttributeError, TypeError) as e:
        raise ValueError(f"formato inesperado: {e}") from e
    except OSError as e:
        raise ValueError(e.strerror or str(e)) from e
    return prog


def _progress(writes: bool = False) -> Progress:
    """The learner's progress. If the file is damaged, commands that only read go on without
    it. The ones that save stop first: they would overwrite what can still be rescued."""
    try:
        return _read_progress()
    except ValueError as e:
        path = str(progress_file())
        console.print(f"[yellow]aviso:[/] no puedo leer tu progreso en {escape(path)}: {escape(str(e))}")
        if not writes:
            return Progress()
        console.print(f"Arréglalo, o apártalo para empezar de cero: "
                      f"[bold]{escape(shlex.join(['mv', path, path + '.bak']))}[/]",
                      soft_wrap=True)
        raise typer.Exit(1) from e


def _save(prog: Progress) -> None:
    try:
        prog.save()
    except OSError as e:
        console.print(f"[red]No puedo guardar tu progreso en {escape(str(progress_file()))}:[/] "
                      f"{escape(e.strerror or str(e))}")
        raise typer.Exit(1) from e


def _suggest(ref: str, options: Iterable[str]) -> str:
    close = difflib.get_close_matches(ref, list(options), n=3, cutoff=0.5)
    return f" ¿Querías decir [bold]{'[/] o [bold]'.join(map(escape, close))}[/]?" if close else ""


def _mission(ref: str | None, prog: Progress, packs: list[Pack]) -> LoadedMission:
    ref = ref or prog.current
    if not ref:
        console.print("No hay misión actual. Empieza con [bold]dagslab start stack-from-scratch[/].")
        raise typer.Exit(1)
    lm = find(packs, ref)
    if lm is None:
        console.print(f"[red]No existe la misión {escape(repr(ref))}.[/]"
                      f"{_suggest(ref, (m.id for p in packs for m in p.missions))}"
                      " Mira [bold]dagslab list[/].")
        raise typer.Exit(1)
    return lm


# -- home ---------------------------------------------------------------------------

@app.callback(invoke_without_command=True)
def home(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand:
        return
    packs = _load()
    ui.print_home(console, packs, _progress())


# -- doctor -------------------------------------------------------------------------

LOW_DISK_GB = 20  # the Airflow image, Postgres and the Spark image, with room to build


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def _arch(name: str) -> str:
    return {"aarch64": "arm64", "amd64": "x86_64"}.get(name.lower(), name.lower())


def _docker_free_gb(root: str, system: str, has_image: bool) -> float | None:
    """Free space where Docker keeps its images. Docker Desktop and OrbStack keep them in a
    virtual machine, which only a container can see: that needs an image already here."""
    if sys.platform == "linux" and "Desktop" not in system:
        try:
            return shutil.disk_usage(root).free / 1024**3
        except OSError:
            return None
    if not has_image:
        return None
    p = run(["docker", "run", "--rm", "--network", "none", "--entrypoint", "df",
             AIRFLOW_IMAGE, "-Pk", "/"], timeout=60)
    try:
        return int(p.out.splitlines()[-1].split()[3]) / 1024**2
    except (IndexError, ValueError):
        return None


def _docker_probes() -> list[ui.Probe]:
    if shutil.which("docker") is None:
        return [ui.Probe(False, "docker", "no instalado: instala Docker Desktop u OrbStack")]
    fields = ("ServerVersion", "MemTotal", "NCPU", "Architecture", "OperatingSystem", "DockerRootDir")
    info = run(["docker", "info", "--format", "|".join(f"{{{{.{f}}}}}" for f in fields)], timeout=20)
    values = info.out.strip().split("|")
    comp = run(["docker", "compose", "version", "--short"], timeout=20)
    compose = ui.Probe(comp.ok, "docker compose", comp.out.strip() if comp.ok else "falta Compose v2")
    if not info.ok or len(values) != len(fields) or not values[0]:
        return [ui.Probe(False, "docker", "no responde: arranca Docker Desktop u OrbStack"), compose]
    version, memory, cpus, arch, system, root = values
    probes = [ui.Probe(True, "docker", f"servidor {version}"), compose]
    host, server = _arch(platform.machine()), _arch(arch)
    probes.append(ui.Probe(True, "arquitectura", server) if host == server else ui.Probe(
        "warn", "arquitectura", f"Docker es {server} y este Python {host}: uno de los dos va emulado"))
    gb = int(memory) / 1024**3
    probes.append(ui.Probe(gb >= 8, "memoria", f"{gb:.1f} GB (mínimo 8 GB; producción y k8s piden más)"))
    probes.append(ui.Probe(int(cpus) >= 4, "CPUs", cpus))
    img = run(["docker", "image", "inspect", "--format", "{{.Architecture}}", AIRFLOW_IMAGE], timeout=20)
    free = _docker_free_gb(root, system, img.ok)
    if free is None:
        probes.append(ui.Probe(None, "disco libre", "sin medir: vuelve a mirarlo cuando tengas la "
                                                    "imagen de Airflow"))
    else:
        probes.append(ui.Probe(True if free >= LOW_DISK_GB else "warn", "disco libre",
                               f"{free:.0f} GB (recomendado {LOW_DISK_GB} GB)"))
    image_arch = _arch(img.out.strip())
    if not img.ok:
        probes.append(ui.Probe(None, AIRFLOW_IMAGE, f"sin descargar: docker pull {AIRFLOW_IMAGE}"))
    elif image_arch != server:
        probes.append(ui.Probe("warn", AIRFLOW_IMAGE, f"descargada para {image_arch}: irá emulada y lenta. "
                               f"docker pull --platform linux/{'amd64' if server == 'x86_64' else server} "
                               f"{AIRFLOW_IMAGE}"))
    else:
        probes.append(ui.Probe(True, AIRFLOW_IMAGE, "descargada"))
    return probes


@app.command()
def doctor() -> None:
    """Comprueba Docker, Compose, recursos y herramientas opcionales."""
    up = (work_dir() / "lab" / "docker-compose.yaml").is_file()
    free = _port_free(8080)
    port = ui.Probe(free or up, "puerto 8080", "libre" if free
                    else "en uso (¿tu stack del lab?)" if up
                    else "lo usa otro programa: páralo antes de levantar tu stack")
    tools = []
    for tool, why in [("kubectl", "kubernetes"), ("kind", "kubernetes"), ("helm", "kubernetes"),
                      ("terraform", "aws"), ("aws", "aws")]:
        found = shutil.which(tool) is not None
        tools.append(ui.Probe(found or None, tool, "instalado" if found
                              else f"no instalado (lo necesitarás en el track {why})"))
    sections = [("Docker", _docker_probes()), ("Tu máquina", [port]), ("Opcional, para más adelante", tools)]
    ui.print_doctor(console, sections, work_dir())
    if any(p.ok is False for _, probes in sections for p in probes):
        raise typer.Exit(1)


# -- list / show ----------------------------------------------------------------------

@app.command("list")
def list_cmd(pack: str | None = typer.Option(None, "--pack", "-p", help="solo este pack"),
             show_all: bool = typer.Option(False, "--all", "-a", help="abre todos los packs")) -> None:
    """El currículo, por pack y track, con tu estado."""
    packs = _load()
    if pack is not None and all(p.name != pack for p in packs):
        console.print(f"[red]No hay ningún pack {escape(repr(pack))}.[/] "
                      f"Tienes: {escape(', '.join(p.name for p in packs))}.")
        raise typer.Exit(1)
    ui.print_curriculum(console, packs, _progress(), only=pack, show_all=show_all)


@app.command()
def show(mission: str | None = typer.Argument(
        None, help="id de la misión (por defecto, la actual)")) -> None:
    """Enseña la misión: objetivo, reglas, pasos o criterios, resultado esperado y lecturas."""
    packs = _load()
    prog = _progress()
    lm = _mission(mission, prog, packs)
    ui.print_mission(console, packs, lm, prog, mission_dir(lm))


@app.command()
def start(mission: str = typer.Argument(..., help="id de la misión")) -> None:
    """Prepara la carpeta de la misión y la marca como actual."""
    packs = _load()
    prog = _progress(writes=True)
    lm = _mission(mission, prog, packs)
    target, created = prepare(lm)
    prog.current = lm.global_id
    mp = prog.get(lm.global_id)
    if mp.status == "new":
        mp.status = "started"
    _save(prog)
    ui.print_mission(console, packs, lm, prog, target)
    if created:
        console.print(Text(f"\nFicheros de partida copiados ({len(created)}):", style=GRAY))
        for c in created:
            console.print(Text(f"  {c.relative_to(target)}", style=GRAY))
    console.print(f"\n[bold]cd {escape(ui.tilde(target))}[/] y a escribir. "
                  "Cuando quieras: [bold]dagslab check[/].", soft_wrap=True)


# -- check ------------------------------------------------------------------------------

def _print_report(lm: LoadedMission, report: Report) -> None:
    ui.print_report(console, lm, report)


@app.command()
def check(mission: str | None = typer.Argument(None, help="id (por defecto, la actual)")) -> None:
    """Ejecuta los checks de la misión contra tu carpeta y tu stack."""
    packs = _load()
    prog = _progress(writes=True)
    lm = _mission(mission, prog, packs)
    workdir = mission_dir(lm)
    if not workdir.is_dir():
        console.print(f"No existe {escape(ui.tilde(workdir))}. Empieza con "
                      f"[bold]dagslab start {ui.ref_of(packs, lm)}[/].")
        raise typer.Exit(1)
    ui.print_check_header(console, lm)
    with ui.CheckView(console, lm.mission) as view:
        report = run_mission(lm.mission, workdir, lm.fixtures, on_check=view.on_check)
    view.print_pending(report)
    prog.record_run(lm.global_id, report.passed, report.steps_passed)
    ui.print_outcome(console, packs, lm, report, prog, view.elapsed)
    _save(prog)
    if not report.passed:
        raise typer.Exit(1)


# -- hints, lessons, solution -----------------------------------------------------------------

@app.command()
def hint(mission: str | None = typer.Argument(None)) -> None:
    """Revela la siguiente pista (empujón, herramientas, esqueleto). Nunca la solución."""
    packs = _load()
    prog = _progress(writes=True)
    lm = _mission(mission, prog, packs)
    hints = lm.mission.hints
    if not hints:
        console.print("Esta misión no tiene pistas.")
        return
    mp = prog.get(lm.global_id)
    seen_all = mp.hints >= len(hints)
    mp.hints = min(mp.hints + 1, len(hints))
    _save(prog)
    ui.print_hints(console, hints, mp.hints)
    left = len(hints) - mp.hints
    if left:
        console.print(Text(f"{'Quedan' if left > 1 else 'Queda'} {left}: dagslab hint", style=GRAY))
    elif seen_all:
        console.print(Text("Ya las has visto todas.", style=GRAY))
    else:
        console.print(Text("Era la última.", style=GRAY))


class _LessPager(Pager):
    """$PAGER or less. Rich's own pager goes through pydoc, which prefers $MANPAGER: those
    are often filters for man pages that turn colour codes into garbage."""

    def show(self, content: str) -> None:
        flags = os.environ.get("LESS", "")
        if "r" not in flags.lower():  # without -R, less shows the colour codes as text
            flags = f"{flags} -R".strip()
        command = shlex.split(os.environ.get("PAGER", "")) or ["less"]
        try:
            subprocess.run(command, input=content, text=True, env={**os.environ, "LESS": flags})
        except OSError:
            sys.stdout.write(content)


def _paged(wanted: bool) -> AbstractContextManager[object]:
    if wanted and console.is_interactive and sys.stdin.isatty():
        return console.pager(_LessPager(), styles=True)
    return nullcontext()


@app.command()
def learn(topic: str | None = typer.Argument(None, help="tema; sin él, lista los temas"),
          pager: bool = typer.Option(False, "--pager", help="lee por páginas (less)")) -> None:
    """Lecciones cortas: qué es, modelo mental, ejemplo mínimo, errores típicos."""
    packs = _load()
    prog = _progress()
    lessons = ui.load_lessons(LESSONS_DIR, packs)
    if not topic:
        with _paged(pager):
            ui.print_lessons(console, lessons, packs, prog)
        return
    lesson = next((x for x in lessons if x.topic == topic), None)
    if lesson is None:
        console.print(f"[red]No hay lección {escape(repr(topic))}.[/]"
                      f"{_suggest(topic, (x.topic for x in lessons))} Mira [bold]dagslab learn[/].")
        raise typer.Exit(1)
    with _paged(pager):
        ui.print_lesson(console, lesson, packs, prog)


@app.command()
def solution(mission: str | None = typer.Argument(None),
             yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Enseña la solución de referencia (marca la misión como asistida)."""
    packs = _load()
    prog = _progress(writes=True)
    lm = _mission(mission, prog, packs)
    if not lm.solution.is_dir():
        console.print("Esta misión no tiene solución de referencia.")
        return
    if not yes and not typer.confirm("¿Ver la solución? La misión quedará marcada como asistida",
                                     default=False):
        raise typer.Exit(0)
    prog.get(lm.global_id).assisted = True
    _save(prog)
    for f in sorted(lm.solution.rglob("*")):
        if f.is_file() and not f.name.startswith("_") and "__pycache__" not in f.parts:
            ui.print_file(console, str(f.relative_to(lm.solution)), f)
    console.print(Text(f"Los ficheros están en {ui.tilde(lm.solution)}", style=GRAY), soft_wrap=True)


# -- validate (authors) -----------------------------------------------------------------------

@app.command()
def validate(mission: str | None = typer.Option(None, "--mission", "-m"),
             pack: str | None = typer.Option(None, "--pack", "-p", help="solo este pack"),
             keep: bool = typer.Option(False, "--keep", help="no parar el último stack al acabar")) -> None:
    """(Autores) Pasa las soluciones de referencia por sus checks, en un stack temporal."""
    from .validation import validate_missions
    packs = _load()
    targets = [lm for p in packs for lm in p.missions
               if mission in (None, lm.id, lm.global_id) and pack in (None, p.name)
               and lm.solution.is_dir()]  # free missions of personal packs have no solution
    if not targets:
        console.print("[red]no hay misiones que validar[/]")
        raise typer.Exit(1)
    try:
        ok = validate_missions(packs, targets, console, _print_report, keep=keep)
    except DockerError as e:
        console.print(f"[red]Docker no responde:[/] {escape(str(e))}")
        raise typer.Exit(1) from e
    if not ok:
        raise typer.Exit(1)


# -- packs ---------------------------------------------------------------------------------------

@pack_app.command("list")
def pack_list() -> None:
    """Packs instalados."""
    for p in _load():
        console.print(Text.assemble((f"{p.name:<16}", f"bold {BLUE}"), f" {p.manifest.version:<8} "
                                    f"{len(p.missions):>3} misiones"))
        console.print(Text(f"  {ui.tilde(p.root)}", style=GRAY), soft_wrap=True)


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
              name: str | None = typer.Option(None, help="nombre (por defecto, el de la carpeta)")) -> None:
    """Crea un pack vacío: pack.yaml, missions/, solutions/, fixtures/."""
    from .models import ID_RE
    name = name or path.name
    if not ID_RE.match(name):
        console.print(f"[red]el nombre debe ser kebab-case: {escape(repr(name))}[/]")
        raise typer.Exit(1)
    if (path / "pack.yaml").exists():
        console.print(f"[red]{escape(str(path))} ya tiene un pack.yaml[/]")
        raise typer.Exit(1)
    for d in ("missions", "solutions", "fixtures"):
        (path / d).mkdir(parents=True, exist_ok=True)
    (path / "pack.yaml").write_text(PACK_TEMPLATE.format(name=name))
    console.print(f"pack [bold]{name}[/] creado en {escape(str(path))}. Instálalo con "
                  f"[bold]dagslab pack install {escape(str(path))}[/]")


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
            try:
                p = run(["git", "clone", "--depth", "1", "--", source, str(dest)], timeout=300)
            except DockerError as e:  # what run() raises when the program is missing: no git
                console.print(f"[red]no pude clonar {escape(source)}:[/] {escape(str(e))}")
                raise typer.Exit(1) from e
            if not p.ok:
                console.print(f"[red]no pude clonar {escape(source)}:[/] {escape(p.err.strip())}")
                raise typer.Exit(1)
            src = dest
        try:
            pack = load_pack(src)
        except LoadError as e:
            console.print(f"[red]{escape(str(e))}[/]")
            raise typer.Exit(1) from e
        if pack.name in BUNDLED_PACKS:
            console.print(f"[red]{pack.name} es un pack incluido en dagslab: usa otro nombre[/]")
            raise typer.Exit(1)
        target = packs_dir() / pack.name
        if src.resolve() == target.resolve():  # it would be deleted before being copied
            console.print(f"[red]{escape(str(source))} ya es la copia instalada[/]")
            raise typer.Exit(1)
        console.print(f"Pack [bold]{pack.name}[/] {escape(pack.manifest.version)}: "
                      f"{len(pack.missions)} misiones")
        runs = sorted(f for f in src.rglob("*") if f.is_file() and ".git" not in f.parts
                      and (f.suffix in (".sh", ".py") or f.name in ("Dockerfile", "docker-compose.yaml")))
        # command_ok, command_output, tests_catch... whatever carries a command runs it
        cmds = [(lm.id, c.params["command"]) for lm in pack.missions
                for c in lm.mission.all_checks() if c.params.get("command")]
        if runs or cmds:
            console.print("Partes que se ejecutarán en tu máquina:")
            for f in runs:
                console.print(f"  [yellow]fichero[/]  {escape(str(f.relative_to(src)))}")
            for mid, cmd in cmds:
                console.print(f"  [yellow]comando[/]  {mid}: {escape(str(cmd))}")
        for error in pack.errors:
            console.print(f"  [yellow]aviso:[/] {escape(error)}")
        if not yes and not typer.confirm("¿Instalar este pack?", default=False):
            raise typer.Exit(1)
        if target.exists():
            shutil.rmtree(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, target, ignore=shutil.ignore_patterns(".git"))
    console.print(f"[green]instalado[/] {pack.name} en {escape(ui.tilde(target))}")


@pack_app.command("remove")
def pack_remove(name: str, yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Desinstala un pack (tu trabajo en ~/dagslab-work no se toca)."""
    from .models import ID_RE
    from .paths import packs_dir
    target = packs_dir() / name
    # only a plain name: `packs_dir() / "/some/repo"` is /some/repo, and it would be deleted
    if name in BUNDLED_PACKS or not ID_RE.match(name) or not (target / "pack.yaml").is_file():
        console.print(f"[red]no hay un pack instalado llamado {escape(repr(name))}[/]")
        raise typer.Exit(1)
    if not yes and not typer.confirm(f"¿Desinstalar {name}?", default=False):
        raise typer.Exit(1)
    shutil.rmtree(target)
    console.print(f"desinstalado {name}")


if __name__ == "__main__":
    app()
