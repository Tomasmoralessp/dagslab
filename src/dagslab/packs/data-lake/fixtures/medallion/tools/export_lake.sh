#!/usr/bin/env bash
# Used by the checks: silver and gold of the lake $1 as CSV files in $2.
set -euo pipefail
save() { python "$(dirname "$0")/export.py" "$1" "$out/$2.csv"; }
lake=$1 out=$2
mkdir -p "$out"
save "select ticket_id, location_id, business_date, status, total
        from delta.\`$lake/silver/tickets\` order by ticket_id" tickets
save "select ticket_id, reason from delta.\`$lake/silver/quarantine\` order by ticket_id" quarantine
save "select business_date, location_id, location_name, tickets, revenue, avg_ticket
        from delta.\`$lake/gold/daily_sales\` order by business_date, location_id" daily_sales
save "select business_date, category, units, revenue
        from delta.\`$lake/gold/category_sales\` order by business_date, category" category_sales
