#!/usr/bin/env bash
# hostenv.sh - source it: loads the LOCAL host file (real host ids, ssh targets, users, paths).  The file is not in git.
#   . "$HERE/hostenv.sh"; hostenv_need ID_BATCH SSH_BATCH       # stops with a clear message when the file or a key is missing
# Where it is looked for (first hit): $MAPPORT_LOCAL (a directory), <dir of this file>/local, <dir>/tools/batch59/local, ~/.config/ut4-map-converter/local.
# The file is hosts.local.env there; hostenv_dir says the directory (lanes.conf / hosts.conf of the real tables lie beside it).
# Template: tools/batch59/local/hosts.local.env.example (neutral).  Nothing here names a host.
_HE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
hostenv_dir() {
  local d
  for d in "${MAPPORT_LOCAL:-}" "$_HE_DIR/local" "$_HE_DIR/tools/batch59/local" "$HOME/.config/ut4-map-converter/local"; do
    [ -n "$d" ] && [ -f "$d/hosts.local.env" ] && { echo "$d"; return 0; }
  done
  return 1
}
HOSTENV_DIR="$(hostenv_dir)" || HOSTENV_DIR=""
if [ -n "$HOSTENV_DIR" ]; then set -a; . "$HOSTENV_DIR/hosts.local.env"; set +a; fi
hostenv_need() {   # hostenv_need KEY...   (a script that cannot work without the local file calls this first)
  if [ -z "$HOSTENV_DIR" ]; then
    echo "$(basename "$0"): the local host file hosts.local.env is missing.  Copy tools/batch59/local/hosts.local.env.example to tools/batch59/local/hosts.local.env" >&2
    echo "  (or set MAPPORT_LOCAL=<dir>) and fill in the real hosts; it is not in git.  install_legs.sh puts it on the hosts." >&2
    exit 78
  fi
  local k; for k in "$@"; do
    [ -n "${!k:-}" ] || { echo "$(basename "$0"): $k is not set in $HOSTENV_DIR/hosts.local.env" >&2; exit 78; }
  done
}
hostenv_var() {    # hostenv_var ID FIELD -> value of H_<id>_<FIELD> (non-alphanumerics of the id become _)
  local n="H_${1//[^A-Za-z0-9]/_}_$2"; printf '%s' "${!n:-}"
}
hostenv_conf() {   # hostenv_conf NAME HERE -> the real table NAME (lanes.conf, hosts.conf): local dir first, then the old layout (file beside the scripts)
  if [ -n "$HOSTENV_DIR" ] && [ -f "$HOSTENV_DIR/$1" ]; then echo "$HOSTENV_DIR/$1"
  elif [ -f "$2/$1" ]; then echo "$2/$1"
  else echo "${HOSTENV_DIR:-$2/local}/$1"; fi
}
