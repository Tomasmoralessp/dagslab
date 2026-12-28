#!/usr/bin/env bash
# Validation only: what the learner does by hand (backfill in order), then wait.
# dev: products_scd2 2026-12-02 2026-12-03 2026-12-04 2026-12-05 2026-12-06 2026-12-07
set -euo pipefail
DAG=products_scd2 FROM=2026-12-01 TO=2026-12-06 RUNS=6
ex() { docker compose exec -T airflow-scheduler "$@"; }
ex airflow dags reserialize >/dev/null 2>&1
ok=0
for _ in $(seq 1 40); do
  if ex airflow backfill create --dag-id "$DAG" --from-date "$FROM" --to-date "$TO" \
      --max-active-runs 1 >/dev/null 2>&1; then ok=1; break; fi
  sleep 3
done
[ "$ok" = 1 ] || { echo "could not create the backfill" >&2; exit 1; }
ex airflow dags unpause "$DAG" >/dev/null
for _ in $(seq 1 100); do
  n=$(ex airflow dags list-runs "$DAG" -o json 2>/dev/null \
      | python3 -c 'import json,sys; r=json.load(sys.stdin); print(sum(1 for x in r if x["run_id"].startswith("backfill__") and x["state"]=="success"))')
  [ "$n" -ge "$RUNS" ] && exit 0
  sleep 3
done
echo "backfill did not finish" >&2; exit 1
