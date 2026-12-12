#!/bin/sh
# Starts the web server. With a database, two workers; without one (in-memory database, used by the CI
# integration test), exactly one, because each worker would otherwise get its own empty database.
# RUN_PREPARE=1 (with a database) first migrates it and seeds the demo data, for hosts with no init step
# (on Kubernetes the Deployment's initContainer does this and the variable is not set). It takes the same
# Postgres advisory lock, so several instances can start at once, and a failure stops the start.
# --print-command shows the commands instead of running them (used by the unit tests).
set -eu

print_only=false
if [ "${1:-}" = "--print-command" ]; then print_only=true; fi

if [ -n "${DATABASE_URL:-}" ]; then workers=2; else workers=1; fi
prepare=false
if [ "${RUN_PREPARE:-}" = "1" ] && [ -n "${DATABASE_URL:-}" ]; then prepare=true; fi
set -- gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers "${workers}" --threads 4 \
  --worker-tmp-dir /dev/shm --config gunicorn.conf.py --access-logfile - wsgi:app

if [ "${print_only}" = true ]; then
  if [ "${prepare}" = true ]; then echo "flask --app wsgi restock prepare"; fi
  echo "$*"
  exit 0
fi
if [ "${prepare}" = true ]; then flask --app wsgi restock prepare; fi
exec "$@"
