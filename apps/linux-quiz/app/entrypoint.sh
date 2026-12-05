#!/bin/sh
# Starts the web server. With a database, two workers; without one (in-memory database, used by the CI
# integration test), exactly one, because each worker would otherwise get its own empty database.
# --print-command shows the command instead of running it (used by the unit tests).
set -eu

print_only=false
if [ "${1:-}" = "--print-command" ]; then print_only=true; fi

if [ -n "${DATABASE_URL:-}" ]; then workers=2; else workers=1; fi
set -- gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers "${workers}" --threads 4 \
  --worker-tmp-dir /dev/shm --access-logfile - wsgi:app

if [ "${print_only}" = true ]; then
  echo "$*"
  exit 0
fi
exec "$@"
