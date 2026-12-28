import inspect

import pytest

from dagslab.checks.library import CHECKS
from dagslab.loader import id_conflicts, load_all, load_pack
from dagslab.paths import BUNDLED_PACKS, BUNDLED_PACKS_DIR, CORE_PACK_DIR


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
                fixtures += list(c.params.get("input") or {}) + list(c.params.get("arrive_later") or {})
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
    from dagslab.paths import LESSONS_DIR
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
