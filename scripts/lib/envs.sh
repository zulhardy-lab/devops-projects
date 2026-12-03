# shellcheck shell=bash
# UAT / PRD environments: where each one runs and how it is reached. Sourced by deploy.sh, ci-apps.sh, hpa-demo.sh.
#
#   env      runs on         app address (nip.io turns the IP inside the name into that IP)
#   uat      k8s01 + k8s02   <app>.192.168.0.111.nip.io
#   prd      k8s01 + k8s02   <app>.192.168.0.112.nip.io
#
# Both environments run on both workers (no node pinning; they are separated by namespace and credentials).
# Traefik answers on both workers, so either address reaches either environment's Ingress; each environment just gets
# its own worker's address, which also gives the two environments different Ingress host names.

env_check() { case "${1:-}" in uat|prd) ;; *) echo "ENV must be uat or prd, got '${1:-}'" >&2; return 1 ;; esac; }

env_node_ip() {
  case "$1" in
    uat) echo "192.168.0.111" ;;   # k8s01
    prd) echo "192.168.0.112" ;;   # k8s02
  esac
}

# env_host APP ENV -> the app's Ingress host name in that environment
env_host() { echo "$1.$(env_node_ip "$2").nip.io"; }
