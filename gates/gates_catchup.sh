#!/usr/bin/env bash
# gates_catchup.sh <Map> [<Map> ...]   one-off: the gates on finished paks, no pak, level or record is changed (results only).  One map after the other (the editor start goes through the memory gate).
set -uo pipefail
SCD="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
bad=0
for m in "$@"; do
  echo "=== gates catch-up $m"
  bash "$SCD/gates_final.sh" "$m"; rc=$?
  [ $rc = 0 ] || { echo "CATCHUP-NOT-RUN $m rc=$rc"; bad=$((bad+1)); }
done
[ $bad = 0 ] && echo "CATCHUP OK $#" || echo "CATCHUP $bad of $# did not run"
exit $((bad>0))
