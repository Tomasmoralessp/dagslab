#!/usr/bin/env bash
# Plays the part of the POS: uploads the export of one or more business days.
#   bash deliver.sh 2026-12-05 [2026-12-06 ...]
set -euo pipefail
cd "$(dirname "$0")"
for day in "$@"; do
  mkdir -p "data/landing/$day"
  cp "pos-outbox/$day/tickets.csv" "data/landing/$day/tickets.csv"
  cp "pos-outbox/$day/_SUCCESS" "data/landing/$day/_SUCCESS"  # always the last one
  echo "delivered $day"
done
