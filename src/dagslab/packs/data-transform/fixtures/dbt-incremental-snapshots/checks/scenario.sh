#!/usr/bin/env bash
# Placed by dagslab during a check: run dbt day after day on an empty database, export the
# results and put the learner's database back.
# usage: scenario.sh DAY...   (then a full refresh of the last one)
set -uo pipefail
db=/work/data/billing.duckdb
[ -f "$db" ] && mv "$db" "$db.saved"
restore() { rm -f "$db"; [ -f "$db.saved" ] && mv "$db.saved" "$db"; return 0; }
trap restore EXIT
cd /work/dbt
build() {
  dbt --no-use-colors build --vars "{as_of: '$1'}" "${@:2}" >/tmp/scenario.log 2>&1 \
    || { echo "dbt build con as_of=$1 falla:"; tail -30 /tmp/scenario.log; exit 1; }
}
for day in "$@"; do build "$day"; done
python /work/data/.dagslab/dump.py incremental
build "${@: -1}" --full-refresh
python /work/data/.dagslab/dump.py full_refresh
