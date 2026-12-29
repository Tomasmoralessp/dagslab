#!/usr/bin/env bash
# Validation only: what the learner does by hand, unpause and backfill one run at a time.
set -euo pipefail
ex() { docker compose exec -T airflow-scheduler "$@"; }
ex airflow dags reserialize >/dev/null 2>&1
ok=0
for _ in $(seq 1 40); do
  if ex airflow backfill create --dag-id billing_lakehouse --from-date 2026-12-01 \
      --to-date 2026-12-05 --max-active-runs 1 >/dev/null 2>&1; then ok=1; break; fi
  sleep 3
done
[ "$ok" = 1 ] || { echo "could not create the backfill" >&2; exit 1; }
ex airflow dags unpause billing_lakehouse >/dev/null
for _ in $(seq 1 150); do
  runs=$(ex airflow dags list-runs billing_lakehouse -o json 2>/dev/null)
  read -r good bad < <(python3 -c 'import json,sys
r = [x["state"] for x in json.load(sys.stdin) if x["run_id"].startswith("backfill__")]
print(r.count("success"), r.count("failed"))' <<<"$runs")
  [ "$good" -ge 5 ] && exit 0
  [ "$bad" -eq 0 ] || { echo "a backfill run failed: $runs" >&2; exit 1; }
  sleep 4
done
echo "backfill did not finish: $runs" >&2; exit 1
