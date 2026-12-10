#!/bin/sh
# Reproducible shift-qualification walkthrough on the bundled sample.
# Pure Python 3.11 standard library only. Run from the repository root:
#   sh scripts/walkthrough.sh
set -eu

export PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1
DB="${DB:-$(mktemp -d)/shift.sqlite}"
SURVEY=desk-17
STATION=scan-north

echo "== 1. build a shift from the two shards =="
python3 -m copystand --db "$DB" init examples/survey.json
python3 -m copystand --db "$DB" ingest "$SURVEY" examples/head.ndjson
python3 -m copystand --db "$DB" ingest "$SURVEY" examples/foot.ndjson
# Replaying an identical shard must not double-count anything.
python3 -m copystand --db "$DB" ingest "$SURVEY" examples/head.ndjson
python3 -m copystand --db "$DB" close "$SURVEY"

echo "== 2. legacy marginal diagnostic (rank) vs same-draw qualification (draw) =="
python3 -m copystand --db "$DB" preview "$SURVEY" 1 0
python3 -m copystand --db "$DB" qualify "$SURVEY" 1 0

echo "== 3. single-setup shift policy and dispatch =="
python3 -m copystand --db "$DB" strategy "$SURVEY"
DISPATCH=$(python3 -m copystand --db "$DB" dispatch "$SURVEY")
CARD=$(printf '%s' "$DISPATCH" | python3 -c 'import json,sys; print(json.load(sys.stdin)["handoff"]["card"])')
echo "dispatched card: $CARD"

echo "== 4. controller reports a different legal setup (2,0) =="
python3 -m copystand --db "$DB" readback "$CARD" "$STATION" 2 0

echo "== 5. both claims must be refused; no valid slip is produced =="
python3 -m copystand --db "$DB" claim "$CARD" detail scanner-day || true
python3 -m copystand --db "$DB" claim "$CARD" seam scanner-day || true
python3 -m copystand --db "$DB" receipt "$CARD"
python3 -m copystand --db "$DB" board

echo "== 6. cross-station readback is rejected =="
python3 -m copystand --db "$DB" readback "$CARD" other-station 2 0 || true

echo "== 7. reopen the database: card, receipt and (empty) claims persist =="
python3 -m copystand --db "$DB" card "$CARD"
python3 - "$DB" <<'PY'
import sqlite3, sys
con = sqlite3.connect(sys.argv[1])
print("persisted claims:", con.execute("SELECT * FROM claim").fetchall())
print("persisted readback:", con.execute("SELECT reading FROM handoff").fetchall())
PY
echo "database left at: $DB"
