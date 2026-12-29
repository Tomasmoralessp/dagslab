#!/usr/bin/env bash
# Replays the nights of December 5, 6 and 7. Run it once, with the stack up.
set -euo pipefail
cd "$(dirname "$0")"

DAG=pos_settlement
DAYS="2026-12-05 2026-12-06 2026-12-07"
airflow() { docker compose exec -T airflow-scheduler airflow "$@"; }
meta() { docker compose exec -T postgres psql -U airflow -d airflow -tAc "$1"; }

for day in $DAYS; do rm -rf "data/landing/$day"; done
airflow dags reserialize >/dev/null 2>&1
airflow dags unpause "$DAG" >/dev/null
airflow backfill create --dag-id "$DAG" --from-date 2026-12-05 --to-date 2026-12-08 >/dev/null

echo "23:30, the runs start and wait for the export..."
for _ in $(seq 1 60); do
  sleep 2
  waiting=$(meta "select count(*) from task_instance where dag_id = '$DAG'
                  and task_id = 'wait_for_export' and state = 'deferred'")
  [ "$waiting" = 3 ] && break
done

echo "00:40, the POS uploads its files..."
# shellcheck disable=SC2086
bash deliver.sh $DAYS

echo "waiting for the runs to finish (about two minutes)..."
for _ in $(seq 1 80); do
  sleep 3
  # the scheduler closes a backfill some seconds after its last run
  pending=$(meta "select count(*) from backfill where dag_id = '$DAG' and completed_at is null")
  [ "$pending" = 0 ] && { echo "done: open http://localhost:8080"; exit 0; }
done
echo "the runs are taking too long, look at the UI" >&2
exit 1
