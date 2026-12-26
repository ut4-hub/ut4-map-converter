#!/usr/bin/env bash
# test_client_queue.sh: tickets go first come first served, a named map jumps the queue, a dead pid's ticket expires.  Needs GNU date (Linux).
set -u; D=$(mktemp -d); HERE="$(cd "$(dirname "$0")" && pwd)"; L="$D/lock"; OUT="$D/order"; : > "$L"; : > "$OUT"
w() { ( . "$HERE/client_queue.sh"; CQ_POLL_S=0.2; exec 9>>"$L"; cq_lock 9 "$L" "$1"; echo "$1" >> "$OUT"; sleep 1 ) & }
exec 8>>"$L"; flock 8                       # somebody holds the client lock
printf 'MapC\n' > "$L.first"
w MapA; sleep 0.3; w MapB; sleep 0.3; w MapC; sleep 0.3
# a ticket of a dead process (pid 999999) that sorts first must be ignored
mkdir -p "$L.q"; : > "$L.q/1-1-999999"
sleep 0.5; flock -u 8; wait
got=$(tr '\n' ' ' < "$OUT"); [ "$got" = "MapC MapA MapB " ] && echo "PASS: $got" || { echo "FAIL: '$got'"; exit 1; }
[ -z "$(ls "$L.q")" ] && echo "PASS: queue empty" || { echo "FAIL: left $(ls "$L.q")"; exit 1; }
rm -rf "$D"
