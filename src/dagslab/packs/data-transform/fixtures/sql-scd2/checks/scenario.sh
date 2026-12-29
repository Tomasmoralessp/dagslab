#!/usr/bin/env bash
# Placed by dagslab during a check: run some days on an empty database, export the history and
# put the learner's database back.
# usage: scenario.sh DATE...
set -uo pipefail
cd /opt/airflow/data
db=warehouse/scd2.duckdb
[ -f "$db" ] && mv "$db" "$db.saved"
restore() { rm -f "$db"; [ -f "$db.saved" ] && mv "$db.saved" "$db"; return 0; }
trap restore EXIT
for day in "$@"; do
  airflow dags test products_scd2 "$day" >/tmp/scenario.log 2>&1 \
    || { echo "el run de $day falla:"; grep -v '\[warning' /tmp/scenario.log | grep -E 'Error|Exception' | tail -8; exit 1; }
done
python .dagslab/history.py
