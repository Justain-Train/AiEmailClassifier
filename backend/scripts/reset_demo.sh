#!/bin/sh
# Reset the demo database and reseed it (BE-6 / X-8). Run from anywhere in the repo:
#
#   backend/scripts/reset_demo.sh            # asks first, then wipes and seeds 30 emails
#   backend/scripts/reset_demo.sh -n 50 -y   # 50 emails, no prompt
#   backend/scripts/reset_demo.sh --local    # seed with the local uv env instead of the container
#
# DELETES every email, classification and agent run in the compose `phish` database (the test
# database `phish_test` is never touched). Seeding goes through the real model and agents set in
# .env, so it uses Gemini and costs money on a paid key (about $0.003 per routed email at the
# 2026-12-02 prices). Bodies are never printed.
set -eu

N=30
YES=0
LOCAL=0
while [ $# -gt 0 ]; do
  case "$1" in
    -n) N="$2"; shift 2 ;;
    -y|--yes) YES=1; shift ;;
    --local) LOCAL=1; shift ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown option: $1 (see --help)" >&2; exit 2 ;;
  esac
done
case "$N" in ''|*[!0-9]*) echo "-n needs a whole number" >&2; exit 2 ;; esac

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"

psql_db() { docker compose exec -T db psql -U phish -d phish -v ON_ERROR_STOP=1 -Atc "$1"; }

echo "Starting the stack (db + backend + frontend)..."
if [ "$LOCAL" = 1 ]; then
  docker compose up -d --wait db
else
  docker compose up -d --wait
fi

COUNT="$(psql_db "SELECT count(*) FROM emails")"
if [ "$YES" != 1 ]; then
  printf 'This deletes all %s stored emails and their results, then seeds %s new ones. Continue? [y/N] ' "$COUNT" "$N"
  read -r answer
  case "$answer" in y|Y|yes|YES) ;; *) echo "Cancelled; nothing changed."; exit 1 ;; esac
fi

psql_db "TRUNCATE emails, classifications, agent_runs CASCADE"
echo "Cleared $COUNT emails."

echo "Seeding $N emails from val_sel (real model + agents from .env)..."
if [ "$LOCAL" = 1 ]; then
  (cd backend && uv run python -m app.seed -n "$N")
else
  docker compose exec -T backend python -m app.seed -n "$N"
fi

echo
psql_db "SELECT status, count(*) FROM emails GROUP BY 1 ORDER BY 1" | sed 's/|/: /; s/^/  /'
FAILED="$(psql_db "SELECT count(*) FROM emails WHERE status = 'agent_failed'")"
if [ "$FAILED" != 0 ]; then
  echo "  $FAILED email(s) ended agent_failed; retry them with 'Re-run investigation' in the dashboard."
fi
echo "Dashboard: http://localhost:8080 (Docker) or http://localhost:5173 (npm run dev)"
