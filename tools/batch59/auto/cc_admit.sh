#!/usr/bin/env bash
# cc_admit.sh <Map> <sha12>     Step 1 of the loop: take over the player-collision result of exactly this pak into batch59/collision_ok.tsv.
#   - the pak under recovered/<Map>/paks on the batch host must start with <sha12> (else REFUSED, nothing done);
#   - a row for this map and this sha256 is already there: nothing to do (exit 0);
#   - the pak is checked on the check host (cc_check.py --guard: read-only, no second cook).  Only "player collision complete" for this sha AND "NAV: all"
#     makes a row; anything else (not judged, missing, tool error) writes NO row and prints one TROUBLE line (exit 3);
#   - after the row: a hold whose text starts with "WAIT build cache" is moved to hold.done-<sha12> (the copy stays); a PULL hold or any other hold is never touched,
#     and a map that still has a hold gets the row only (no p3-add, no ready, no exception).  With no hold left: bq.py p3-add look,drop,walk.
#   CCA_ROW_ONLY=1 (a CTF/DM map): the row only; no hold is touched and nothing is queued.
# Env: SSH_BATCH, SSH_CHECK (hosts.local.env; SSH_BATCH in the environment with CCA_CHECK_LOCAL=1 = "this machine is the check host": no local file needed), CCA_REC / CCA_W (recovered dir / work-mapport dir on the batch host), CCA_CHECK_CMD (the checker command, default
# "python3 cc_check.py" in CCA_CHECK_DIR), CCA_TMP (scratch dir on the check host), CCA_LOCAL=1 (everything on this machine: tests), CCA_BQ (bq.py command).
set -u
M="${1:?map}"; S="${2:?sha12}"; [ "${#S}" -ge 12 ] || { echo "REFUSED: give at least 12 characters of the pak sha256"; exit 1; }
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
if [ "${CCA_LOCAL:-0}" != 1 ] && ! { [ "${CCA_CHECK_LOCAL:-0}" = 1 ] && [ -n "${SSH_BATCH:-}" ]; }; then for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; hostenv_need SSH_BATCH SSH_CHECK; fi
REC="${CCA_REC:-/mnt/nvme/ut4/mapport/recovered}"; W="${CCA_W:-/mnt/nvme/ut4/mapport/work-mapport}"; T="${CCA_TMP:-/tmp/cc_admit}"
CHK="${CCA_CHECK_CMD:-python3 ${CCA_CHECK_DIR:-/tmp/ccc}/cc_check.py}"; BQ="${CCA_BQ:-python3 $W/auto/bq.py --state $W/batch59/auto}"
bh() { if [ "${CCA_LOCAL:-0}" = 1 ]; then bash -c "$1"; else ssh -n -o BatchMode=yes -o ConnectTimeout=20 "$SSH_BATCH" "$1"; fi; }
ch() { if [ "${CCA_LOCAL:-0}" = 1 ] || [ "${CCA_CHECK_LOCAL:-0}" = 1 ]; then bash -c "$1"; else ssh -n -o BatchMode=yes -o ConnectTimeout=20 "$SSH_CHECK" "$1"; fi; }
TMO=""; command -v timeout >/dev/null 2>&1 && TMO="timeout 300"
P="$REC/$M/paks/$M-Recovered-LinuxNoEditor.pak"; TSV="$W/batch59/collision_ok.tsv"
F=$(bh "sha256sum '$P' 2>/dev/null" | cut -c1-64); [ -n "$F" ] || { echo "REFUSED $M: no pak at the batch host"; exit 1; }
[ "${F:0:${#S}}" = "$S" ] || { echo "REFUSED $M: the pak there is ${F:0:12}, not $S"; exit 1; }
bh "awk -F'\\t' -v m='$M' -v f='$F' '\$1==m && \$2==f{h=1} END{exit !h}' '$TSV' 2>/dev/null" && { echo "ROW EXISTS $M ${F:0:12}: nothing to do"; exit 0; }
ch "mkdir -p '$T/w'" || { echo "TROUBLE $M ${F:0:12}: no scratch dir on the check host"; exit 3; }
if [ "${CCA_LOCAL:-0}" = 1 ]; then cp "$P" "$T/$M.pak" || exit 3
elif [ "${CCA_CHECK_LOCAL:-0}" = 1 ]; then bh "cat '$P'" > "$T/$M.pak" || { echo "TROUBLE $M ${F:0:12}: the pak did not arrive on the check host"; exit 3; }
else bh "cat '$P'" | ssh -o BatchMode=yes -o ConnectTimeout=20 "$SSH_CHECK" "cat > '$T/$M.pak'" || { echo "TROUBLE $M ${F:0:12}: the pak did not arrive on the check host"; exit 3; }; fi
O=$(ch "cd '${CCA_CHECK_DIR:-/tmp/ccc}' 2>/dev/null; CCC_TMP='$T/w' $TMO $CHK --map '$M' --pak '$T/$M.pak' --guard -v 2>&1; echo rc=\$?; rm -f '$T/$M.pak'")
if ! { echo "$O" | grep -q "^rc=0" && echo "$O" | grep -q "${F:0:12} PLAYER-COLLISION complete" && echo "$O" | grep -q "NAV: all"; }; then
  echo "TROUBLE $M ${F:0:12}: collision result incomplete, no row: $(echo "$O" | grep -v '^$' | head -3 | tr '\n' ' ' | cut -c1-300)"; exit 3; fi
n=$(echo "$O" | grep -oE "complete, [0-9]+" | grep -oE "[0-9]+" | head -1)
bh "awk -F'\\t' -v m='$M' -v f='$F' '\$1==m && \$2==f{h=1} END{exit !h}' '$TSV' 2>/dev/null || printf '%s\\t%s\\tcomplete\\t%s\\t%s\\t\\tnav-ok\\n' '$M' '$F' '$n' \"\$(date -u +%F)\" >> '$TSV'" || { echo "TROUBLE $M: could not write the row"; exit 3; }
echo "ROW $M ${F:0:12} complete $n meshes, nav ok"
[ "${CCA_ROW_ONLY:-0}" = 1 ] && { echo "row only (CCA_ROW_ONLY): no hold touched, nothing queued"; exit 0; }
H="$W/batch59/claims/$M/hold"
if bh "test -e '$H'"; then
  if bh "head -c 16 '$H' | grep -q '^WAIT build cache'"; then bh "mv '$H' '$H.done-${F:0:12}'" && echo "hold WAIT build cache taken away (copy hold.done-${F:0:12})"
  else echo "other hold stays, not touched, no p3-add: $(bh "head -c 120 '$H'" | tr '\n' ' ')"; exit 0; fi
fi
bh "$BQ p3-add look,drop,walk '$M' --note 'collision admitted ${F:0:12}'" && echo "p3-add look,drop,walk queued"
