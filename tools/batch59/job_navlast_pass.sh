#!/usr/bin/env bash
# job_navlast_pass.sh <list file> [out dir]        (ONE rerun-slot job; runs on the host that BUILT the listed maps)
# Nav-last repair pass: for every map of the list, in order, backup (pak, ready record, rebake/nav status, .umap, BuiltData),
# then `nav,closure,cook,pak` with the nav build forced (the ticking-editor nav build as the last save of the map), through
# the host's finish wrapper, so the record goes pending and the map is queued for the normal client check again.
# No re-convert, no lighting bake.  A hold file (claims/<Map>/hold) is not touched: the record of a held map stays held.
#   list file   one map per line: `<Map> [<12-hex md5 of the .umap the nav census judged FAIL>]`, `#` comments.
#               A map whose .umap is no longer that file (rebuilt since the census) is PROBED first and skipped when its
#               nav is usable; without an md5 the map is repaired unconditionally.  `<Map> obj` (with NAVPASS_OBJFIX=1) =
#               objective repair only: the finish is skipped when the objective leg changed nothing.
#   out dir     default $MAPPORT_WORK/takeover/scoring2/navpass : navpass.tsv (one result line per map), backup/<Map>/,
#               done/<Map> (a map is taken once: the same job may sit in two rerun slots of a host and share one list).
# Env: NAVPASS_REMOTE=1  a build host other than the batch host (host-b): tools/batch59/finish_map_remote.sh,
#                        the ready record is read from the batch host (NAVPASS_BH / NAVPASS_BD);
#      unset             the batch host itself (host-a): work-mapport/oracle/cal/finish_map2.sh;
#      FINISH_ID         the slot's worker id (host-a slot 1 = 3, slot 2 = 4; host-b = 25), FINISH_NOQ=1 = no check-queue entry,
#      NAVPASS_OBJFIX=1  Flag Run maps (dump has Blitz objectives): run the objective leg fix_blitz_bases.py (from
#                        NAVPASS_LEG_DIR, default the live work dir; needs blitz_objectives.py beside it) BEFORE the nav
#                        build: duplicates / fallback-coordinate objectives removed, the source's kept.  Its status goes to
#                        <Map>_blitzbases.txt; a leg without "done" restores the .umap from the backup and fails the map.
#      NAVPASS_DRY=1     print what would be done per map (no backup, no editor), NAVPASS_STOP file in the out dir ends the
#                        loop after the map it is on.
# TSV columns: utc  map  result  secs  umap_md5_before  umap_md5_after  pak_md5_before  pak_md5_after  nav_check  finish  objective_check
#   result = REPAIRED (finish OK and NAV-CHECK OK) | OBJFAIL (as REPAIRED but the objective leg's verdict is not OK) | NAVFAIL (finish OK, probe still FAIL: the map holds itself) |
#            FAILED rc=N | SKIP-OK (nav already usable) | SKIP <why>
set -uo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need SSH_BATCH
LIST=${1:?list file}; LIST=$(readlink -f "$LIST")
D=${MAPPORT_DATA_DIR:-$([ "${NAVPASS_REMOTE:-0}" = 1 ] && echo /mnt/nvme/ut4/mapport-w || echo /mnt/nvme/ut4/mapport)}
cd "$D" && . ./mapport_host.env && . ut4-map-converter/mapport_env.sh
W=$MAPPORT_WORK; U=$MAPPORT_CONTENT/RecoveredMaps; O=${2:-$W/takeover/scoring2/navpass}; mkdir -p "$O/backup" "$O/done"
BH=${NAVPASS_BH:-$SSH_BATCH}; BD=${NAVPASS_BD:-/mnt/nvme/ut4/mapport}; REMOTE=${NAVPASS_REMOTE:-0}
export FINISH_ID=${FINISH_ID:-$([ "$REMOTE" = 1 ] && echo 25 || echo 4)}
md5() { [ -s "$1" ] && md5sum "$1" | cut -c1-12 || echo -; }
row() { local IFS=$'\t'; printf '%s\t%s\n' "$(date -u +%FT%TZ)" "$*" >> "$O/navpass.tsv"; }
record() { if [ "$REMOTE" = 1 ]; then ssh -n -o BatchMode=yes "$BH" "cat $BD/work-mapport/ready/$1.json" 2>/dev/null; else cat "$W/ready/$1.json" 2>/dev/null; fi; }
recfield() { python3 -c '
import json, os, sys
try: j = json.load(sys.stdin)
except Exception: j = {}
p = os.path.basename(((j.get("paks") or {}).get("linux") or {}).get("path") or "")
ms = j.get("mapsrc") or ""
print({"origin": j.get("origin") or "", "mapsrc": os.path.dirname(ms) if ms.endswith("/mapsrc") else "", "pak": p}[sys.argv[1]])' "$1"; }
probe() {   # read-only nav_probe.py (the installed one) on the saved map -> NAV-CHECK line
  MAPPORT_WORKER_ID=$FINISH_ID MAPPORT_OUTPKG=/Game/RecoveredMaps/$1 MAPPORT_JSON=$W/$1-actors.json MAPPORT_STATUS=$O/$1_navprobe.txt \
    bash "$W/run_editor.sh" "$W/nav_probe.py" "$O/$1_navprobe.log" >/dev/null 2>&1 < /dev/null
  grep -a '^NAV-CHECK' "$O/$1_navprobe.txt" 2>/dev/null | tail -1
}
while read -r M CMD5 _ <&9; do                # the list is read on fd 9: ssh/rsync inside the wrappers must not eat it
  case "$M" in ""|\#*) continue;; esac
  [ -e "$O/NAVPASS_STOP" ] && { row "$M" "SKIP stop file" 0 - - - - - -; continue; }
  mkdir "$O/done/$M" 2>/dev/null || continue                                   # taken by this or the other slot's job
  [ -s "$U/$M.umap" ] || { row "$M" "SKIP no umap on this host" 0 - - - - - -; continue; }
  REC=$(record "$M"); ORIGIN=$(echo "$REC" | recfield origin); MAPSRC=$(echo "$REC" | recfield mapsrc); PAKN=$(echo "$REC" | recfield pak)
  PLAIN=0; case "$PAKN" in "$M-LinuxNoEditor.pak") PLAIN=1;; esac
  P=$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak; [ $PLAIN = 1 ] && P=$MAPPORT_RECOVERED/$M/paks/$M-LinuxNoEditor.pak
  [ -s "$P" ] || { row "$M" "SKIP no Linux pak on this host ($(basename "$P"))" 0 - - - - - -; continue; }
  [ $PLAIN = 1 ] && [ "$REMOTE" = 1 ] && { row "$M" "SKIP plain-stem pak: finish_map_remote.sh has no FINISH_PLAIN" 0 - - - - - -; continue; }
  if docker ps --format '{{.Names}}' | grep -qF -- "-$M-"; then row "$M" "SKIP another container works on the map" 0 - - - - - -; rmdir "$O/done/$M"; continue; fi
  ub=$(md5 "$U/$M.umap"); pb=$(md5 "$P"); t0=$(date +%s)
  if [ "${NAVPASS_DRY:-0}" = 1 ]; then
    row "$M" "DRY would repair (plain=$PLAIN origin=${ORIGIN:-mapsrc} mapsrc=${MAPSRC:-default} census_md5=${CMD5:-none} $([ -e "$W/batch59/claims/$M/hold" ] && echo held))" 0 "$ub" - "$pb" - - -
    rmdir "$O/done/$M"; continue
  fi
  OBJFIX=0; [ "${NAVPASS_OBJFIX:-0}" = 1 ] && grep -q -m1 "BlitzFlagSpawner\|BlitzDeliveryPoint" "$W/$M-actors.json" 2>/dev/null && OBJFIX=1
  [ "${CMD5:-}" = obj ] && [ $OBJFIX = 0 ] && { row "$M" "SKIP obj line but no objective leg (NAVPASS_OBJFIX=1 and a dump with Blitz objectives needed)" 0 "$ub" - "$pb" - - -; continue; }
  if [ -n "${CMD5:-}" ] && [ "$CMD5" != obj ] && [ "$CMD5" != "$ub" ] && [ $OBJFIX = 0 ]; then                          # rebuilt since the census: judge the file that is there
    N=$(probe "$M"); case "$N" in "NAV-CHECK OK"*) row "$M" SKIP-OK $(( $(date +%s)-t0 )) "$ub" "$(md5 "$U/$M.umap")" "$pb" "$pb" "$N" -; continue;; esac
  fi
  BK=$O/backup/$M
  if [ ! -d "$BK" ]; then mkdir -p "$BK"
    cp -p "$P" "$W/${M}_rebake.status" "$W/${M}_naved.txt" "$W/${M}_navstatus.txt" "$U/$M.umap" "$U/${M}_BuiltData.uasset" "$BK/" 2>/dev/null
    [ -n "$REC" ] && printf '%s\n' "$REC" > "$BK/$M.json"
    [ -s "$BK/$(basename "$P")" ] && [ -s "$BK/$M.umap" ] || { row "$M" "SKIP backup failed" 0 "$ub" - "$pb" - - -; continue; }
  fi
  OC=-
  if [ $OBJFIX = 1 ]; then
    LD=${NAVPASS_LEG_DIR:-$W}; cp -p "$W/${M}_blitzbases.txt" "$BK/${M}_blitzbases.txt.before" 2>/dev/null
    MAPPORT_WORKER_ID=$FINISH_ID MAPPORT_OUTPKG=/Game/RecoveredMaps/$M MAPPORT_JSON=$W/$M-actors.json MAPPORT_STATUS=$O/${M}_blitzbases.txt \
      bash "$W/run_editor.sh" "$LD/fix_blitz_bases.py" "$O/${M}_blitzbases.log" >/dev/null 2>&1 < /dev/null
    OC=$(grep -a '^OBJECTIVE-CHECK' "$O/${M}_blitzbases.txt" 2>/dev/null | tail -1 | cut -c1-200); OC=${OC:-OBJECTIVE-CHECK NA the leg wrote no verdict}
    if ! grep -q '^done' "$O/${M}_blitzbases.txt" 2>/dev/null; then
      cp -p "$BK/$M.umap" "$U/$M.umap.navpass.tmp" && mv "$U/$M.umap.navpass.tmp" "$U/$M.umap"; mapport_rw "$U/$M.umap"
      row "$M" "FAILED objective leg (map restored from the backup)" $(( $(date +%s)-t0 )) "$ub" "$(md5 "$U/$M.umap")" "$pb" "$pb" - - "$OC"; continue
    fi
    cp -p "$O/${M}_blitzbases.txt" "$W/${M}_blitzbases.txt"
    if [ "${CMD5:-}" = obj ] && ! grep -q '^removed\|^placed\|team_num ->\|transform from the generic base' "$O/${M}_blitzbases.txt"; then
      row "$M" SKIP-OK $(( $(date +%s)-t0 )) "$ub" "$(md5 "$U/$M.umap")" "$pb" "$pb" - - "$OC"; continue
    fi
  fi
  export FINISH_NAV=1
  [ -n "$ORIGIN" ] && export FINISH_ORIGIN=$ORIGIN || unset FINISH_ORIGIN
  [ -n "$MAPSRC" ] && export FINISH_MAPSRC=$MAPSRC || unset FINISH_MAPSRC
  if [ "$REMOTE" = 1 ]; then
    bash ut4-map-converter/tools/batch59/finish_map_remote.sh "$M" nav,closure,cook,pak > "$O/$M.finish.out" 2>&1 < /dev/null; rc=$?
    FL=$(tail -1 "$W/rerun/finish_$M.log" 2>/dev/null)
  else
    FINISH_PLAIN=$PLAIN bash "$W/oracle/cal/finish_map2.sh" "$M" nav,closure,cook,pak > "$O/$M.finish.out" 2>&1 < /dev/null; rc=$?
    FL=$(tail -1 "$W/oracle/cal/finish_$M.log" 2>/dev/null); case "$FL" in "FINISH OK"*) ;; *) [ $rc = 0 ] && rc=1;; esac
  fi
  N=$(grep -a 'NAV-CHECK' "$W/${M}_rebake.status" 2>/dev/null | tail -1 | sed 's/^ *//' | cut -c1-200)
  case "$rc:$N" in 0:"NAV-CHECK OK"*) R=REPAIRED;; 0:*) R=NAVFAIL;; *) R="FAILED rc=$rc";; esac
  case "$OC" in "OBJECTIVE-CHECK FAIL"*|"OBJECTIVE-CHECK NA"*) [ "$R" = REPAIRED ] && R=OBJFAIL;; esac
  row "$M" "$R" $(( $(date +%s)-t0 )) "$ub" "$(md5 "$U/$M.umap")" "$pb" "$(md5 "$P")" "${N:--}" "${FL:--}" "$OC"
done 9< "$LIST"
row "-" "PASS-END $(basename "$LIST")" 0 - - - - - -
