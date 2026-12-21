import re
from pathlib import Path

import pytest

from dagslab.checks.library import Ctx, env_keys, file_not_matches, requirements_pinned
from dagslab.loader import load_pack
from dagslab.paths import CORE_PACK_DIR
from dagslab.runner import Compose, parse_json_tail


def _secret_patterns():
    pack = load_pack(CORE_PACK_DIR)
    m = next(lm for lm in pack.missions if lm.id == "stack-from-scratch").mission
    return [c.params["pattern"] for c in m.all_checks() if c.type == "file_not_matches"]


@pytest.mark.parametrize("line,bad", [
    ("      POSTGRES_PASSWORD: airflow", True),
    ("      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}", False),
    ("    AIRFLOW__API_AUTH__JWT_SECRET: 'abc123'", True),
    ("    AIRFLOW__API_AUTH__JWT_SECRET: ${AIRFLOW_JWT_SECRET}", False),
    ("    X: postgresql+psycopg2://airflow:airflow@postgres/airflow", True),
    ("    X: postgresql+psycopg2://airflow:${POSTGRES_PASSWORD}@postgres/airflow", False),
    ("      test: [\"CMD\", \"pg_isready\", \"-U\", \"airflow\"]", False),
])
def test_secret_patterns(line, bad):
    hits = [p for p in _secret_patterns() if re.search(p, line + "\n")]
    assert bool(hits) == bad


def _ctx(tmp_path: Path) -> Ctx:
    return Ctx(workdir=tmp_path, fixtures=tmp_path, compose=Compose(tmp_path))


def test_env_keys(tmp_path):
    (tmp_path / ".env").write_text("A=1\nB=\n# C=3\n")
    ok, detail = env_keys(_ctx(tmp_path), ["A", "B", "C"])
    assert not ok and "B" in detail and "C" in detail


def test_requirements_pinned(tmp_path):
    (tmp_path / "requirements.txt").write_text("duckdb==2.0.1\npandas\n")
    ok, detail = requirements_pinned(_ctx(tmp_path))
    assert not ok and "pandas" in detail


def test_file_not_matches_reports_line(tmp_path):
    (tmp_path / "f.yaml").write_text("a: 1\nPASSWORD: x\n")
    ok, detail = file_not_matches(_ctx(tmp_path), "f.yaml", r"PASSWORD: x")
    assert not ok and "f.yaml:2" in detail


def test_parse_json_tail_skips_log_brackets():
    out = "2026 [info     ] Created dag run [airflow.models]\n[{\"state\": \"queued\"}]\n"
    assert parse_json_tail(out) == [{"state": "queued"}]
