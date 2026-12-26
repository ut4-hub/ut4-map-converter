#!/usr/bin/env bash
# job_bp_repair.sh <Map>...        (ONE rerun-slot job; on the host that BUILT the maps)
# Blueprint actors that import_gameplay.py left unconfigured after a construction-script error (Generic_Lift: the lifts
# of CTF-Face2-UT99_metal-4, FR-Cliffhanger): probe (tools/batch59/bp_props_probe.py, read-only) -> when the probe FAILS,
# backup the .umap, run the gameplay leg in repair mode (MAPPORT_GAMEPLAY_ONLY=<class>: adopts the orphan, sets the author's
# instance properties, re-runs the construction script), probe again -> OK: nav,closure,cook,pak through the nav-last
# pass job (its backups, record -> pending, check queue); not OK: the .umap is restored and nothing else happens.
# Env: BPR_DIR (dir with import_gameplay.py, bp_props_probe.py, job_navlast_pass.sh, nav_probe.py; default this script's),
#      BPR_CLASS (Generic_Lift), BPR_PROBE_ONLY=1 (no repair), FINISH_ID, NAVPASS_REMOTE=1 on host-b,
#      BPR_NAVPOINTS=1: also nav_probe.py with MAPPORT_NAVPROBE_PICKUPS=1 and the points of <BPR_DIR>/<Map>.points (read-only).
# Log: <BPR_DIR>/bp_repair.log, one line per step; status files <BPR_DIR>/<Map>_bpprobe_{before,after}.txt, <Map>_gameplay_repair.txt
set -uo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"; B=${BPR_DIR:-$HERE}; CL=${BPR_CLASS:-Generic_Lift}
D=${MAPPORT_DATA_DIR:-$([ "${NAVPASS_REMOTE:-0}" = 1 ] && echo /mnt/nvme/ut4/mapport-w || echo /mnt/nvme/ut4/mapport)}
cd "$D" && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
export FINISH_ID=${FINISH_ID:-$([ "${NAVPASS_REMOTE:-0}" = 1 ] && echo 25 || echo 4)} MAPPORT_WORKER_ID=${FINISH_ID:-4}
export MAPPORT_WORKER_ID=$FINISH_ID
W=$MAPPORT_WORK; U=$MAPPORT_CONTENT/RecoveredMaps; L=$B/bp_repair.log
say() { echo "$(date -u +%FT%TZ) $*" >> "$L"; }
md5() { md5sum "$1" | cut -c1-12; }
probe() {  # <Map> <tag> -> verdict line
  MAPPORT_PROBE_CLASS=$CL MAPPORT_OUTPKG=/Game/RecoveredMaps/$1 MAPPORT_JSON=$W/$1-actors.json MAPPORT_STATUS=$B/$1_bpprobe_$2.txt \
    bash "$W/run_editor.sh" "$B/bp_props_probe.py" "$B/$1_bpprobe_$2.log" > /dev/null 2>&1 < /dev/null
  grep -a '^BPPROPS-CHECK' "$B/$1_bpprobe_$2.txt" 2>/dev/null | tail -1
}
for M in "$@"; do
  [ -s "$U/$M.umap" ] || { say "$M SKIP no umap on this host"; continue; }
  b=$(md5 "$U/$M.umap"); V=$(probe "$M" before); say "$M before umap=$b->$(md5 "$U/$M.umap") ${V:-no verdict}"
  if [ "${BPR_NAVPOINTS:-0}" = 1 ]; then
    MAPPORT_NAVPROBE_PICKUPS=1 MAPPORT_NAVPROBE_POINTS="$(cat "$B/$M.points" 2>/dev/null | tr '\n' ';')" MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_JSON=$W/$M-actors.json \
      MAPPORT_STATUS=$B/${M}_navpoints.txt bash "$W/run_editor.sh" "$B/nav_probe.py" "$B/${M}_navpoints.log" > /dev/null 2>&1 < /dev/null
    say "$M navpoints umap=$(md5 "$U/$M.umap") $(grep -a '^EXTRA\|^NAV-CHECK' "$B/${M}_navpoints.txt" | tr '\n' ' ')"
  fi
  case "$V" in "BPPROPS-CHECK FAIL"*) ;; *) continue;; esac
  [ "${BPR_PROBE_ONLY:-0}" = 1 ] && continue
  if docker ps --format '{{.Names}}' | grep -qF -- "-$M-"; then say "$M SKIP another container works on the map"; continue; fi
  mkdir -p "$B/backup/$M"; [ -s "$B/backup/$M/$M.umap" ] || cp -p "$U/$M.umap" "$B/backup/$M/$M.umap" || { say "$M SKIP backup failed"; continue; }
  MAPPORT_GAMEPLAY_ONLY=$CL MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_JSON=$W/$M-actors.json \
    MAPPORT_STATUS=$B/${M}_gameplay_repair.txt bash "$W/run_editor.sh" "$B/import_gameplay.py" "$B/${M}_gameplay_repair.log" > /dev/null 2>&1 < /dev/null
  say "$M repair leg: $(grep -ac '^SPAWN-ADOPT' "$B/${M}_gameplay_repair.txt") adopted, $(grep -ac 'ADOPT-CHECK FAIL\|^SPAWN-FAIL' "$B/${M}_gameplay_repair.txt") failed, done=$(grep -ac '^done' "$B/${M}_gameplay_repair.txt") umap=$(md5 "$U/$M.umap")"
  V2=$(probe "$M" after); say "$M after ${V2:-no verdict}"
  if ! grep -q '^done' "$B/${M}_gameplay_repair.txt" || grep -q 'ADOPT-CHECK FAIL\|^SPAWN-FAIL' "$B/${M}_gameplay_repair.txt" || [ "${V2#BPPROPS-CHECK OK}" = "$V2" ]; then
    cp -p "$B/backup/$M/$M.umap" "$U/$M.umap.bpr.tmp" && mv "$U/$M.umap.bpr.tmp" "$U/$M.umap"; mapport_rw "$U/$M.umap"; say "$M NOT REPAIRED: .umap restored ($(md5 "$U/$M.umap"))"; continue
  fi
  echo "$M" > "$B/$M.bpr.list"; rm -rf "$B/pass/done/$M"
  bash "$B/job_navlast_pass.sh" "$B/$M.bpr.list" "$B/pass" > "$B/$M.bpr.pass.out" 2>&1 < /dev/null
  say "$M finish: $(grep -a "	$M	" "$B/pass/navpass.tsv" | tail -1 | cut -f3,4,7,8,9,10 | tr '\t' ' ')"
done
say "END $*"
