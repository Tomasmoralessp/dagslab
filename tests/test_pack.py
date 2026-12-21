import inspect

from dagslab.checks.library import CHECKS
from dagslab.loader import load_pack
from dagslab.paths import CORE_PACK_DIR


def test_core_pack_loads_without_errors():
    pack = load_pack(CORE_PACK_DIR)
    assert pack.errors == []
    assert [lm.id for lm in pack.missions][:3] == [
        "stack-from-scratch", "first-taskflow", "daily-partitions"]


def test_every_check_exists_and_gets_valid_parameters():
    pack = load_pack(CORE_PACK_DIR)
    for lm in pack.missions:
        for c in lm.mission.all_checks():
            assert c.type in CHECKS, f"{lm.id}: unknown check {c.type}"
            sig = inspect.signature(CHECKS[c.type])
            sig.bind(None, **c.params)  # raises TypeError on a bad parameter


def test_referenced_fixtures_and_solutions_exist():
    pack = load_pack(CORE_PACK_DIR)
    for lm in pack.missions:
        assert lm.solution.is_dir(), f"{lm.id}: no reference solution"
        for c in lm.mission.all_checks():
            fixtures = []
            if c.type == "dag_output":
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


def test_lessons_named_by_missions_exist():
    pack = load_pack(CORE_PACK_DIR)
    from dagslab.paths import LESSONS_DIR
    for lm in pack.missions:
        if lm.mission.lesson:
            assert (LESSONS_DIR / f"{lm.mission.lesson}.md").is_file()
