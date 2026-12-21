#!/usr/bin/env bash
# Validation only: what the learner does by hand in step 4 (unpause + backfill), then wait.
set -euo pipefail
ex() { docker compose exec -T airflow-scheduler "$@"; }
ex airflow dags reserialize >/dev/null 2>&1
ok=0
for _ in $(seq 1 40); do
  if ex airflow backfill create --dag-id daily_orders --from-date 2026-12-01 --to-date 2026-12-07 >/dev/null 2>&1; then ok=1; break; fi
  sleep 3
done
[ "$ok" = 1 ] || { echo "could not create the backfill" >&2; exit 1; }
ex airflow dags unpause daily_orders >/dev/null
for _ in $(seq 1 100); do
  n=$(ex airflow dags list-runs daily_orders -o json 2>/dev/null \
      | python3 -c 'import json,sys; r=json.load(sys.stdin); print(sum(1 for x in r if x["run_id"].startswith("backfill__") and x["state"]=="success"))')
  [ "$n" -ge 7 ] && exit 0
  sleep 3
done
echo "backfill did not finish" >&2; exit 1
