# shellcheck shell=bash
# Sourced by scripts/deploy.sh. Creates the Secrets an app asks for, with random values, if they don't exist yet.
#
#   create_generated_secrets APP NS
#
# An app lists them in apps/APP/generated-secrets, one per line: "<secret-name> <key>" (# starts a comment).
# Each missing Secret is created in NS with that one key set to 48 random hex characters (192 bits; letters and
# digits only, so it is safe inside a URL such as DATABASE_URL). The value goes to kubectl on stdin: it is never
# printed and never on a command line. A Secret that already exists is kept: the deploy accounts may create
# Secrets but not read, change or delete them (private-homelab's homelab-app-deployer), so a value is never
# replaced. To rotate one, delete the Secret by hand and deploy again.

create_generated_secrets() {
  local app="$1" ns="$2"
  local file="apps/${app}/generated-secrets"
  [ -f "${file}" ] || return 0
  local name key extra line_no=0
  while read -r name key extra || [ -n "${name}" ]; do
    line_no=$((line_no + 1))
    case "${name}" in '' | '#'*) continue ;; esac
    if ! [[ "${name}" =~ ^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$ ]] || ! [[ "${key}" =~ ^[-._a-zA-Z0-9]{1,253}$ ]] \
        || [ -n "${extra}" ]; then
      echo "${file}:${line_no}: expected '<secret-name> <key>' (lowercase name; key of letters, digits, - . _)" >&2
      return 1
    fi
    _create_generated_secret "${ns}" "${name}" "${key}" || return 1
  done < "${file}"
}

_create_generated_secret() {
  local ns="$1" name="$2" key="$3" out
  if out="$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n' \
              | kubectl -n "${ns}" create secret generic "${name}" "--from-file=${key}=/dev/stdin" 2>&1)"; then
    echo "Created Secret ${name} in ${ns} (key ${key}, random value)"
  elif [[ "${out}" == *"already exists"* ]]; then
    echo "Secret ${name} already exists in ${ns}: kept"
  else
    echo "Could not create Secret ${name} in ${ns}: ${out}" >&2
    return 1
  fi
}
