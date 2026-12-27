#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -z "${RENDER:-}" ] && [ -z "${BOBI_HOSTED:-}" ] && [ -z "${SUPABASE_URL:-}" ]; then
  exec uvicorn analyst_engine.pilot:create_pilot_app --factory --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --no-access-log
fi
exec uvicorn bobi_consulting:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --no-access-log
