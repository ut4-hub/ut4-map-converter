#!/usr/bin/env bash
# fp_report.sh        host report of the lent laptop for STATUS.md, run on the driving host (the Mac), one report per minute until stopped.
#   FP_SSH (ssh target of the laptop), BH_SSH (host-a's ssh target), FP_BQ (bq.py on host-a, default /mnt/nvme/ut4/mapport/work-mapport/auto/bq.py),
#   FP_TMP (where the lanes started here keep their pid files: TMPDIR of lane.sh), FP_LANES ("a-fp1 a-fp2 a-fp3")
# One line = what bq.py host-report takes: host-e CPU_BUSY_PERCENT FREE_RAM_GB LANES_RUNNING LANES_CONFIGURED TESTS_RUNNING.
# CPU busy is the whole machine (two /proc/stat reads 10 s apart), free RAM = MemAvailable.  Tests = ut4hl-* containers (UT4 work only is looked at).
# Besides the host line: alerts "$ID_LENT-disk" (< 25 GB free on /home) and "$ID_LENT-hot" (CPU above 88 C) in S/alerts, removed when fine.  No address is stored here.
# Stop it: touch $FP_TMP/fp_report.stop.  A laptop that does not answer: no report (status.py marks the host stale by itself).
set -u
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need ID_LENT
: "${FP_SSH:?}" "${BH_SSH:?}"
FP_BQ="${FP_BQ:-/mnt/nvme/ut4/mapport/work-mapport/auto/bq.py}"; FP_TMP="${FP_TMP:-/tmp/fp-lanes-tmp}"; FP_LANES="${FP_LANES:-a-fp1 a-fp2 a-fp3}"
S="${AUTO_S:-/mnt/nvme/ut4/mapport/work-mapport/batch59/auto}"; mkdir -p "$FP_TMP"
SSHO=(-o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=3)
bq() { if [ "$BH_SSH" = local ]; then python3 "$FP_BQ" --state "$S" "$@"; else
         local a="" x; for x in "$@"; do a="$a $(printf '%q' "$x")"; done; ssh "${SSHO[@]}" "$BH_SSH" "python3 $FP_BQ --state $S$a"; fi; }
read -r -d '' REMOTE <<'R' || true
a=$(awk '/^cpu /{print $5+$6, $2+$3+$4+$5+$6+$7+$8}' /proc/stat); sleep 10; b=$(awk '/^cpu /{print $5+$6, $2+$3+$4+$5+$6+$7+$8}' /proc/stat)
echo "$a $b" | awk '{di=$3-$1; dt=$4-$2; printf "CPU %.0f\n", (dt>0) ? 100*(1-di/dt) : 0}'
awk '/MemAvailable/{printf "FREE %.1f\n", $2/1048576}' /proc/meminfo
df -Pk /home | awk 'END{print "DISK", int($4/1048576)}'
t=0; for h in /sys/class/hwmon/hwmon*; do [ "$(cat $h/name 2>/dev/null)" = k10temp ] && t=$(($(cat $h/temp1_input)/1000)); done; echo TEMP $t
echo TESTS $(docker ps --format '{{.Names}}' 2>/dev/null | grep -c '^ut4hl-')
R
while [ ! -f "$FP_TMP/fp_report.stop" ]; do
  out=$(ssh "${SSHO[@]}" -n "$FP_SSH" "bash -c $(printf %q "$REMOTE")" 2>/dev/null) && [ -n "$out" ] && {
    cpu=$(echo "$out" | awk '/^CPU/{print $2}'); fr=$(echo "$out" | awk '/^FREE/{print $2}'); dk=$(echo "$out" | awk '/^DISK/{print $2}'); tp=$(echo "$out" | awk '/^TEMP/{print $2}'); ts=$(echo "$out" | awk '/^TESTS/{print $2}')
    run=0; for l in $FP_LANES; do p=$(cat "$FP_TMP/auto-lanes-$l/$l.pid" 2>/dev/null) && [ -n "$p" ] && kill -0 "$p" 2>/dev/null && run=$((run+1)); done
    bq host-report "$ID_LENT" "${cpu:-0}" "${fr:-0}" "$run" "$(echo $FP_LANES | wc -w | tr -d ' ')" "${ts:-0}" >/dev/null 2>&1
    if [ "${dk:-99}" -lt 25 ]; then bq alert "$ID_LENT-disk" "$ID_LENT: ${dk} GB free on /home (floor 20)" >/dev/null 2>&1; else bq alert-clear "$ID_LENT-disk" >/dev/null 2>&1; fi
    if [ "${tp:-0}" -gt 88 ]; then bq alert "$ID_LENT-hot" "$ID_LENT: CPU ${tp} C (tests stop at 88, builds at 95)" >/dev/null 2>&1; else bq alert-clear "$ID_LENT-hot" >/dev/null 2>&1; fi
    echo "$(date -u +%FT%TZ) cpu=${cpu}% free=${fr}GB disk=${dk}GB temp=${tp}C tests=${ts} lanes=${run}" >> "$FP_TMP/fp_report.log"
  }
  sleep 40
done
