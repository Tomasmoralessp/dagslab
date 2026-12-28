import io
import json

import pytest
from typer.testing import CliRunner

from dagslab import cli, ui
from dagslab.checks.engine import CheckResult, Report, StepResult
from dagslab.checks.library import _compare
from dagslab.loader import LoadedMission, Pack, find, load_all, load_pack
from dagslab.models import Mission, PackManifest
from dagslab.paths import BUNDLED_PACKS_DIR, CORE_PACK_DIR
from dagslab.progress import MissionProgress, Progress
from dagslab.runner import DockerError, Proc

NASTY = "ERROR [red] arr[0] [/foo] [bold]x[/bold] :boom: \x1b[31mansi\x1b[0m"
NASTY_PLAIN = "ERROR [red] arr[0] [/foo] [bold]x[/bold] :boom: ansi"
runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("DAGSLAB_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("DAGSLAB_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setenv("COLUMNS", "80")
    for name in ("FORCE_COLOR", "TTY_COMPATIBLE", "TTY_INTERACTIVE"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


def write_progress(tmp_path, text):
    f = tmp_path / "data" / "progress.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    return f


def console(width=80, **kwargs):
    return ui.make_console(file=io.StringIO(), width=width, **kwargs)


def text_of(c):
    return c.file.getvalue()


def mission(steps=2, **extra):
    """A mission whose texts would break if they were parsed as markup."""
    check = {"type": "file_exists", "path": "a[0]"}
    shape = ({"steps": [{"title": f"step {i} [red]", "explain": "x", "checks": [check, check]}
                        for i in range(1, steps + 1)]} if steps else {"criteria": [check] * 3})
    m = Mission(id="demo", title="Demo [/b]", level=1, track="t", minutes=90, goal="goal [/i]",
                guidance="guided" if steps else "semi", **shape, **extra)
    pack = Pack(CORE_PACK_DIR, PackManifest(name="demo-pack", version="1", description="d [/x]",
                                            authors=["a"], tracks=[{"id": "t", "title": "T [/t]"}]))
    lm = LoadedMission(m, pack, CORE_PACK_DIR)
    pack.missions.append(lm)
    return lm


def failing_report(detail):
    return Report([StepResult("step 1 [red]", [CheckResult("first", True),
                                               CheckResult("second [/x]", False, detail)]),
                   StepResult("step 2 [red]", [CheckResult("a", None), CheckResult("b", None)])])


# -- details ------------------------------------------------------------------------

def test_detail_is_never_parsed_as_markup():
    c = console()
    ui.print_report(c, mission(), failing_report(NASTY))
    assert NASTY_PLAIN in text_of(c)
    assert "second [/x]" in text_of(c)
    assert "\x1b" not in text_of(c)


def test_real_diff_gets_a_legend_and_keeps_both_sides(tmp_path):
    want, got = tmp_path / "want", tmp_path / "got"
    want.write_text("customer,total\nana,1.00\nzoe,[red]\n")
    got.write_text("customer,total\nana,2.00\nzoe,[red]\n")
    c = console()
    ui.print_detail(c, _compare(got, want, "out.csv"))
    lines = text_of(c).splitlines()
    assert "out.csv no coincide:" in lines
    assert any(ln.startswith("- se esperaba") for ln in lines)
    assert any(ln.startswith("+ está en tu salida") for ln in lines)
    assert "- ana,1.00" in [ln.rstrip() for ln in lines]
    assert "+ ana,2.00" in [ln.rstrip() for ln in lines]
    assert "zoe,[red]" in text_of(c)
    assert "@@" not in text_of(c)
    assert "se corta" not in text_of(c)


def test_diff_colours_say_whose_line_it_is():
    c = console(force_terminal=True, color_system="truecolor")
    ui.print_detail(c, "x no coincide:\n--- esperado\n+++ tu salida\n@@ -1 +1 @@\n-a\n+b")
    green, red = (f"\x1b[38;2;{';'.join(str(int(h[i:i + 2], 16)) for i in (1, 3, 5))}m"
                  for h in (ui.GREEN, ui.RED))
    assert f"{green}a" in text_of(c) and f"{red}b" in text_of(c)


def test_cut_diff_says_so(tmp_path):
    want, got = tmp_path / "want", tmp_path / "got"
    want.write_text("\n".join(f"a{i}" for i in range(50)))
    got.write_text("\n".join(f"b{i}" for i in range(50)))
    c = console()
    ui.print_detail(c, _compare(got, want, "out.csv"))
    assert "se corta aquí" in text_of(c)


def test_dashes_without_a_diff_are_plain_text():
    assert ui.split_diff("--- log\nnot a diff") == ("--- log\nnot a diff", [])


def test_program_output_is_verbatim():
    query = "select " + ", ".join(f"column_number_{i}" for i in range(12))
    detail = f"la consulta falla:\nTraceback:\n  File \"/opt/x.py\", line 3\n    {query}"
    c = console()
    ui.print_detail(c, detail)
    assert detail in text_of(c)


# -- check ----------------------------------------------------------------------------

@pytest.mark.parametrize("steps, count", [(2, "0/2 pasos"), (0, "1/3 checks")])
def test_failed_outcome_counts_and_lists_what_was_not_run(steps, count):
    lm = mission(steps)
    results = [CheckResult("a", True), CheckResult("b", False, "bad"), CheckResult("c", None)]
    report = failing_report("bad") if steps else Report([StepResult("criteria", results)])
    c = console()
    ui.print_report(c, lm, report)
    ui.print_outcome(c, [lm.pack], lm, report, Progress(), 72)
    assert f"{count} superados · 1 min 12 s" in text_of(c)
    assert "sin comprobar" in text_of(c)
    assert ("· 2. step 2 [red]" in text_of(c)) is bool(steps)


def test_live_view_leaves_no_control_codes_when_piped():
    lm = mission()
    c = console()
    with ui.CheckView(c, lm.mission) as view:
        for _ in range(4):
            view.on_check("step", CheckResult("ok", True))
    assert "\x1b" not in text_of(c) and "\r" not in text_of(c)
    assert text_of(c).count("✓") == 4


def test_live_view_on_a_terminal_shows_the_running_check():
    lm = mission()
    c = console(force_terminal=True, force_interactive=True)
    with ui.CheckView(c, lm.mission) as view:
        view.on_check("step", CheckResult("ok", True))
        view._live.refresh()
    assert "1/4" in text_of(c) and "existe a[0]" in text_of(c)


@pytest.mark.parametrize("passes, code", [(True, 0), (False, 1)])
def test_check_command_exit_code_and_progress(isolated, monkeypatch, passes, code):
    (isolated / "work" / "lab").mkdir(parents=True)

    def fake(m, workdir, fixtures, on_check):
        steps = []
        for s in m.steps:
            results = [CheckResult(NASTY, passes, "" if passes else NASTY) for _ in s.checks[:1]]
            on_check(s.title, results[0])
            steps.append(StepResult(s.title, results))
            if not passes:
                break
        return Report(steps)

    monkeypatch.setattr(cli, "run_mission", fake)
    r = runner.invoke(cli.app, ["check", "first-taskflow"])
    assert r.exit_code == code, r.output
    assert NASTY_PLAIN.split(" :boom:")[0] in r.output
    saved = json.loads((isolated / "data" / "progress.json").read_text())
    assert saved["missions"]["core/first-taskflow"]["status"] == ("passed" if passes else "started")


def test_check_without_a_folder():
    r = runner.invoke(cli.app, ["check", "first-taskflow"])
    assert r.exit_code == 1 and "dagslab start first-taskflow" in r.output


# -- curriculum, home, mission, lessons -----------------------------------------------------

def test_bar_reads_without_colour():
    assert [ui.bar(n, 50, 10).plain for n in (0, 1, 49, 50)] == [
        "░" * 10, "█" + "░" * 9, "█" * 9 + "░", "█" * 10]
    assert ui.bar(0, 0, 4).plain == "░░░░"


def test_reflow_joins_wrapped_lines_only():
    wrapped = "word " * 14 + "end"
    assert ui.reflow(f"{wrapped}\nof it\nshort\nline\n  code\n- item") == (
        f"{wrapped} of it\nshort\nline\n  code\n- item")


def test_next_mission_stays_in_the_pack():
    lm = mission()
    core = load_pack(CORE_PACK_DIR)
    prog = Progress()
    assert ui.next_mission([core, lm.pack], prog) is core.missions[0]
    assert ui.next_mission([core, lm.pack], prog, core.missions[3]) is core.missions[4]
    assert ui.next_mission([core, lm.pack], prog, lm) is core.missions[0]


def test_shadowed_ids_are_shown_with_their_pack():
    first, second = mission(), mission()
    second.pack.manifest.name = "other"
    packs = [first.pack, second.pack]
    assert ui.ref_of(packs, first) == "demo"
    assert ui.ref_of(packs, second) == "other/demo"


def test_list_folds_packs_you_are_not_in():
    core = load_pack(CORE_PACK_DIR)
    lm = mission()
    empty = load_pack(BUNDLED_PACKS_DIR / "core")
    empty.manifest.name, empty.missions = "empty", []
    packs = [core, lm.pack, empty]
    c = console()
    ui.print_curriculum(c, packs, Progress())
    assert "first-taskflow" in text_of(c) and "Demo [/b]" not in text_of(c)
    assert "en preparación" in text_of(c) and "--all" in text_of(c)
    c = console()
    ui.print_curriculum(c, packs, Progress(), show_all=True)
    assert "Demo [/b]" in text_of(c)
    c = console()
    ui.print_curriculum(c, packs, Progress(), only="demo-pack")
    assert "Demo [/b]" in text_of(c) and "first-taskflow" not in text_of(c)


@pytest.mark.parametrize("width", [40, 80, 140])
def test_lines_fit_the_terminal(width):
    packs, _ = load_all()
    prog = Progress("core/first-taskflow", {"core/first-taskflow": MissionProgress("started")})
    c = console(width)
    ui.print_curriculum(c, packs, prog, show_all=True)
    ui.print_home(c, packs, prog)
    assert max(map(len, text_of(c).splitlines())) <= width


def test_every_mission_and_lesson_renders():
    packs, _ = load_all()
    prog = Progress()
    c = console()
    lessons = ui.load_lessons(cli.LESSONS_DIR, packs)
    for lm in [m for p in packs for m in p.missions] + [mission(), mission(0)]:
        ui.print_mission(c, packs, lm, prog, cli.work_dir())
    for lesson in lessons:
        ui.print_lesson(c, lesson, packs, prog)
    ui.print_lessons(c, lessons, packs, prog)
    assert "goal [/i]" in text_of(c)


def test_show_has_expected_result_and_whole_links():
    r = runner.invoke(cli.app, ["show", "postgres-warehouse"])
    lm = find(load_all()[0], "postgres-warehouse")
    assert r.exit_code == 0
    assert lm.mission.expected.strip() in r.output  # one long command, not wrapped
    assert all(x.url in r.output for x in lm.mission.reading)


def test_commands_in_a_step_can_be_copied():
    r = runner.invoke(cli.app, ["show", "daily-partitions"])
    assert "airflow backfill create \\\n" in r.output


def test_lesson_code_is_left_whole():
    r = runner.invoke(cli.app, ["learn", "custom-components"])
    assert r.exit_code == 0
    assert "return self.output_path          # va a XCom\n" in r.output
    assert "# se renderizan con Jinja antes de execute\n" in r.output
    assert "dagslab start shop-api" in r.output


def test_pager_keeps_colours_and_ignores_the_one_for_man(tmp_path, monkeypatch):
    out = tmp_path / "out"
    monkeypatch.setenv("MANPAGER", "false")
    monkeypatch.setenv("PAGER", f"sh -c 'echo $LESS > {out}; cat >> {out}'")
    monkeypatch.setenv("LESS", "-F")
    cli._LessPager().show("\x1b[1mbold\x1b[0m\n")
    assert out.read_text() == "-F -R\n\x1b[1mbold\x1b[0m\n"


def test_hint_reveals_one_more_each_time():
    counts = [runner.invoke(cli.app, ["hint", "first-taskflow"]).output.count("PISTA")
              for _ in range(4)]
    assert counts == [1, 2, 3, 3]


def test_more_hints_than_names():
    c = console()
    ui.print_hints(c, ["a", "b", "c", "d"], 4)
    assert "PISTA 4\n" in text_of(c)


# -- nothing ends in a traceback ---------------------------------------------------------------

@pytest.mark.parametrize("command", ["show", "start", "check", "hint", "solution"])
def test_unknown_mission(command):
    r = runner.invoke(cli.app, [command, "first-taskflw[/x]"])
    assert r.exit_code == 1 and isinstance(r.exception, SystemExit)
    assert "first-taskflow" in r.output


DAMAGED = ["{", "[]", '{"missions": []}', '{"missions": {"a": {"nope": 1}}}',
           '{"missions": {"a": {"status": "odd"}}}', '{"missions": {"a": {"hints": "1"}}}',
           '{"current": 3}']


@pytest.mark.parametrize("content", DAMAGED)
def test_damaged_progress_file_is_reported_and_kept(isolated, content):
    f = write_progress(isolated, content)
    for args in ([], ["list"], ["show", "first-taskflow"], ["learn"]):
        r = runner.invoke(cli.app, args)
        assert r.exit_code == 0 and "aviso" in r.output, r.output
    for args in (["start", "first-taskflow"], ["check", "first-taskflow"],
                 ["hint", "first-taskflow"], ["solution", "-y", "first-taskflow"]):
        r = runner.invoke(cli.app, args)
        assert r.exit_code == 1 and isinstance(r.exception, SystemExit)
    assert f.read_text() == content


def test_doctor_with_docker_stopped(monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(cli, "run", lambda cmd, **_: Proc(1, "", "cannot connect"))
    r = runner.invoke(cli.app, ["doctor"])
    assert r.exit_code == 1 and "no responde" in r.output


def fake_docker(arch, image_arch, df="h\n/dev/x 100 50 52428800 1% /\n"):
    def run(cmd, **_):
        if cmd[1] == "info":
            return Proc(0, f"29.0|{16 * 1024**3}|8|{arch}|Docker Desktop|/nowhere\n", "")
        if cmd[1] == "image":
            return Proc(0 if image_arch else 1, f"{image_arch}\n", "")
        return Proc(0, df if cmd[1] == "run" else "5.0\n", "")
    return run


@pytest.mark.parametrize("arch, image_arch, expected", [
    ("aarch64", "arm64", "50 GB"),
    ("aarch64", "amd64", "irá emulada"),
    ("aarch64", "", "sin medir"),
    ("x86_64", "amd64", "uno de los dos va emulado"),
])
def test_doctor_on_an_arm_mac(monkeypatch, arch, image_arch, expected):
    monkeypatch.setattr(cli.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(cli.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(cli.sys, "platform", "darwin")
    monkeypatch.setattr(cli, "_port_free", lambda port: True)
    monkeypatch.setattr(cli, "run", fake_docker(arch, image_arch))
    r = runner.invoke(cli.app, ["doctor"])
    assert r.exit_code == 0 and expected in " ".join(r.output.split()), r.output


def test_validate_without_docker(monkeypatch):
    def broken(*_, **__):
        raise DockerError("command not found: docker")
    monkeypatch.setattr("dagslab.validation.validate_missions", broken)
    r = runner.invoke(cli.app, ["validate", "-m", "first-taskflow"])
    assert r.exit_code == 1 and "command not found: docker" in r.output


# -- packs ----------------------------------------------------------------------------------------

def test_pack_install_remove_never_deletes_outside_the_packs_folder(isolated):
    repo = isolated / "repo"
    assert runner.invoke(cli.app, ["pack", "init", str(repo), "--name", "mine"]).exit_code == 0
    assert runner.invoke(cli.app, ["pack", "install", "-y", str(repo)]).exit_code == 0
    installed = isolated / "data" / "packs" / "mine"
    assert (installed / "pack.yaml").is_file()
    # a path is not a pack name, and reinstalling the installed copy would delete it first
    assert runner.invoke(cli.app, ["pack", "remove", "-y", str(repo)]).exit_code == 1
    assert runner.invoke(cli.app, ["pack", "install", "-y", str(installed)]).exit_code == 1
    assert (repo / "pack.yaml").is_file() and (installed / "pack.yaml").is_file()
    assert runner.invoke(cli.app, ["pack", "remove", "-y", "mine"]).exit_code == 0
    assert not installed.exists()


def test_pack_install_shows_every_command_it_may_run(isolated):
    repo = isolated / "repo"
    runner.invoke(cli.app, ["pack", "init", str(repo), "--name", "mine"])
    checks = [{"type": "command_ok", "command": "echo one[0]"},
              {"type": "command_output", "command": "echo two", "service": "s", "expect": {}},
              {"type": "tests_catch", "command": "echo three", "label": "l", "swap": {}}]
    (repo / "missions" / "demo.yaml").write_text(json.dumps({
        "id": "demo", "title": "Demo", "level": 1, "track": "mine", "guidance": "semi",
        "minutes": 10, "goal": "g", "criteria": checks}))
    r = runner.invoke(cli.app, ["pack", "install", str(repo)], input="n\n")
    assert r.exit_code == 1
    for command in ("echo one[0]", "echo two", "echo three"):
        assert f"demo: {command}" in r.output
