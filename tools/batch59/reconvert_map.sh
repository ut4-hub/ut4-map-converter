# reconvert_map.sh <Map>: FULL re-convert of one batch map by hand (a convert-leg change needs it), the way
# batch59_worker.sh builds it, then the worker's post-build steps (results line, pending record, hand-off re-stage,
# buildwarn, check queue).  One script for every build host, through the host's rerun slot (cwd = its mapport dir):
#   host-a (the batch host):   FINISH_ID=4 bash work-mapport/reconvert_map.sh FR-Coastal
#   host-b (a remote host):    FINISH_ID=25 bash work-mapport/reconvert_map.sh FR-District-v5
# Base dir = $MAPPORT_DATA, else the cwd when it holds mapport_host.env, else /mnt/nvme/ut4/mapport.  A base dir other
# than the batch host's dir (FINISH_BD) makes this a REMOTE build host, which does what batch59_worker_remote.sh does
# (batch59_remote_lib.sh): the mapsrc and viewpoints.json are refreshed from the batch host before the build; outputs,
# leg logs and statuses go there after it; the results line, buildwarn, the pending record (ready_record.py) and the
# check queue are written THERE; the hand-off is staged HERE; the claim's owner line is rewritten when it does not
# name this host and dir (the checker reads the dir from it).  A hold (claims/<Map>/hold) is never touched: the record
# goes through ready_record.py, which keeps a held map pending.
# Env: FINISH_ID (worker id, default 4, remote 25; never an id another running job uses), FINISH_NOQ=1 (no check queue),
# FINISH_KEEP_VIEWPOINTS=1 (default: put the map's previous viewpoints.json back after the build, so the client
# check takes the same shots; 0 = keep the regenerated one), FINISH_MEM (container cap; default the host's, remote 16g),
# FINISH_BACKUP (backup root, default $MAPPORT_WORK/reconvert-backup; the run's files go to <root>/<Map>/<UTC stamp>/),
# FINISH_BH / FINISH_BD (batch host and its mapport dir, default user@host-a /mnt/nvme/ut4/mapport),
# FINISH_ROOT (local mapsrc root, default <base>/mapsrc-out), FINISH_MAPSRC (remote only: the map's mapsrc dir ON THE
# BATCH HOST, default <FINISH_BD>/mapsrc-out/<Map>).  Any MAPPORT_* variable set by the caller reaches the legs.
# REPAIR_ONLY=nav (with RECONVERT_MODE=repair): only the path graph is built again, then closure, cook, pak (about 10 minutes).
# REPAIR_SKYMAT=1 (off by default): only the skymat step (repair_sky_material.py: the material override the source sets on a sky mesh, where the saved level
# lost it and the material is in the tree: FR-Emberstorm SM_Skydome_5 / M_SkyMaster_Inst); no cube import.  REPAIR_SKYCUBE=1 includes it.
# REPAIR_SKYCUBE=1 (off by default): import the map's cube textures + rebuild the cube sky materials (see below).
# REPAIR_ONLY=materials (with RECONVERT_MODE=repair): stand-in material instances are rebuilt from the author's JSON (repair_standin_materials.py), then closure, cook, pak; level and lighting stay.
# REPAIR_ONLY=slots (with RECONVERT_MODE=repair): only the landscape meshes get their material slots (import_landscape.py MAPPORT_LAND_SLOTS_ONLY=1), then closure, cook, pak; level, lights and nav stay.
# REPAIR_ONLY=doors (with RECONVERT_MODE=repair): trigger doors with proof stand open, Blueprint StaticMeshActors get their mesh (open_trigger_doors.py, fix_bp_static_meshes.py), then closure, cook, pak; lighting stays.
# REPAIR_ONLY=ppv (with RECONVERT_MODE=repair): the PostProcessVolumes are restored from the source (restore_ppv.py), then closure, cook, pak; no bake (post-process is not lighting).
# REPAIR_ONLY=decals (with RECONVERT_MODE=repair): every DecalActor without a rotation in the source gets the class default (pitch -90, class_rot_default.py; decal_rotation_check.py
#   fix mode: check, set, save, reload, check again), then closure, cook, pak; no bake (decals are not lighting: builtdata_same.py must agree).  Decals with a stored rotation are never touched.
#   Public maps get it with their next repair: RECONVERT_MODE=repair REPAIR_ONLY=decals (FR-CelticCavesV14 73 floor arrows, Loh-IV, MeltDown2025a, Crescendo, Canyon_MMT, City, Scrapyard ...).
# REPAIR_BPACTORS=1 / REPAIR_BPLIGHTS=1 (with RECONVERT_MODE=repair, both off by default): see rebake.sh steps bpactors, bplights.
# RECONVERT_MODE=repair: NO convert and NO bake.  The existing converted and lit level (this host's Content tree) gets its
# kill height (auto_killz.py), loses old HolePatch boxes (then the floor QA runs again) and gets volume bodies (rebake.sh step "volumes"), then nav, checks, closure, cook, pak and the
# same post-build steps.  The built lighting must stay the same data (builtdata_same.py: identical behind the package header, else FAILED); "LIGHTING KEPT OK" stands in the
# status, with the FAIL lines the last full build's lights / prep / bake steps left there.
# Log: $MAPPORT_WORK/batch59/logs/<Map>.log (the build), <Map>.reconvert.log (this script); a remote host copies both
# to the batch host's batch59/logs/.
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
LENT=${RECONVERT_LENT:-0}      # 1 = a lent host (the laptop): no batch host reachable from here, the push job stages the level and delivers the results (repair mode only)
if [ "$LENT" = 1 ]; then SSH_BATCH=lent; else hostenv_need SSH_BATCH; fi
D0=$PWD; D=${MAPPORT_DATA:-$PWD}; [ -f "$D/mapport_host.env" ] || D=/mnt/nvme/ut4/mapport
BH=${FINISH_BH:-$SSH_BATCH}; BD=${FINISH_BD:-/mnt/nvme/ut4/mapport}
REMOTE=1; [ "$D" = "$BD" ] && REMOTE=0
cd "$D" && . ./mapport_host.env || { echo "reconvert_map.sh: cannot use $D (no mapport_host.env)" >&2; exit 2; }
# This job's own copy of all scripts (job_scripts.sh): taken once at the start, used to the end.  MAPPORT_OWN_SCRIPTS=0 = run from the live folders (as before).
if [ -z "${MAPPORT_SCRIPTS:-}" ] && [ "${MAPPORT_OWN_SCRIPTS:-1}" = 1 ]; then
  JW=${MAPPORT_WORK:-$D/work-mapport}; _i=4; [ $REMOTE = 1 ] && _i=25
  if [ -f "$JW/job_scripts.sh" ]; then
    . "$JW/job_scripts.sh"; job_scripts_make "$JW" "$D/ut4-map-converter" "$JW/job-scripts/w${FINISH_ID:-$_i}" || { echo "reconvert_map.sh: no own copy of the scripts" >&2; exit 3; }
    export MAPPORT_SCRIPTS="$JW/job-scripts/w${FINISH_ID:-$_i}/work" MAPPORT_CLONE_RUN="$JW/job-scripts/w${FINISH_ID:-$_i}/clone"; cd "$D0" && exec bash "$MAPPORT_SCRIPTS/reconvert_map.sh" "$@"
  fi
fi
CL="${MAPPORT_CLONE_RUN:-$D/ut4-map-converter}"      # the clone-run files of this job
# Memory caps: a job's own FINISH_MEM (34g for FR-Mars) holds for every step and the bake.  Without it the steps outside the bake run under
# FINISH_STEP_MEM (the auto lanes: 10g; they use 0.3-5.6 GB) and only the light bake (rebake.sh) under FINISH_BAKE_MEM (16g), so the lanes of a host
# need that much RAM only around the bake (one bake at a time per host: MAPPORT_BAKE_LOCK below).  Neither set: as before (the host's MAPPORT_MEM, remote 16g).
MEM=${FINISH_MEM:-}
if [ -n "$MEM" ]; then export MAPPORT_MEM=$MEM MAPPORT_BAKE_MEM=${FINISH_BAKE_MEM:-$MEM}
else
  [ -n "${FINISH_STEP_MEM:-}" ] && export MAPPORT_MEM=$FINISH_STEP_MEM
  [ -n "${FINISH_BAKE_MEM:-}" ] && export MAPPORT_BAKE_MEM=$FINISH_BAKE_MEM
  [ $REMOTE = 1 ] && [ -z "${FINISH_STEP_MEM:-}" ] && export MAPPORT_MEM=${FINISH_BAKE_MEM:-16g}
fi
. "$CL/mapport_env.sh"
: "${SC:=${MAPPORT_SCRIPTS:-$MAPPORT_WORK}}"      # (the clone's mapport_env.sh may be older than this file)
# MAPPORT_MULTI_LEGS=1 or "RP1": in repair mode the kill height leg and the hole patch removal are ONE editor start (multi_legs.py)
if [ -f "$SC/multi_legs.sh" ] && [ -f "$SC/multi_legs.py" ] && [ -f "$SC/run_editor_multi.sh" ]; then . "$SC/multi_legs.sh"
else ml_on() { return 1; }; ml_ran() { return 1; }; fi
_RLD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; if [ -f "$_RLD/resume_level.sh" ]; then . "$_RLD/resume_level.sh"; elif [ -f "$SC/resume_level.sh" ]; then . "$SC/resume_level.sh"; fi   # RESUME=cook helpers
[ "${RESUME:-}" = cook ] && export RECONVERT_MODE=resume
M=${1:?map}; . "$CL/map_name_ok.sh"; map_name_ok "$M" || exit 2      # the one name rule, before anything is touched
ROOT=${FINISH_ROOT:-$PWD/mapsrc-out}; B=$MAPPORT_WORK/batch59; L=$B/logs/$M.reconvert.log
type notrun_init >/dev/null 2>&1 || notrun_init() { [ -n "${MAPPORT_NOTRUN_FILE:-}" ] && return 0; MAPPORT_NOTRUN_FILE="$1"; : > "$1"; export MAPPORT_NOTRUN_FILE; }      # (an older clone mapport_env.sh has none)
notrun_init "$B/logs/$M.notrun"      # steps that did not run (notrun.py): the lane hands its own file down
DEFID=4; [ $REMOTE = 1 ] && DEFID=25
export MAPPORT_WORKER_ID=${FINISH_ID:-$DEFID}
export MAPPORT_BAKE_LOCK=$B/bake.lock MAPPORT_NAV_SOFT=1 MAPPORT_COLLISION_SOFT=1 MAPPORT_AUDIT_SOFT=1 MAPPORT_VISMESH_SOFT=1
say() { echo "$(date -u +%FT%TZ) $*" >> $L; }
VP=$MAPPORT_RECOVERED/$M/viewpoints.json; VPB=$B/logs/$M.viewpoints.before-reconvert.json
if [ $REMOTE = 1 ] && [ $LENT = 0 ]; then
  . "$CL/batch59_remote_lib.sh"           # RB, rsh, rwrite, rcopy, remote_push, remote_pending
  MS=${FINISH_MAPSRC:-$BD/mapsrc-out/$M}; HERE_LINE="built on $(hostname) in $MAPPORT_DATA"
  [ ! -x ./mapport_mounts.sh ] || ./mapport_mounts.sh >> $L 2>&1 || { say "PREFLIGHT $M: the host refused to start a job: $(tail -n 3 $L 2>/dev/null | tr '\n' ' ' | cut -c1-300)"; exit 253; }
  # the batch host's mapsrc is the source (it is edited there), and its viewpoints.json is the one people edit
  rsh "[ -d '$MS'/mapsrc ]" || { say "FAILED $M: no mapsrc under $BH:$MS"; exit 2; }
  mkdir -p "$ROOT/$M" && rcopy -a --delete "$BH:$MS/" "$ROOT/$M/" || { say "FAILED $M: cannot copy its mapsrc from $BH:$MS"; exit 2; }
  rm -f $VPB; rsh "[ -s $BD/recovered/'$M'/viewpoints.json ]" && { mkdir -p "$MAPPORT_RECOVERED/$M"; rcopy -t "$BH:$BD/recovered/$M/viewpoints.json" "$MAPPORT_RECOVERED/$M/" || { say "FAILED $M: cannot copy viewpoints.json from $BH"; exit 2; }; }
  OWNER=$(rsh "cat $RB/claims/'$M'/owner 2>/dev/null")
fi
[ -d "$ROOT/$M/mapsrc" ] || { say "FAILED $M: no mapsrc under $ROOT"; exit 2; }
[ -s $VP ] && cp -p $VP $VPB
say "START $M id=$MAPPORT_WORKER_ID $(env | grep '^MAPPORT_FCOLL' | tr '\n' ' ')"
t0=$(date +%s); ST=$MAPPORT_WORK/${M}_rebake.status; P=$MAPPORT_RECOVERED/$M/paks/$M-Recovered-LinuxNoEditor.pak
# backup of what the build replaces, before anything is replaced: Linux pak, rebake status, built map + its BuiltData,
# the record (a remote host fetches it from the batch host).  A file that does not exist is skipped; a copy that fails stops the run.
BK=${FINISH_BACKUP:-$MAPPORT_WORK/reconvert-backup}/$M/$(date -u +%Y%m%dT%H%M%SZ); mkdir -p $BK || { say "FAILED $M: cannot create the backup dir $BK (nothing replaced)"; exit 5; }
for f in $P $P.status $P.level_sha256 $P.base_sha256 $ST $MAPPORT_CONTENT/RecoveredMaps/$M.umap $MAPPORT_CONTENT/RecoveredMaps/${M}_BuiltData.uasset $MAPPORT_WORK/ready/$M.json; do
  [ -e "$f" ] || continue; cp -p "$f" $BK/ || { say "FAILED $M: backup of $f failed (nothing replaced)"; exit 5; }; chmod u+w "$BK/$(basename "$f")" 2>/dev/null || :      # the backup is what a restore copies back: never r--r--r--
done
if [ $REMOTE = 1 ] && [ $LENT = 0 ] && rsh "[ -f $BD/work-mapport/ready/'$M'.json ]"; then rcopy -t "$BH:$BD/work-mapport/ready/$M.json" $BK/ || { say "FAILED $M: backup of the record from $BH failed (nothing replaced)"; exit 5; }; fi
say "backup in $BK: $(ls $BK | tr '\n' ' ')"
# the map's own mesh and material files in the editor tree (the ones handoff_files_check.py compares), backed up too: a run that FAILS puts back exactly the ones it changed (FR-LavaGiant 2026-12-26: a nav repair
# rewrote MatFix/sleeping_dragon_N, ended rc 28, and the next repair died at the hand-off check).  Only files this map alone has in its hand-off; the shared master materials are never put back, their sha goes in the log.
HFC="$SC/handoff_files_check.py"; OWN_SNAP=0
if [ "${RECONVERT_MODE:-full}" = repair ] || [ "${RECONVERT_MODE:-full}" = resume ]; then
  if [ "${MAPPORT_HANDOFF_CHECK:-1}" != 0 ] && [ -f "$HFC" ]; then
    osn=$(python3 "$HFC" snapshot "$M" "$MAPPORT_CONTENT/RecoveredMaps" "${HANDOFF_DIR:-/mnt/ut4-ddc/handoff}" "$BK" 2>&1) || { say "FAILED $M: backup of the own files failed (nothing replaced): $(printf '%s' "$osn" | tail -n 2 | tr '\n' ' ')"; exit 5; }
    printf '%s\n' "$osn" | while IFS= read -r _l; do say "$_l"; done; OWN_SNAP=1
  else say "WARN: own files not backed up ($HFC missing or MAPPORT_HANDOFF_CHECK=0): a failed run cannot put them back"; fi
fi
[ "${RECONVERT_MODE:-full}" = finish ] || rm -f $ST          # a convert that fails must not be judged by the previous build's status (rebake.sh only truncates it when it starts)
# true when the newest finished run in the reconvert log that touched the level failed (a refusal, rc 25, touched nothing)
last_repair_failed() { grep -aE "RECONVERT (OK|DONE|FAILED)" "${RLOG:-$L}" 2>/dev/null | grep -v "convert_rc=25 " | tail -1 | grep -q "RECONVERT FAILED"; }
repair() {          # RECONVERT_MODE=repair, see the head
  local w=$MAPPORT_WORK u=$MAPPORT_CONTENT/RecoveredMaps/$M.umap bd=$MAPPORT_CONTENT/RecoveredMaps/${M}_BuiltData.uasset h1
  [ -s "$u" ] && [ -s "$bd" ] && [ -s "$w/$M-actors.json" ] || { echo "REPAIR FAILED: level, built lighting or actor dump missing on this host"; return 21; }
  # the level on disk must BE the handed-off (published) one: a pass may have saved it since without building it (FR-Coastal
  # 2026-12-25 10:52Z, objective pass, SKIP-OK).  REPAIR_ANY_LEVEL=1 = the difference was looked at.
  local ho=${HANDOFF_DIR:-/mnt/ut4-ddc/handoff}/$M/Content/RecoveredMaps f
  # the last run on this host was a repair that FAILED half way (FR-LostMemories 2026-12-26: the cook died, the next repair was refused): the level then is that
  # run's leftover, not somebody's work.  The handed-off level comes back first; the leftover is in this run's backup ($BK).
  if [ "${REPAIR_ANY_LEVEL:-0}" != 1 ] && [ -s "$ho/$M.umap" ] && [ -s "$ho/${M}_BuiltData.uasset" ] && ! cmp -s "$ho/$M.umap" "$u" && last_repair_failed; then
    cp "$ho/$M.umap" "$u.tmp" && { touch -r "$ho/$M.umap" "$u.tmp" 2>/dev/null || :; } && mv -f "$u.tmp" "$u" && cp "$ho/${M}_BuiltData.uasset" "$bd.tmp" && { touch -r "$ho/${M}_BuiltData.uasset" "$bd.tmp" 2>/dev/null || :; } && mv -f "$bd.tmp" "$bd" && echo "level put back from the hand-off: the last repair here failed half way (its leftover: $BK)"
  fi
  if [ "${REPAIR_ANY_LEVEL:-0}" != 1 ]; then for f in $M.umap ${M}_BuiltData.uasset; do
    cmp -s "$ho/$f" "$(dirname "$u")/$f" || { echo "REPAIR FAILED: $f on this host is not the handed-off one ($ho): nothing changed"; return 25; }
  done; fi
  # the map's own meshes and materials in the tree the editor loads must be the hand-off's too (handoff_files_check.py; CollFix, level and BuiltData not compared, nothing
  # copied).  HERE, before a step touches them: a full build and the materials/slots repairs change these files on purpose, so rebake.sh must not ask.  MAPPORT_HANDOFF_CHECK=0 = off.
  if [ "${MAPPORT_HANDOFF_CHECK:-1}" != 0 ] && [ -f "$SC/handoff_files_check.py" ]; then
    local hfc; hfc=$(python3 "$SC/handoff_files_check.py" "$M" "$MAPPORT_CONTENT/RecoveredMaps" "${HANDOFF_DIR:-/mnt/ut4-ddc/handoff}" 2>&1 | tail -1); echo "  $hfc"
    case "$hfc" in "HANDOFF-FILES OK"*|"HANDOFF-FILES SKIP"*) ;; *) echo "REPAIR FAILED: own files on this host are not the hand-off's, nothing changed: $hfc"; return 25;; esac
  fi
  # REPAIR_ONLY=nav: nothing but a new path graph (then closure, cook, pak): the level is otherwise the published one.  The verdict lines of the checks that
  # do not run here are carried over from the previous build's status, so an open warning stays open.
  if [ "${REPAIR_ONLY:-}" = nav ]; then
    MAPPORT_REBAKE_NAV=1 MAPPORT_ALLOW_NOBAKE=1 MAPPORT_REBAKE_STEPS=nav,closure,cook,pak bash "$SC/rebake.sh" "$M" Linux || return 23
    h1=$(python3 "$SC/builtdata_same.py" "$BK/${M}_BuiltData.uasset" "$bd") || { echo "REPAIR FAILED: the built lighting changed: $h1"; return 24; }
    grep -a "saved map: nav links" "$ST" | tail -1 | grep -q "nav links \(OK\|INFO\)" || { echo "REPAIR FAILED: the new graph is not complete: $(grep -a 'nav links' "$ST" | tail -1)"; return 28; }
    { echo "=== navigation repair only"; echo "  LIGHTING KEPT OK"; echo "  $h1"
      [ ! -s "$BK/${M}_rebake.status" ] || grep -aE "^ *[A-Z0-9-]+-CHECK |^ *(PREP|BAKE|LIGHT|ACTOR|T3D-IMPORT|OVERRIDE)[A-Z-]* FAIL" "$BK/${M}_rebake.status" | grep -v "stale built data\|NAV-" | while IFS= read -r l; do
        k=$(printf '%s' "$l" | grep -aoE "[A-Z0-9-]+-CHECK" | head -1); [ -n "$k" ] && grep -aq "$k" "$ST" && continue; printf '%s\n' "$l"; done; } > "$w/${M}_navcarry.txt"; cat "$w/${M}_navcarry.txt" >> "$ST"
    return 0
  fi
  # REPAIR_ONLY=slots: the landscape meshes get their material slots (import_landscape.py MAPPORT_LAND_SLOTS_ONLY=1: mesh assets only, the level is not saved), then
  # closure, cook, pak.  Light and nav stay as they are; the verdict lines of the checks that do not run here are carried over like for nav.
  if [ "${REPAIR_ONLY:-}" = slots ]; then
    [ -s "$w/$M-landheights.json" ] || { echo "REPAIR FAILED: no landheights json for $M on this host"; return 29; }
    : > "$w/${M}_slots.txt"
    MAPPORT_LAND_SLOTS_ONLY=1 MAPPORT_LANDJSON="$w/$M-landheights.json" MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_RECOVER_DIR="$w/recovered-assets/$M" \
      MAPPORT_STATUS="$w/${M}_slots.txt" bash "$SC/run_editor.sh" "$SC/import_landscape.py" "$w/${M}_slots.log" > /dev/null
    grep -a "^LAND-SLOTS" "$w/${M}_slots.txt" | tail -1
    grep -aq "^LAND-SLOTS OK" "$w/${M}_slots.txt" || { echo "REPAIR FAILED: the landscape slot leg"; return 29; }
    MAPPORT_ALLOW_NOBAKE=1 MAPPORT_REBAKE_STEPS=closure,cook,pak bash "$SC/rebake.sh" "$M" Linux || return 23
    h1=$(python3 "$SC/builtdata_same.py" "$BK/${M}_BuiltData.uasset" "$bd") || { echo "REPAIR FAILED: the built lighting changed: $h1"; return 24; }
    cmp -s "$BK/$M.umap" "$u" || { echo "REPAIR FAILED: the level changed (only mesh assets may)"; return 24; }
    grep -aq "^SLOT-CHECK OK" "$w/${M}_floorcheck.txt" 2>/dev/null || { echo "REPAIR FAILED: $(grep -a '^SLOT-CHECK' "$w/${M}_floorcheck.txt" 2>/dev/null | tail -1)"; return 30; }
    { echo "=== landscape slot repair only"; echo "  LIGHTING KEPT OK"; echo "  $h1"; grep -a "^LAND-SLOTS" "$w/${M}_slots.txt" | tail -1; grep -a "^SLOT-CHECK" "$w/${M}_floorcheck.txt" | tail -1
      [ ! -s "$BK/${M}_rebake.status" ] || grep -aE "^ *[A-Z0-9-]+-CHECK |^ *(PREP|BAKE|LIGHT|ACTOR|T3D-IMPORT|OVERRIDE)[A-Z-]* FAIL" "$BK/${M}_rebake.status" | grep -v "stale built data\|SLOT-" | while IFS= read -r l; do
        k=$(printf '%s' "$l" | grep -aoE "[A-Z0-9-]+-CHECK" | head -1); [ -n "$k" ] && grep -aq "$k" "$ST" && continue; printf '%s\n' "$l"; done; } > "$w/${M}_slotcarry.txt"; cat "$w/${M}_slotcarry.txt" >> "$ST"
    return 0
  fi
  # REPAIR_ONLY=materials: map-local material instances that carry the author's name but not his content (stand-ins: default parent, or the right parent without the
  # parameters) are rebuilt from <mapsrc>/materials/*.json (repair_standin_materials.py; each file gets its own inode first, never written in place), then closure, cook, pak.
  # The level and the lighting are not touched: the built data stays valid (surface colour of a bake is NOT redone; see MATERIAL-STANDIN-CHECK for what remains).
  if [ "${REPAIR_ONLY:-}" = materials ]; then
    msrc="$MAPPORT_DATA/mapsrc-out/$M/mapsrc"; [ -d "$msrc/materials" ] || { echo "REPAIR FAILED: no mapsrc materials for $M on this host"; return 29; }
    : > "$w/${M}_matfix.txt"
    MAPPORT_MAPSRC="$msrc" MAPPORT_STATUS="$w/${M}_matfix.txt" bash "$SC/run_editor.sh" "$SC/repair_standin_materials.py" "$w/${M}_matfix.log" > /dev/null
    grep -a "^MATSTANDIN-FIX" "$w/${M}_matfix.txt" | tail -12
    grep -aq "^MATSTANDIN-FIX-CHECK OK" "$w/${M}_matfix.txt" || { echo "REPAIR FAILED: the material leg"; return 29; }
    python3 "$SC/matstandin.py" check "$msrc" "$MAPPORT_CONTENT" "$w/${M}_bsptex.txt" | tail -3 | tee -a "$ST"
    MAPPORT_ALLOW_NOBAKE=1 MAPPORT_REBAKE_STEPS=closure,cook,pak bash "$SC/rebake.sh" "$M" Linux || return 23
    h1=$(python3 "$SC/builtdata_same.py" "$BK/${M}_BuiltData.uasset" "$bd") || { echo "REPAIR FAILED: the built lighting changed: $h1"; return 24; }
    cmp -s "$BK/$M.umap" "$u" || { echo "REPAIR FAILED: the level changed (only materials may)"; return 24; }
    { echo "=== material stand-in repair only"; echo "  LIGHTING KEPT OK"; echo "  $h1"; grep -a "^MATSTANDIN-FIX-CHECK" "$w/${M}_matfix.txt" | tail -1; } >> "$ST"
    return 0
  fi
  # REPAIR_ONLY=doors: doors a trigger moved in the source stand open where the source's bytecode proves anybody can pass (open_trigger_doors.py), and Blueprint
  # StaticMeshActors get their mesh (fix_bp_static_meshes.py: the fans of FR-Flux_UT4), then closure, cook, pak.  Both only move/bind Movable meshes: the built lighting must
  # stay the same data.  Needs $w/$M-lvlevents.json (lvl_triggers.py on the level_funcs.json that tools/levelscript writes from the source pak).
  if [ "${REPAIR_ONLY:-}" = doors ]; then
    [ -s "$w/$M-lvlevents.json" ] || { echo "REPAIR FAILED: no $M-lvlevents.json on this host (tools/levelscript, then lvl_triggers.py)"; return 31; }
    : > "$w/${M}_doors.txt"; : > "$w/${M}_bpmesh.txt"
    MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_LVLEVENTS="$w/$M-lvlevents.json" MAPPORT_STATUS="$w/${M}_doors.txt" \
      bash "$SC/run_editor.sh" "$SC/open_trigger_doors.py" "$w/${M}_doors.log" > /dev/null
    grep -a "^DOORS-" "$w/${M}_doors.txt"
    grep -aq "^DOORS-CHECK OK" "$w/${M}_doors.txt" || { echo "REPAIR FAILED: the door leg"; return 31; }
    MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_STATUS="$w/${M}_bpmesh.txt" \
      bash "$SC/run_editor.sh" "$SC/fix_bp_static_meshes.py" "$w/${M}_bpmesh.log" > /dev/null
    grep -a "^BPMESH" "$w/${M}_bpmesh.txt"
    grep -aq "^BPMESH-CHECK OK" "$w/${M}_bpmesh.txt" || { echo "REPAIR FAILED: the Blueprint mesh leg"; return 32; }
    MAPPORT_ALLOW_NOBAKE=1 MAPPORT_REBAKE_STEPS=closure,cook,pak bash "$SC/rebake.sh" "$M" Linux || return 23
    h1=$(python3 "$SC/builtdata_same.py" "$BK/${M}_BuiltData.uasset" "$bd") || { echo "REPAIR FAILED: the built lighting changed: $h1"; return 24; }
    { echo "=== door and Blueprint mesh repair only"; echo "  LIGHTING KEPT OK"; echo "  $h1"; grep -a "^DOORS-\(OPEN\|FINDING\|CHECK\)" "$w/${M}_doors.txt"; grep -a "^BPMESH-CHECK" "$w/${M}_bpmesh.txt"
      [ ! -s "$BK/${M}_rebake.status" ] || grep -aE "^ *[A-Z0-9-]+-CHECK |^ *(PREP|BAKE|LIGHT|ACTOR|T3D-IMPORT|OVERRIDE)[A-Z-]* FAIL" "$BK/${M}_rebake.status" | grep -v "stale built data\|DOORS-\|BPMESH-" | while IFS= read -r l; do
        k=$(printf '%s' "$l" | grep -aoE "[A-Z0-9-]+-CHECK" | head -1); [ -n "$k" ] && grep -aq "$k" "$ST" && continue; printf '%s\n' "$l"; done; } > "$w/${M}_doorcarry.txt"; cat "$w/${M}_doorcarry.txt" >> "$ST"
    return 0
  fi
  # REPAIR_ONLY=ppv: the PostProcessVolumes are made equal to the source (restore_ppv.py auto: check, respawn what differs, save, reload, check again), then closure, cook, pak.
  # No bake: exposure and colour grade are post-process, not lighting; the built lighting payload must be the same (builtdata_same.py).  PPV-CHECK OK is required.
  if [ "${REPAIR_ONLY:-}" = ppv ]; then
    [ -s "$w/$M-actors.json" ] || { echo "REPAIR FAILED: no dump for $M on this host"; return 31; }
    : > "$w/${M}_ppv.txt"
    MAPPORT_PPV_MODE=auto MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_STATUS="$w/${M}_ppv.txt" bash "$SC/run_editor.sh" "$SC/restore_ppv.py" "$w/${M}_ppv.log" > /dev/null
    grep -a "PPV-CHECK" "$w/${M}_ppv.txt" | tail -2
    grep -aq "^\(after \|before \)\?PPV-CHECK OK" <(grep -a "PPV-CHECK" "$w/${M}_ppv.txt" | tail -1) || { echo "REPAIR FAILED: the volumes still differ from the source"; return 31; }
    MAPPORT_ALLOW_NOBAKE=1 MAPPORT_REBAKE_STEPS=closure,cook,pak bash "$SC/rebake.sh" "$M" Linux || return 23
    h1=$(python3 "$SC/builtdata_same.py" "$BK/${M}_BuiltData.uasset" "$bd") || { echo "REPAIR FAILED: the built lighting changed: $h1"; return 24; }
    { echo "=== post-process volume repair only"; echo "  LIGHTING KEPT OK"; echo "  $h1"; grep -a "PPV-CHECK\|PPV-EXPOSURE" "$w/${M}_ppv.txt" | tail -4 | sed 's/^/  /'
      [ ! -s "$BK/${M}_rebake.status" ] || grep -aE "^ *[A-Z0-9-]+-CHECK |^ *(PREP|BAKE|LIGHT|ACTOR|T3D-IMPORT|OVERRIDE)[A-Z-]* FAIL" "$BK/${M}_rebake.status" | grep -v "stale built data\|PPV-" | while IFS= read -r l; do
        k=$(printf '%s' "$l" | grep -aoE "[A-Z0-9-]+-CHECK" | head -1); [ -n "$k" ] && grep -aq "$k" "$ST" && continue; printf '%s\n' "$l"; done; } > "$w/${M}_ppvcarry.txt"; cat "$w/${M}_ppvcarry.txt" >> "$ST"
    return 0
  fi
  # REPAIR_ONLY=decals: DecalActors without a source rotation get the class default (decal_rotation_check.py fix mode), then closure, cook, pak.  No bake: a decal is not a
  # static lighting primitive; the built lighting payload must be the same (builtdata_same.py).  DECAL-ROTATION-CHECK OK is required.
  if [ "${REPAIR_ONLY:-}" = decals ]; then
    [ -s "$w/$M-actors.json" ] || { echo "REPAIR FAILED: no dump for $M on this host"; return 31; }
    : > "$w/${M}_decals.txt"
    MAPPORT_DECAL_MODE=fix MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_STATUS="$w/${M}_decals.txt" bash "$SC/run_editor.sh" "$SC/decal_rotation_check.py" "$w/${M}_decals.log" > /dev/null
    grep -a "DECAL-ROTATION-CHECK" "$w/${M}_decals.txt" | tail -2
    grep -aq "^DECAL-ROTATION-CHECK OK" <(grep -a "DECAL-ROTATION-CHECK" "$w/${M}_decals.txt" | tail -1) || { echo "REPAIR FAILED: the decals still differ from the source"; return 31; }
    MAPPORT_ALLOW_NOBAKE=1 MAPPORT_REBAKE_STEPS=closure,cook,pak bash "$SC/rebake.sh" "$M" Linux || return 23
    h1=$(python3 "$SC/builtdata_same.py" "$BK/${M}_BuiltData.uasset" "$bd") || { echo "REPAIR FAILED: the built lighting changed: $h1"; return 24; }
    { echo "=== decal rotation repair only"; echo "  LIGHTING KEPT OK"; echo "  $h1"; grep -a "DECAL-ROTATION-CHECK" "$w/${M}_decals.txt" | tail -2 | sed 's/^/  /'
      [ ! -s "$BK/${M}_rebake.status" ] || grep -aE "^ *[A-Z0-9-]+-CHECK |^ *(PREP|BAKE|LIGHT|ACTOR|T3D-IMPORT|OVERRIDE)[A-Z-]* FAIL" "$BK/${M}_rebake.status" | grep -v "stale built data\|DECAL-" | while IFS= read -r l; do
        k=$(printf '%s' "$l" | grep -aoE "[A-Z0-9-]+-CHECK" | head -1); [ -n "$k" ] && grep -aq "$k" "$ST" && continue; printf '%s\n' "$l"; done; } > "$w/${M}_decalcarry.txt"; cat "$w/${M}_decalcarry.txt" >> "$ST"
    return 0
  fi
  rm -f "$w/${M}_killz.txt"
  local pn="$w/${M}_patchnf.txt" hr="$w/${M}_holepatch_rm.txt" cq="$w/${M}_cqa.txt"
  local W=$w
  if ml_on RP1; then          # kill height + (when the old patches are still in the level) the hole patch removal: one start; the checks below stay
    ml_open RP1 "$w/${M}_RP1.plan"
    MAPPORT_KILLZ_STORED=1 MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_KILLZ_MARGIN=120 MAPPORT_KILLZ_MAPSRC="$ROOT/$M/mapsrc" MAPPORT_STATUS="$w/${M}_killz.txt" \
      ml_add killz "$SC/auto_killz.py" "$w/${M}_killz.log" "@stop=$w/${M}_killz.txt::^KILLZ-CHECK OK"
    if grep -aqE "^placed [1-9][0-9]* patches" "$pn" 2>/dev/null && ! { [ "$hr" -nt "$pn" ] && [ "$cq" -nt "$hr" ]; }; then
      rm -f "$hr"
      MAPPORT_HOLEPATCH=remove MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_STATUS="$hr" ml_add hole "$SC/patch_nofloor.py" "$w/${M}_holepatch_rm.log"
    fi
    ml_run RP1 "$w/${M}_RP1.plan" "$w/${M}_RP1.log" | sed 's/^  /  repair group: /'
  fi
  ml_ran RP1 killz || MAPPORT_KILLZ_STORED=1 MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_KILLZ_MARGIN=120 MAPPORT_KILLZ_MAPSRC="$ROOT/$M/mapsrc" MAPPORT_STATUS="$w/${M}_killz.txt" bash "$SC/run_editor.sh" "$SC/auto_killz.py" "$w/${M}_killz.log" > /dev/null
  grep -a "^KILLZ-CHECK\|^walkable refs\|^map saved" "$w/${M}_killz.txt"
  grep -aq "^KILLZ-CHECK OK" "$w/${M}_killz.txt" && grep -aq "^map saved ok=True" "$w/${M}_killz.txt" || { echo "REPAIR FAILED: kill height leg"; return 22; }
  # REPAIR_SKYCUBE=1 (off by default): cube textures of the map (sky cubemaps the old dump had no pixels for: FR-8-Ball billiard_hall_1k) imported at their own
  # object path from the bundle's cubemaps/, and the unlit cube sky materials rebuilt on the cube master (import_recovered.py).  The bundle must be a re-dump
  # that has cubemaps/ (dumper 0a8a66e or later); an older bundle stops the repair.  No bake: the level is not touched, only the two assets.
  if [ "${REPAIR_SKYCUBE:-0}" = 1 ]; then
    tar -tzf "$ROOT/$M/$M.mapsrc-bundle.tar.gz" 2>/dev/null | grep -q '^\(\./\)\?cubemaps/.*\.raw$' || ls "$ROOT/$M/bundle/cubemaps"/*.raw >/dev/null 2>&1 || { echo "REPAIR FAILED: the bundle of $M has no cubemaps/ (re-dump it with the present dumper first)"; return 28; }
    # the legs of the cube path must be installed in this job's script copy (2026-12-26: a host without them, the material came out kind=unlit texture=None)
    for _f in import_cubemaps.py cube_dds.py repair_sky_material.py; do [ -f "$SC/$_f" ] || { echo "REPAIR FAILED: leg $_f is not installed here (install_legs.sh: import_cubemaps.py cube_dds.py import_recovered.py mapsrc.py repair_sky_material.py rebake.sh)"; return 28; }; done
    grep -q 'cubemaps' "$CL/mapsrc.py" 2>/dev/null || { echo "REPAIR FAILED: mapsrc.py of the clone ($CL) has no cube copy (it is clone-run: install_legs.sh mapsrc.py), the bundle's cubemaps/ would not reach the import"; return 28; }
    grep -q unlit_cube "$SC/import_recovered.py" 2>/dev/null || { echo "REPAIR FAILED: import_recovered.py here has no unlit_cube kind (install the cube legs first)"; return 28; }
    bash "$SC/mat_upgrade2.sh" "$M" "$ROOT" 2>&1 | tail -n 30
    grep -aq "CUBEMAP-CHECK OK" "$MAPPORT_WORK/takeover/mat/$M/recovered.txt" 2>/dev/null || { echo "REPAIR FAILED: CUBEMAP-CHECK did not pass (takeover/mat/$M/recovered.txt)"; return 29; }
  fi
  # author materials with a mask as colour (black rocks): rebuilt on the right colour source, no bake needed (FR-Gardens01 in the client, 2026-12-25)
  if [ "${REPAIR_MAT:-1}" = 1 ] && [ -f "$SC/mat_upgrade2.sh" ]; then
    MAT_IF_COLOUR=1 bash "$SC/mat_upgrade2.sh" "$M" "$ROOT" 2>&1 | tail -n 30
  fi
  # old invisible HolePatch boxes (convert leg 15.6 before 2026-12-25): out, and the floor QA again without them.  One of them closed
  # the top of FR-Crescendo's lift shaft.  Nodes that really have no floor then count in FLOORNODE-CHECK, which holds the map.
  if grep -aqE "^placed [1-9][0-9]* patches" "$pn" 2>/dev/null && ! { [ "$hr" -nt "$pn" ] && [ "$cq" -nt "$hr" ]; }; then
    ml_ran RP1 hole || rm -f "$hr"
    ml_ran RP1 hole || MAPPORT_HOLEPATCH=remove MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_STATUS="$hr" bash "$SC/run_editor.sh" "$SC/patch_nofloor.py" "$w/${M}_holepatch_rm.log" > /dev/null
    grep -a "^HOLEPATCH removed" "$hr"
    grep -aqE "^HOLEPATCH removed=([1-9][0-9]* saved=True|0 saved=False)" "$hr" || { echo "REPAIR FAILED: hole patch removal"; return 26; }
    # the volume bodies first: author nodes stand on BlockingVolumes too (FR-Crescendo, 3 nodes on top of BlockingVolume36), and those
    # are still dead here.  The rebake below runs the same leg again; it changes nothing the second time and writes the verdict lines.
    MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_STATUS="$w/${M}_rebuildvols_pre.txt" bash "$SC/run_editor.sh" "$SC/rebuild_volumes.py" "$w/${M}_rebuildvols_pre.log" > /dev/null
    grep -a "^VOLUME-BODIES" "$w/${M}_rebuildvols_pre.txt" | tail -1
    sleep 1; rm -f "$cq.new"
    MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_BASEPAK_LIST="$w/basepak-mac.list" MAPPORT_TRUTH_DIR="$w/truth415/$M" MAPPORT_MAINLOOP=1 MAPPORT_STATUS="$cq.new" bash "$SC/run_editor_mainloop.sh" "$SC/collision_qa.py" "$w/${M}_cqa.log" "$cq.new" > /dev/null
    grep -a "^QA-COLLISION:" "$cq.new" && mv "$cq.new" "$cq" || { echo "REPAIR FAILED: floor QA after the hole patch removal gave no verdict"; return 27; }
  fi
  # Flag Run objectives: exactly the author's flag spawners and delivery points (fix_blitz_bases.py removes a second actor at a source position; FR-Station
  # went public with two spawners 12 uu apart, FR-NecrisLohBeta with two delivery points).  The leg saves only when it changed something; nav is not
  # affected (objectives are not geometry).  REPAIR_OBJECTIVES=0 switches it off.  A verdict that is not OK stops the repair.
  if [ "${REPAIR_OBJECTIVES:-1}" = 1 ] && [ -f "$SC/fix_blitz_bases.py" ] && grep -q -m1 "BlitzFlagSpawner\|BlitzDeliveryPoint" "$w/$M-actors.json" 2>/dev/null; then
    : > "$w/${M}_objrepair.txt"
    MAPPORT_JSON="$w/$M-actors.json" MAPPORT_OUTPKG="/Game/RecoveredMaps/$M" MAPPORT_STATUS="$w/${M}_objrepair.txt" bash "$SC/run_editor.sh" "$SC/fix_blitz_bases.py" "$w/${M}_objrepair.log" > /dev/null
    grep -a "^removed\|^placed\|^OBJECTIVE-CHECK" "$w/${M}_objrepair.txt" | tail -n 5
    grep -aq "^OBJECTIVE-CHECK OK" "$w/${M}_objrepair.txt" || { echo "REPAIR FAILED: objective leg gave no OK ($(grep -a '^OBJECTIVE-CHECK' "$w/${M}_objrepair.txt" | tail -1 | cut -c1-200))"; return 30; }
  fi
  # REPAIR_BPACTORS=1: also the actors of map-local Blueprint classes the convert did not build (restore_bp_actors.py LIT, mesh components
  # Movable, no bake needed) and REPAIR_BPLIGHTS=1: wrong RESTORED_ spots of Blueprint actors deleted + their lights added.  Off by default;
  # both leave the _BuiltData as it is (builtdata_same.py below stays the judge) and make the nav step rebuild.
  local steps=volumes; [ "${REPAIR_BPACTORS:-0}" = 1 ] && steps=$steps,bpactors; [ "${REPAIR_BPLIGHTS:-0}" = 1 ] && steps=$steps,bplights; { [ "${REPAIR_SKYCUBE:-0}" = 1 ] || [ "${REPAIR_SKYMAT:-0}" = 1 ]; } && steps=$steps,skymat
  MAPPORT_ALLOW_NOBAKE=1 MAPPORT_REBAKE_STEPS=$steps,nav,closure,cook,pak bash "$SC/rebake.sh" "$M" Linux || return 23
  h1=$(python3 "$SC/builtdata_same.py" "$BK/${M}_BuiltData.uasset" "$bd") || { echo "REPAIR FAILED: the built lighting changed: $h1"; return 24; }
  rm -f "$w/${M}_needsbake"
  { echo "=== repair without a bake (kill height, volume bodies)"; echo "  LIGHTING KEPT OK"; echo "  $h1"; grep -a "KILLZ-CHECK" "$w/${M}_killz.txt"
    [ ! -s "$BK/${M}_rebake.status" ] || grep -aE "^ *(PREP|BAKE|LIGHT|ACTOR|T3D-IMPORT|OVERRIDE)[A-Z-]* FAIL|^ *PREP-CHECK FAIL" "$BK/${M}_rebake.status" | grep -v "stale built data"; } >> "$ST"
  return 0          # the last grep finds nothing on a clean build: that is not a failure (FR-Loh-IV, 2026-12-25)
}
# a repair that ended in error after a step had saved the level (8-Ball 2026-12-26: the cube check failed after the sky step saved it): the level and its BuiltData
# go back from this run's own backup, else the next try stops with "is not the handed-off one".  rc 21 and 25 touched nothing; a repair that worked and a full build stay as they are.
restore_after_failed_repair() {   # $1 = rc of the repair (or of a resume: 26 = refused before touching anything)
  [ "$1" = 0 ] || [ "$1" = 21 ] || [ "$1" = 25 ] || [ "$1" = 26 ] && return 0
  local f d=$MAPPORT_CONTENT/RecoveredMaps back=""
  for f in $M.umap ${M}_BuiltData.uasset; do
    [ -s "$BK/$f" ] || continue; cmp -s "$BK/$f" "$d/$f" && continue
    cp "$BK/$f" "$d/$f.tmp" && chmod u+w "$d/$f.tmp" && { touch -r "$BK/$f" "$d/$f.tmp" 2>/dev/null || :; } && mv -f "$d/$f.tmp" "$d/$f" && back="$back $f"
  done
  # the last good pak and its side files (.status, .level_sha256, .base_sha256) go back with the level they belong to: the pak step deletes the old pak before the new one exists and a killed
  # repair left a map without them (FR-FudgeFactory 2026-12-26: the publisher refused it, its .status was gone).  Only what is missing or differs from the backup is copied.
  for f in "$(basename $P)" "$(basename $P).status" "$(basename $P).level_sha256" "$(basename $P).base_sha256"; do
    [ -s "$BK/$f" ] || continue; cmp -s "$BK/$f" "$(dirname $P)/$f" && continue
    cp "$BK/$f" "$(dirname $P)/$f.tmp" && chmod u+w "$(dirname $P)/$f.tmp" && { touch -r "$BK/$f" "$(dirname $P)/$f.tmp" 2>/dev/null || :; } && mv -f "$(dirname $P)/$f.tmp" "$(dirname $P)/$f" && back="$back $f"
  done
  [ -z "$back" ] || echo "REPAIR FAILED (rc=$1): level files and pak files put back from this run's backup ($BK):$back" | tee -a $B/logs/$M.log
}
# RECONVERT_MODE=resume (RESUME=cook): the finished level a failed full build saved (resume_level.sh) is put back and ONLY closure, cook and pak are built.  Refused (rc 26, nothing
# touched) when the converter's level-changing scripts or the source are not the ones that built it.  A failure puts this run's own backup of the level back.
resume_cook() {
  local r; r=$(resume_find "${FINISH_BACKUP:-$MAPPORT_WORK/reconvert-backup}" "$M" "$SC" "$ROOT/$M/mapsrc") || { echo "$r"; return 26; }
  echo "RESUME: building closure, cook and pak from the level saved in $r"
  resume_apply "$r" "$MAPPORT_CONTENT/RecoveredMaps" "$M" "$ST" || { echo "RESUME failed: cannot put the saved level back"; return 26; }
  MAPPORT_ALLOW_NOBAKE=1 MAPPORT_REBAKE_STEPS=closure,cook,pak bash "$SC/rebake.sh" "$M" Linux || return 23
}
if [ "${RECONVERT_MODE:-full}" = repair ]; then repair > $B/logs/$M.log 2>&1; rc=$?; restore_after_failed_repair $rc
elif [ "${RECONVERT_MODE:-full}" = resume ]; then resume_cook > $B/logs/$M.log 2>&1; rc=$?; restore_after_failed_repair $rc
elif [ "${RECONVERT_MODE:-full}" = finish ]; then    # only the steps after a repair that built its pak (record, hand-off, check queue)
  rc=1; grep -aq "LIGHTING KEPT OK" $ST && grep -aq "^REBAKE OK" $ST && [ $P -nt $MAPPORT_CONTENT/RecoveredMaps/$M.umap ] && rc=0
elif [ $REMOTE = 1 ]; then nice -n 10 bash "$CL/build_from_mapsrc.sh" "$ROOT/$M" --engine "$MAPPORT_UE" --platform Linux > $B/logs/$M.log 2>&1; rc=$?
else bash "$CL/build_from_mapsrc.sh" "$ROOT/$M" --engine "$MAPPORT_UE" --platform Linux > $B/logs/$M.log 2>&1; rc=$?; fi
g() { grep -aoE "$1" "$ST" 2>/dev/null | tail -1 | awk '{print $NF}'; }
lit=$(g 'LIGHTING (KEPT )?(OK|FAILED)'); cook=$(g 'COOK Linux (OK|FAILED)'); pak=$(g 'PAK Linux (OK|FAILED)')
mb=""; [ -s $P ] && mb=$(( $(stat -c %s $P) / 1048576 ))
line=$(printf '%s\tr%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s' "$M" "$MAPPORT_WORKER_ID" "$rc" "${lit:--}" "${cook:--}" "${pak:--}" "$mb" "$(( $(date +%s)-t0 ))" "$(date -u +%FT%TZ)")
if [ "${RECONVERT_MODE:-full}" = full ] && [ $rc != 0 ] && command -v resume_save >/dev/null 2>&1; then resume_save "$BK" "$MAPPORT_CONTENT/RecoveredMaps" "$M" "$ST" "$SC" "$ROOT/$M/mapsrc" 2>&1 | tee -a $B/logs/$M.log | sed 's/^/ /' >> $L; fi
ok=0; case "${RECONVERT_MODE:-full}" in repair|finish|resume) [ $rc = 0 ] || lit=FAILED;; esac
[ "$lit" = OK ] && [ "$cook" = OK ] && [ "$pak" = OK ] && [ -s $P ] && [ -s $VP ] && ok=1
# a build step that did not run is never DONE: a line left in the job's notrun file (refused, not started, no done marker; not on the allowlist) ends the build as failed, also with rc 0
NRP="${MAPPORT_NOTRUN_PY:-$SC/notrun.py}"; [ -f "$NRP" ] || NRP="$SC/notrun.py"
if [ -f "$NRP" ]; then NRL=$(python3 "$NRP" check 2>/dev/null) || { ok=0; say "$NRL"; }; else say "NOTRUN-TOOL notrun.py not found: the step records were not checked"; fi
# the pak keeps the status of the run that made it (<pak>.status): a later aborted run overwrites <Map>_rebake.status, the record must not read that (ready_record.py)
[ $ok = 1 ] && { grep -aE '^ *(LIGHTING|COOK Linux|PAK Linux)' "$ST" > "$P.status.tmp" 2>/dev/null && mv -f "$P.status.tmp" "$P.status" || rm -f "$P.status.tmp"; }
# a run that FAILED leaves the map's own files as they were (see the snapshot above): exactly the exclusive ones whose content changed go back, one line per file, also when the convert said rc 0 and a later check failed
if [ $ok = 0 ] && [ $OWN_SNAP = 1 ]; then
  python3 "$HFC" restore "$M" "$MAPPORT_CONTENT/RecoveredMaps" "${HANDOFF_DIR:-/mnt/ut4-ddc/handoff}" "$BK" 2>&1 | while IFS= read -r _l; do say "$_l"; echo "$_l" >> $B/logs/$M.log; done
fi
[ $REMOTE = 1 ] || printf '%s\n' "$line" >> $B/results.tsv
if [ $ok = 1 ] && [ "${FINISH_KEEP_VIEWPOINTS:-1}" = 1 ] && [ -s $VPB ] && ! cmp -s $VP $VPB; then
  cp -p $VP $B/logs/$M.viewpoints.regenerated.json; cp -p $VPB $VP.tmp && mv $VP.tmp $VP; say "viewpoints.json differed from the previous build's: previous one put back"
fi
# a lent host ends here: the result is judged, the push job (the Mac) copies pak, status and logs to the batch host and hands the level off there
if [ $LENT = 1 ]; then
  [ "${RECONVERT_MODE:-full}" = repair ] || { say "RECONVERT-LENT refused: only RECONVERT_MODE=repair runs on a lent host"; exit 2; }
  if [ $ok = 1 ]; then say "RECONVERT-LENT OK $M rc=$rc secs=$(( $(date +%s)-t0 ))"; exit 0; fi
  say "RECONVERT-LENT FAILED $M convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}"; exit 1
fi
if [ $REMOTE = 1 ]; then
  # outputs, logs and statuses to the batch host, where ready_record.py and the check loop read them.  Its
  # viewpoints.json stays as it is when the previous one is kept (or the build failed): people add viewpoints there.
  X=(); [ -s $VPB ] && { [ "${FINISH_KEEP_VIEWPOINTS:-1}" = 1 ] || [ $ok = 0 ]; } && X=(--exclude=/viewpoints.json)
  up=0; remote_push "$M" "${X[@]}" || up=1; rcopy -t $B/logs/$M.log "$BH:$RB/logs/" || up=1
  [ $up = 0 ] || { say "RECONVERT FAILED $M: could not copy the outputs to $BH (convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--}; nothing recorded; results line not written: $line)"; exit 4; }
  rwrite "$RB/results.tsv" "$line"$'\n' append
fi
if [ $ok = 1 ]; then
  if [ $REMOTE = 1 ]; then
    case "$OWNER" in *"$HERE_LINE"*) ;; *) rsh "mkdir -p $RB/claims/'$M'"; rwrite "$RB/claims/$M/owner" "r$MAPPORT_WORKER_ID $(date -u +%FT%TZ) $HERE_LINE"$'\n'; say "owner line rewritten (was: ${OWNER:-none})";; esac
    REMOTE_NOQ=${FINISH_NOQ:-0} remote_pending "$M" "$MS" mapsrc "built; awaiting the client check"
  else
    # built here although another host's owner line stood: the checker and the repairs must look here now (no "built on" = the batch host)
    if grep -q "built on" "$B/claims/$M/owner" 2>/dev/null; then echo "w$MAPPORT_WORKER_ID $(date -u +%FT%TZ)" > "$B/claims/$M/owner"; say "owner line rewritten: built on the batch host"; fi
    python3 "$CL/ready_record.py" $M --mapsrc $ROOT/$M --host $BH --hold "built; awaiting the client check" >/dev/null
    HOK=0; for _t in 1 2 3; do bash "$CL/stage_handoff.sh" $M "${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}" > $B/logs/$M.handoff.log 2>&1 && { HOK=1; break; }; sleep "${HANDOFF_RETRY_S:-30}"; done
    # after a good hand-off the next repair's own-files check must pass: the same check, now (the tree and the new hand-off are the same files unless the staging missed one)
    if [ $HOK = 1 ] && [ "${MAPPORT_HANDOFF_CHECK:-1}" != 0 ] && [ -f "$HFC" ]; then
      hv=$(python3 "$HFC" "$M" "$MAPPORT_CONTENT/RecoveredMaps" "${MAPPORT_HANDOFF:-/mnt/ut4-ddc/handoff}" 2>&1 | tail -n 1)
      case "$hv" in "HANDOFF-FILES FAIL"*) HOK=0; echo "$hv" >> $B/logs/$M.handoff.log;; *) say "after the hand-off: $hv";; esac
    fi
    HW=""; [ $HOK = 1 ] || { HW="HANDOFF-CHECK FAIL the level was not handed off: $(tail -1 $B/logs/$M.handoff.log | cut -c1-160)"; say "$HW"; printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "w$MAPPORT_WORKER_ID" "$M" "HAND-OFF FAILED after 3 tries: $(tail -1 $B/logs/$M.handoff.log | cut -c1-160)" >> $B/host_alerts.tsv; }
    mkdir -p $B/claims/$M; { bash $SC/buildwarn_lines.sh $ST || echo "BUILDWARN-CHECK FAIL buildwarn_lines.sh did not run"; [ -z "$HW" ] || echo "$HW"; } > $B/claims/$M/buildwarn
    [ "${FINISH_NOQ:-0}" = 1 ] || : > $B/checkq/$M
  fi
  say "RECONVERT OK $M rc=$rc secs=$(( $(date +%s)-t0 ))"; [ $REMOTE = 1 ] && rcopy -t $L "$BH:$RB/logs/"; exit 0
else
  say "RECONVERT FAILED $M convert_rc=$rc lighting=${lit:--} cook=${cook:--} pak=${pak:--} (record NOT rewritten; previous pak may be gone: restore from the backup)"; [ $REMOTE = 1 ] && rcopy -t $L "$BH:$RB/logs/"; exit 1
fi
