#!/usr/bin/env bash
# Replays the backfill of December 3, 4 and 5. Run it once, with the stack up.
set -euo pipefail
cd "$(dirname "$0")"

DAG=daily_revenue
airflow() { docker compose exec -T airflow-scheduler airflow "$@"; }
pending() {  # the scheduler closes a backfill some seconds after its last run
  docker compose exec -T postgres psql -U airflow -d airflow -tAc \
    "select count(*) from backfill where dag_id = '$DAG' and completed_at is null"
}

airflow dags reserialize >/dev/null 2>&1
airflow dags unpause "$DAG" >/dev/null
airflow backfill create --dag-id "$DAG" --from-date 2026-12-03 --to-date 2026-12-05 \
  --max-active-runs 1 >/dev/null

echo "waiting for the runs of $DAG to finish..."
for _ in $(seq 1 90); do
  sleep 3
  [ "$(pending)" = 0 ] && { echo "done: open http://localhost:8080"; exit 0; }
done
echo "the runs are taking too long, look at the UI" >&2
exit 1
