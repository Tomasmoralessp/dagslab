import inspect

import pytest

from dagslab.checks.library import CHECKS
from dagslab.loader import id_conflicts, load_all, load_pack
from dagslab.paths import BUNDLED_PACKS, BUNDLED_PACKS_DIR, CORE_PACK_DIR, LESSONS_DIR
from dagslab.validation import workdir_name


def test_core_pack_loads_without_errors():
    pack = load_pack(CORE_PACK_DIR)
    assert pack.errors == []
    assert [lm.id for lm in pack.missions][:3] == [
        "stack-from-scratch", "first-taskflow", "daily-partitions"]


@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_every_check_exists_and_gets_valid_parameters(name):
    pack = load_pack(BUNDLED_PACKS_DIR / name)
    for lm in pack.missions:
        for c in lm.mission.all_checks():
            assert c.type in CHECKS, f"{lm.id}: unknown check {c.type}"
            sig = inspect.signature(CHECKS[c.type])
            sig.bind(None, **c.params)  # raises TypeError on a bad parameter


@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_referenced_fixtures_and_solutions_exist(name):
    pack = load_pack(BUNDLED_PACKS_DIR / name)
    for lm in pack.missions:
        assert lm.solution.is_dir(), f"{lm.id}: no reference solution"
        for c in lm.mission.all_checks():
            fixtures = []
            if c.type in ("dag_output", "command_output"):
                fixtures += list((c.params.get("expect") or {}).values())
                fixtures += list(c.params.get("input") or {})
                fixtures += list(c.params.get("arrive_later") or {})
            elif c.type == "file_equals":
                fixtures.append(c.params["expected"])
            elif c.type == "tests_catch":
                fixtures += list(c.params["swap"])
            for f in fixtures:
                assert (lm.fixtures / f).is_file(), f"{lm.id}: missing fixture {f}"
            for dep in lm.mission.builds_on:
                assert any(m.id == dep for m in pack.missions), f"{lm.id}: unknown builds_on {dep}"


@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_lessons_named_by_missions_exist(name):
    pack = load_pack(BUNDLED_PACKS_DIR / name)
    for lm in pack.missions:
        if lm.mission.lesson:
            assert (LESSONS_DIR / f"{lm.mission.lesson}.md").is_file()


def test_bundled_packs_load_without_errors_or_repeated_ids(tmp_path, monkeypatch):
    monkeypatch.setenv("DAGSLAB_DATA_DIR", str(tmp_path))
    packs, errors = load_all()
    assert errors == []
    assert [p.name for p in packs] == list(BUNDLED_PACKS)


def test_id_conflicts_name_both_packs():
    core = load_pack(CORE_PACK_DIR)
    other = load_pack(CORE_PACK_DIR)
    other.manifest.name = "other"
    assert "core, other" in id_conflicts([core, other])[0]


# -- content rules (docs/DESIGN.md): the message says what to fix in the mission ---------

@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_every_mission_has_three_hints_a_lesson_and_reading(name):
    bad = []
    for lm in load_pack(BUNDLED_PACKS_DIR / name).missions:
        m = lm.mission
        if len(m.hints) != 3 or not all(h.strip() for h in m.hints):
            bad.append(f"{lm.id}: {len(m.hints)} hints, needs 3 (nudge, tools, skeleton)")
        if not m.lesson:
            bad.append(f"{lm.id}: no lesson")
        if not m.reading or not all(r.url.startswith("https://") for r in m.reading):
            bad.append(f"{lm.id}: needs reading with https URLs")
    assert bad == []


@pytest.mark.xfail(strict=False, reason="assets-pipeline, shop-api, deferrable-sensor and "
                                        "dag-testing have no `expected` yet")
def test_every_mission_shows_what_is_expected():
    packs = [load_pack(BUNDLED_PACKS_DIR / name) for name in BUNDLED_PACKS]
    assert [lm.global_id for p in packs for lm in p.missions if not lm.mission.expected] == []


@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_every_mission_is_in_the_order_once(name):
    pack = load_pack(BUNDLED_PACKS_DIR / name)
    order = pack.manifest.order
    assert len(order) == len(set(order))
    assert [lm.id for lm in pack.missions if lm.id not in order] == []


# INTEGRATOR: remove this xfail when every branch is merged. Until then the order names
# missions that are still being written in other branches.
@pytest.mark.xfail(strict=False, reason="missions of the order that are not merged yet")
@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_every_mission_of_the_order_exists(name):
    pack = load_pack(BUNDLED_PACKS_DIR / name)
    have = {lm.id for lm in pack.missions}
    assert [mid for mid in pack.manifest.order if mid not in have] == []


@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_expected_values_are_strings(name):
    """YAML turns `expect: true` or `expect: 3` into a bool or an int, never equal to the text
    that a query prints."""
    bad = [f"{lm.id}: {c.type} expect={c.params['expect']!r} needs quotes"
           for lm in load_pack(BUNDLED_PACKS_DIR / name).missions
           for c in lm.mission.all_checks()
           if c.type in ("sql_assert", "duckdb_assert", "spark_assert")
           and not isinstance(c.params.get("expect", ""), str)]
    assert bad == []


@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_incidents_ship_something_broken(name):
    for lm in load_pack(BUNDLED_PACKS_DIR / name).missions:
        if lm.mission.guidance == "incident":
            assert (lm.fixtures / "start").is_dir() or (lm.fixtures / "_before_broken.sh").is_file(), \
                f"{lm.id}: no fixtures/{lm.id}/start with the broken pipeline"


@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_solutions_do_not_hide_files_that_the_pipeline_needs(name):
    """`validate` and `solution` skip files that start with `_` (a dbt `_models.yml`, say):
    only helper scripts at the top of the solution may be called that."""
    root = BUNDLED_PACKS_DIR / name / "solutions"
    hidden = [str(f.relative_to(root)) for f in root.glob("*/*/**/_*")
              if f.is_file() and f.name != "__init__.py" and "__pycache__" not in f.parts]
    assert hidden == []


def test_start_files_do_not_clash_with_earlier_missions():
    """`start` never overwrites the learner's files, but `validate` does: a start file with the
    path of an earlier one in the same folder would only be right during validation."""
    seen: dict[tuple[str, str], tuple[str, bytes]] = {}
    clashes = []
    for name in BUNDLED_PACKS:
        for lm in load_pack(BUNDLED_PACKS_DIR / name).missions:
            for root in (lm.fixtures / "start", lm.solution):
                for f in root.rglob("*"):
                    if not f.is_file() or f.name.startswith("_") or "__pycache__" in f.parts:
                        continue
                    key = (workdir_name(lm), str(f.relative_to(root)))
                    owner, content = seen.get(key, (lm.id, b""))
                    if root != lm.solution and owner != lm.id and content != f.read_bytes():
                        clashes.append(f"{lm.id}: start/{key[1]} is not copied over the one "
                                       f"from {owner}")
                    seen[key] = (lm.id, f.read_bytes())
    assert clashes == []


@pytest.mark.parametrize("name", BUNDLED_PACKS)
def test_fixtures_are_small(name):
    big = [str(f) for f in (BUNDLED_PACKS_DIR / name).glob("fixtures/**/*")
           if f.is_file() and f.stat().st_size > 200_000]
    assert big == []
