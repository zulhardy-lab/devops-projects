# shellcheck shell=bash
# UAT / PRD environments: where each one runs and how it is reached. Sourced by deploy.sh, ci-apps.sh, hpa-demo.sh.
#
#   env      runs on       app address (nip.io turns the IP inside the name into that IP)
#   uat      the workers   <app>.192.168.0.120.nip.io
#   prd      the workers   <app>.192.168.0.121.nip.io
#
# Both environments run on all workers (no node pinning; they are separated by namespace and credentials).
# Traefik answers on every worker, so either address reaches either environment's Ingress. The addresses are floating
# IPs (private-homelab: ansible/playbooks/keepalived.yml, docs/FLOATING-IPS.md): each is held by one healthy worker and
# moves to another within seconds if that worker goes down, so an app stays reachable when any one worker is lost.
# Each environment has its own address, which also gives the two environments different Ingress host names.

env_check() { case "${1:-}" in uat|prd) ;; *) echo "ENV must be uat or prd, got '${1:-}'" >&2; return 1 ;; esac; }

env_node_ip() {
  case "$1" in
    uat) echo "192.168.0.120" ;;   # floating IP, usually on k8s01
    prd) echo "192.168.0.121" ;;   # floating IP, usually on k8s02
  esac
}

# env_host APP ENV -> the app's Ingress host name in that environment
env_host() { echo "$1.$(env_node_ip "$2").nip.io"; }

# app_has_ingress APP -> succeeds if the app has an Ingress: a numbered k8s/ manifest with "ingress" in its name, or a
# chart template with "ingress" in its name. (Run from the repository root.)
app_has_ingress() {
  compgen -G "apps/$1/k8s/[0-9][0-9]-*ingress*.yaml" > /dev/null || compgen -G "apps/$1/chart/templates/*ingress*.yaml" > /dev/null
}
