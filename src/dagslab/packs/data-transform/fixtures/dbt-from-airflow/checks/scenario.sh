#!/usr/bin/env bash
# Placed by dagslab during a check: run the DAG on some dates, export the marts and delete the
# days of the scenario from raw.
# usage: scenario.sh success|failed "FROM TO" (days to forget) "FROM TO" (days to export) DATE...
set -uo pipefail
want=$1 forget=$2 export=$3; shift 3
here=/opt/airflow/data/.dagslab
trap 'python $here/marts.py forget $forget >/dev/null 2>&1' EXIT
for date in "$@"; do
  if airflow dags test billing_dbt "$date" >/tmp/scenario.log 2>&1; then state=success; else state=failed; fi
  if [ "$state" != "$want" ]; then
    echo "el run de $date acaba en $state y se esperaba $want"
    [ "$state" = failed ] && grep -v '\[warning' /tmp/scenario.log | grep -E 'Error|FAIL|Exception' | tail -8
    exit 1
  fi
done
python $here/marts.py dump $export
