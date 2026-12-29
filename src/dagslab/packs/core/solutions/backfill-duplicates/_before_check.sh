#!/usr/bin/env bash
# Validation only: what the learner does by hand. Clean the tables and run the days again.
set -euo pipefail
ex() { docker compose exec -T airflow-scheduler airflow "$@"; }
docker compose exec -T warehouse psql -U billing -d billing -v ON_ERROR_STOP=1 -q \
  < warehouse/repair/2026-12-duplicates.sql
ex dags reserialize >/dev/null 2>&1
ex backfill create --dag-id daily_revenue --from-date 2026-12-03 --to-date 2026-12-05 \
  --reprocess-behavior completed --max-active-runs 1 >/dev/null
for _ in $(seq 1 60); do
  sleep 3
  days=$(docker compose exec -T warehouse psql -U billing -d billing -tAc \
    "select count(distinct business_date) from mart.daily_revenue")
  [ "$days" -ge 7 ] && exit 0
done
echo "the backfill did not finish" >&2; exit 1
