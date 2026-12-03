#!/bin/sh
# Starts the site. Everything that must survive a restart lives in DATA_DIR (a volume):
# the SQLite database and, unless SECRET_KEY is given, a session key generated on first start.
set -eu

data_dir="${DATA_DIR:-/data}"

if [ -z "${SECRET_KEY:-}" ]; then
  key_file="${data_dir}/secret_key"
  if [ ! -s "${key_file}" ]; then
    (umask 077 && python -c 'import secrets; print(secrets.token_urlsafe(64))' > "${key_file}")
  fi
  SECRET_KEY="$(cat "${key_file}")"
  export SECRET_KEY
fi

export DATABASE_URI="${DATABASE_URI:-sqlite:///${data_dir}/comments.db}"

# One worker: SQLite allows a single writer and the login rate limits are counted in memory.
exec gunicorn --bind "0.0.0.0:${PORT:-8080}" --workers 1 --threads 4 \
  --worker-tmp-dir /dev/shm --access-logfile - flask_app:app
