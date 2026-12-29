#!/usr/bin/env bash
# Validation only: what the learner does by hand. Fix the connection in .env, recreate the
# containers (a restart keeps the old environment) and run the failed days again.
set -euo pipefail
conn=$(grep '^AIRFLOW_CONN_WAREHOUSE=' env.example)
{ grep -v '^AIRFLOW_CONN_WAREHOUSE=' .env; echo "$conn"; } > .env.new
mv .env.new .env
docker compose up -d --wait --wait-timeout 300

ex() { docker compose exec -T airflow-scheduler airflow "$@"; }
ex dags reserialize >/dev/null 2>&1
ex backfill create --dag-id payments_daily --from-date 2026-12-05 --to-date 2026-12-07 \
  --reprocess-behavior failed >/dev/null
for _ in $(seq 1 60); do
  sleep 3
  ok=$(docker compose exec -T postgres psql -U airflow -d airflow -tAc \
    "select count(*) from dag_run where dag_id = 'payments_daily' and state = 'success'")
  [ "$ok" -ge 3 ] && exit 0
done
echo "the failed days did not finish" >&2; exit 1
