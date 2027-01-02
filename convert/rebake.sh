#!/usr/bin/env bash
# rebake.sh <MapName> [platforms]        (platforms: comma list, default "Linux")
#
# Post-conversion REBAKE: turns a reconstructed uncooked map into a properly
# lit, cooked, shippable per-platform pak.  Lightmaps are not recoverable from
# a cooked pak -- they are REBUILT here from the restored source light setup:
#
#   1. source lights    faithful_restore.py with MAPPORT_FAITHFUL_LIGHTS=1: the
#                       unbaked movable-light stand-ins are replaced by the
#                       map's real lights (static/stationary mobility, authored
#                       intensity/falloff/colour, sky light cubemap, fog, PPV,
#                       reflection captures, LightmassImportanceVolume,
#                       WorldSettings.LightmassSettings)
#   2. bake prep        rebake_prep.py: lightmap UVs + resolution on the
#                       pipeline-built meshes, importance volume fallback
#                       matfix_usage.py: map-local flagged copies of stock
#                       materials that lack the StaticLighting usage flag
#   3. LIGHTING         CPU Lightmass + reflection captures
#                       (ResavePackages -buildlighting -buildreflectioncaptures)
#                       uvwarn_check.py: per-mesh Lightmass UV warnings against the
#                       map's last good bake ("BAKE-CHECK FAIL UV-REGRESSION ...")
#   4. NAV              ticking-editor nav build, ALWAYS when this run saved the map (lights/volumes/prep/bake),
#                       then nav_probe.py on the saved map: "NAV-CHECK OK/FAIL on_nav=a/b" (FAIL holds the map)
#   5. closure          recursive dependency closure of the baked map
#   6. COOK             per platform, -noiostore, into a PRIVATE output dir
#                       (never touches the shared Saved/Cooked/<Platform>)
#   7. PAK              <Map>-Recovered-<Platform>NoEditor.pak holding the map,
#                       its BuiltData and every closure package the base client
#                       pak lacks (+ the version file the client validator wants)
#
# Everything host-specific comes from mapport_env.sh (env-overridable).
#   MAPPORT_LM_QUALITY   Preview|Medium|High|Production   (default Medium)
#   MAPPORT_REBAKE_STEPS subset of "lights,prep,bake,nav,closure,cook,pak" (+ "volumes": volume bodies without the
#                        lights step; with lights they are always rebuilt), "bpactors" (restore_bp_actors.py with
#                        MAPPORT_BPACTORS_LIT=1 on an already lit level: the actors of map-local Blueprint classes that the
#                        convert did not build, mesh components Movable, the _BuiltData is not touched) and "bplights"
#                        (repair_bp_lights.py: wrong RESTORED_ spots of Blueprint actors deleted, missing Blueprint lights added
#                        as Movable lights).  Both are off unless named, change no lighting file, need no bake (not in LVL below)
#                        and make the nav step rebuild (new actors can collide).  Order: bpactors, then bplights.
#   skymat               repair_sky_material.py: the material override the source sets on a sky mesh, where the level lost it (FR-8-Ball); needs the material
#                        in the tree (REPAIR_SKYCUBE=1 builds it first); saves the level only when it changed something, BuiltData untouched.
#   MAPPORT_ALLOW_NOBAKE 1 = allow lights/volumes/prep followed by cook/pak without a bake (default: refused, rc 14)
#   MAPPORT_NETVERSION   network version for the pak version file (default: the engine tree's compatible changelist)
#   MAPPORT_REBAKE_OUT   pak output dir (default $MAPPORT_RECOVERED/<Map>/paks)
#   MAPPORT_KEEP_COOKED  1 = keep the private cooked tree (default: delete after pak)
set -uo pipefail
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
MAP="${1:?usage: rebake.sh <MapName> [platforms]}"
PLATFORMS="${2:-Linux}"
# Names go into commandlet switches, find patterns and container names.  "+" is handled below; anything else outside this
# set (spaces, brackets, parentheses, umlauts) needs an alias directory name, as the extraction makes (<Map>__utccN).
case "$MAP" in *[!A-Za-z0-9_.+-]*) echo "FATAL: map name '$MAP' has a character the build cannot pass on: build it under an alias" >&2; exit 2;; esac
W=$MAPPORT_WORK
notrun_init "$W/${MAP}_notrun.tsv"      # steps that did not run (notrun.py); the lane hands its own file down
QUALITY="${MAPPORT_LM_QUALITY:-Medium}"
STEPS=",${MAPPORT_REBAKE_STEPS:-lights,prep,bake,nav,closure,cook,pak},"
# The client unmounts a map pak whose <stem>-version.txt differs from its network
# version ("is version X, but needs to be version Y").  That version is the
# engine's compatible changelist, so take it from the tree being built for.
NETVER="${MAPPORT_NETVERSION:-$(python3 -c 'import json,sys; v=json.load(open(sys.argv[1])); print(v.get("CompatibleChangelist") or v.get("Changelist") or "")' "$MAPPORT_UE/Engine/Build/Build.version" 2>/dev/null)}"
NETVER="${NETVER:-55116800}"
OUT="${MAPPORT_REBAKE_OUT:-$MAPPORT_RECOVERED/$MAP/paks}"
PKG="/Game/RecoveredMaps/$MAP"
UMAP="$MAPPORT_CONTENT/RecoveredMaps/$MAP.umap"
BUILT="$MAPPORT_CONTENT/RecoveredMaps/${MAP}_BuiltData.uasset"
COOKROOT="$W/cooked-rebake/$MAP"
ST="$W/${MAP}_rebake.status"
export MAPPORT_OUTPKG="$PKG" MAPPORT_JSON="$W/$MAP-actors.json"
export MAPPORT_LOSS_OK="$W/$MAP-loss-ok.txt"; : > "$MAPPORT_LOSS_OK"      # what the steps of THIS job remove on purpose (loss_ok.py); nothing carries over
[ -f "$UMAP" ] || { echo "FATAL: $UMAP not found (run convert_map.sh $MAP first)"; exit 2; }
mkdir -p "$OUT"; : > "$ST"
say() { echo "$*" | tee -a "$ST"; }
# the host's bake lock, with its owner beside it (<lock>.owner: pid, map, worker, since).  A waiter says every 10 minutes who holds it; watch.sh raises an alert when the
# holder is not a living build (host-d 2026-12-26: a helper process held it from outside and one bake waited 20 minutes without a word)
bake_lock() { [ -n "${MAPPORT_BAKE_LOCK:-}" ] || return 0; local n=0; exec 9>>"$MAPPORT_BAKE_LOCK"
  until flock -w "${BAKE_LOCK_SAY_S:-600}" 9; do n=$((n+1)); say "  WAIT for the bake lock ($n x ${BAKE_LOCK_SAY_S:-600} s), held by: $(cat "$MAPPORT_BAKE_LOCK.owner" 2>/dev/null || echo "unknown, no owner file")"; sleep "${BAKE_LOCK_PAUSE_S:-1}"; done
  echo "$$ $MAP w${MAPPORT_WORKER_ID:-?} $(date -u +%FT%TZ)" > "$MAPPORT_BAKE_LOCK.owner"; }
bake_unlock() { [ -n "${MAPPORT_BAKE_LOCK:-}" ] || return 0; rm -f "$MAPPORT_BAKE_LOCK.owner"; flock -u 9; exec 9>&-; }
has() { case "$STEPS" in *",$1,"*) return 0;; *) return 1;; esac; }
ed()  { MAPPORT_DOCKER_NAME=ut4-rebake bash "$SC/run_editor.sh" "$@" >/dev/null; }
# MAPPORT_MULTI_LEGS=1 or "R1": the pre-bake legs (faithful restore with lights, Blueprint actors, relocation pass, volume bodies, collision copy,
# mesh UVs, bake prep, zero-normal fix, usage-flag copies) as ONE editor start (multi_legs.py).  A leg the group ran is not launched again.
if [ -f "$SC/multi_legs.sh" ] && [ -f "$SC/multi_legs.py" ] && [ -f "$SC/run_editor_multi.sh" ]; then . "$SC/multi_legs.sh"
else ml_on() { return 1; }; ml_ran() { return 1; }; fi
# The lighting build needs a real RHI (-AllowCommandletRendering).  Use the
# host GPU when there is a render node (the container user must be in the
# node's group), otherwise Mesa lavapipe - which UE only accepts with
# -AllowCPUDevices.  MAPPORT_REBAKE_GPU=auto|none ("none" forces lavapipe).
GPU_ARGS=""; RHI_ARGS="-AllowCPUDevices"
if [ -e /dev/dri/renderD128 ] && [ "${MAPPORT_REBAKE_GPU:-auto}" != "none" ]; then
  GPU_ARGS="--device /dev/dri --group-add $(stat -c %g /dev/dri/renderD128)"; RHI_ARGS=""
fi
# MAPPORT_REBAKE_NODE=renderD128 (default off): hand the bake container exactly ONE render node instead of all of /dev/dri
# (a host with a second, dedicated card whose node must not be passed).  Needs MAPPORT_REBAKE_GPU not "none".
if [ -n "${MAPPORT_REBAKE_NODE:-}" ] && [ "${MAPPORT_REBAKE_GPU:-auto}" != "none" ]; then
  case "$MAPPORT_REBAKE_NODE" in renderD[0-9]*) ;; *) echo "rebake.sh: bad MAPPORT_REBAKE_NODE=$MAPPORT_REBAKE_NODE"; exit 2;; esac
  [ -e "/dev/dri/$MAPPORT_REBAKE_NODE" ] || { echo "rebake.sh: /dev/dri/$MAPPORT_REBAKE_NODE missing"; exit 2; }
  GPU_ARGS="--device /dev/dri/$MAPPORT_REBAKE_NODE --group-add $(stat -c %g "/dev/dri/$MAPPORT_REBAKE_NODE")"; RHI_ARGS=""
fi
rc_all=0

# RULE (coordinator, 2026-12-25): a pak never ships built data older than the level.  lights / volumes / prep save the
# map (lights, actors, lightmap UVs, materials); a faithful restore over a baked map cannot even re-save
# <Map>_BuiltData, the old one stays on disk until the next bake.  So a step list that changes the level and goes on
# to cook or pak without a bake is refused before anything runs.  The same holds across runs: ${MAP}_needsbake is
# written when a level-changing step starts and removed by a good bake.  MAPPORT_ALLOW_NOBAKE=1 overrides both.
NEEDSBAKE="$W/${MAP}_needsbake"; LVL=""
for s in lights volumes prep; do has $s && LVL="$LVL,$s"; done; LVL="${LVL#,}"
if { has cook || has pak; } && ! has bake && [ "${MAPPORT_ALLOW_NOBAKE:-0}" != 1 ]; then
  SL="${STEPS#,}"; SL="${SL%,}"
  if [ -n "$LVL" ]; then
    say "BAKE-CHECK FAIL stale built data: steps $SL change the level without a bake"; say "REBAKE INCOMPLETE rc=14: $MAP"; exit 14
  elif [ -f "$NEEDSBAKE" ]; then
    say "BAKE-CHECK FAIL stale built data: steps $SL cook or pak a level that an earlier run changed without a bake since ($(head -1 "$NEEDSBAKE" | cut -c1-120))"; say "REBAKE INCOMPLETE rc=14: $MAP"; exit 14
  fi
fi
[ -n "$LVL" ] && echo "$(date -u +%FT%TZ) steps=$LVL" > "$NEEDSBAKE"
wp=$(mapport_write_probe) || { echo "$wp"; say "REBAKE STOPPED rc=29 WRONG-HOST: a folder this build writes to is not writable here:${wp#WRITE-PROBE FAIL}"; exit 29; }
# A read-only level or mesh is skipped by the commandlets without an error ("Skipping read-only file", 0/1 packages considered, rc=0): the light build
# then "fails" in two seconds and the nav build goes on over an unlit level (FR-Mars 2026-12-26: a restored copy kept mode r--r--r--).  Stop before anything runs.
if has lights || has volumes || has prep || has bake || has nav; then
  ROF=""
  for f in "$UMAP" "$BUILT" "$MAPPORT_CONTENT/RecoveredMaps/SM_${MAP//-/_}"_*.uasset; do
    [ -f "$f" ] || continue
    [ $(( 8#$(stat -c %a "$f") & 8#200 )) -eq 0 ] && ROF="$ROF ${f##*/}"
  done
  if [ -n "$ROF" ] && [ "${MAPPORT_READONLY_OK:-0}" != 1 ]; then
    say "REBAKE STOPPED rc=35: read-only level files (the commandlets skip them without an error): ${ROF# } (chmod u+w on the live files, not on a secured copy)"; exit 35
  fi
fi

# A run without the lights step after a fresh convert: the convert's own faithful restore (convert_map.sh 12.8) was
# the last T3D import into this level, and its guard lines are in no status a worker reads.  Repeat them here so that
# a FAIL holds the map; not when a later lights run has replaced them (its lines were that run's).
FC="$W/${MAP}_faithful.txt"
if ! has lights && [ -f "$FC" ] && { [ ! -f "$W/${MAP}_faithful_lights.txt" ] || [ "$FC" -nt "$W/${MAP}_faithful_lights.txt" ]; } && grep -aq '^T3D-IMPORT\|^ACTOR-CHECK' "$FC"; then
  say "=== convert's faithful restore (no lights step in this run)"
  grep -a '^T3D-IMPORT\|^ACTOR-CHECK' "$FC" | cut -c1-400 | sed 's/^/  /' | tee -a "$ST"
fi

# the leg versions of this run against the repository's head (alert only: tools/batch59/leg_drift.py)
[ -f "$SC/leg_drift.py" ] && say "  $(python3 "$SC/leg_drift.py" --work "$W" --legs "$SC" --clone "${MAPPORT_CLONE_RUN:-$MAPPORT_DATA/ut4-map-converter}" --map "$MAP" 2>&1 | tail -1 | cut -c1-500)"
# The convert's own QA verdicts (collision QA floor nodes, hole patches, landscape leg) stand in per-leg status files
# and no rebake repeats those legs: print them into this status too (qa_findings.py; buildwarn_lines.sh adds the same
# lines to claims/<Map>/buildwarn whether or not they are here, so a FAIL holds the map either way).
if [ -f "$SC/qa_findings.py" ]; then
  QF="$(python3 "$SC/qa_findings.py" "$W" "$MAP" 2>/dev/null | cut -c1-400)"
  [ -n "$QF" ] && { say "=== convert QA findings (qa_findings.py)"; printf '%s\n' "$QF" | sed 's/^/  /' | tee -a "$ST"; }
fi

# a step that ends without its done marker died half way: what it repairs is missing.  Before the bake it ends the run (no hour of light for half a map);
# checks after the bake hold the map instead (LEG-CHECK FAIL, buildwarn_lines.sh).  MAPPORT_DEAD_STEP_OK=1 only reports.
leg_done() { grep -aq '^done' "$W/${MAP}_$1.txt" 2>/dev/null && return 0; say "  LEG-CHECK FAIL $2 did not finish (see ${MAP}_$1.log)"; [ "${MAPPORT_DEAD_STEP_OK:-0}" = 1 ] || { say "FATAL: DEAD-STEP $2"; exit 28; }; }

# The author's fixed exposure belongs to the author's light.  A run without a light bake keeps the built light, so it must keep the exposure too (check
# only): FR-Sprint's repair wrote the author's exposure over a bake with damped lamps and the map went nearly black (luma 172 -> 16).
PPV_MODE="${MAPPORT_PPV_MODE:-auto}"; has bake || PPV_MODE=check
# ---- group R1: what the steps below would launch one by one, in their order, as one editor start.  The conditions are the ones the steps
# test; the shell's own status lines and FATAL checks below run as before.  A dump without "ClassPath" is left to the old path (FATAL 3).
if ml_on R1 && { has lights || has prep || has volumes; } && { ! has lights || grep -q '"ClassPath"' "$MAPPORT_JSON" 2>/dev/null; }; then
  ml_open R1 $W/${MAP}_R1.plan
  if has lights; then
    MAPPORT_FAITHFUL_LIGHTS=1 MAPPORT_STATUS=$W/${MAP}_faithful_lights.txt MAPPORT_FAITHFUL_T3D=$W/${MAP}-faithful-lights.t3d \
      ml_add faith $SC/faithful_restore.py $W/${MAP}_faithful_lights.log "@stop=$W/${MAP}_faithful_lights.txt::^done"
    if [ -f "$SC/restore_bp_actors.py" ] && [ "${MAPPORT_BPACTORS:-1}" = 1 ] && [ ! -f "$W/${MAP}_bpstatic.txt" ]; then
      MAPPORT_BPCLASS_DIRS="$W/${MAP}-bpdump:$MAPPORT_DATA/mapsrc-out/$MAP/bundle/other" MAPPORT_STATUS=$W/${MAP}_bpactors.txt \
        MAPPORT_BPACTORS_JSON=$W/${MAP}-bpactors.json MAPPORT_BPACTORS_T3D=$W/${MAP}-bpactors.t3d \
        ml_add bpactors $SC/restore_bp_actors.py $W/${MAP}_bpactors.log "@runif=$W/${MAP}_faithful_lights.txt::^unresolved classes"
    fi
    [ -f "$SC/spline_bodies.py" ] && [ "${MAPPORT_BPACTORS:-1}" = 1 ] && [ ! -f "$W/${MAP}_bpstatic.txt" ] && MAPPORT_STATUS=$W/${MAP}_splinebodies.txt ml_add splinebodies $SC/spline_bodies.py $W/${MAP}_splinebodies.log "@runif=$W/${MAP}_faithful_lights.txt::^unresolved classes"
    if [ -f "$SC/relocate_maplocal.py" ] && grep -qiE '(UnrealTournament/Content|/Game)/maps/' "$MAPPORT_JSON" 2>/dev/null; then
      MAPPORT_STATUS=$W/${MAP}_reloc2.txt MAPPORT_MATFIX_DIR=/Game/RecoveredMaps/MatFix ml_add reloc2 $SC/relocate_maplocal.py $W/${MAP}_reloc2.log
    fi
  fi
  # volrec: KillZ / pain / water volumes rebuilt from the author's brushes with the brush rotation (reconstruct_volumes.py drops its Recon_Vol_* and respawns them; nothing else
  # in the level changes, no light bake).  Before the nav build, which reads them; VOLUME-BOX-CHECK FAIL holds the map (2026-12-26: Megapheus, LostMemories, ChocolateFactory).
  if has volumes && [ -f "$SC/reconstruct_volumes.py" ] && [ "${MAPPORT_VOLREC:-1}" = 1 ]; then
    rm -f "$W/${MAP}_volrec.txt"
    MAPPORT_STATUS=$W/${MAP}_volrec.txt ml_add volrec $SC/reconstruct_volumes.py $W/${MAP}_volrec.log
  fi
  if { has volumes || has lights; } && [ -f "$SC/rebuild_volumes.py" ]; then
    rm -f "$W/${MAP}_rebuildvols.txt"
    MAPPORT_STATUS=$W/${MAP}_rebuildvols.txt ml_add vols $SC/rebuild_volumes.py $W/${MAP}_rebuildvols.log
  fi
  if { has volumes || has lights; } && [ -f "$SC/restore_ppv.py" ]; then
    rm -f "$W/${MAP}_ppv.txt"
    MAPPORT_PPV_MODE=$PPV_MODE MAPPORT_STATUS=$W/${MAP}_ppv.txt ml_add ppv $SC/restore_ppv.py $W/${MAP}_ppv.log
  fi
  if { has volumes || has lights; } && [ -f "$SC/restore_bp_light_values.py" ]; then
    rm -f "$W/${MAP}_bplv.txt"
    MAPPORT_STATUS=$W/${MAP}_bplv.txt ml_add bplv $SC/restore_bp_light_values.py $W/${MAP}_bplv.log
  fi
  if { has volumes || has lights; } && [ -f "$SC/light_values_check.py" ]; then
    rm -f "$W/${MAP}_lvc.txt"
    MAPPORT_STATUS=$W/${MAP}_lvc.txt ml_add lvc $SC/light_values_check.py $W/${MAP}_lvc.log
  fi
  if { has volumes || has lights; } && [ -f "$SC/light_rotation_check.py" ]; then
    rm -f "$W/${MAP}_lrc.txt"
    MAPPORT_STATUS=$W/${MAP}_lrc.txt ml_add lrc $SC/light_rotation_check.py $W/${MAP}_lrc.log
  fi
  # the kill height is the author's (auto_killz.py, rule=source) in EVERY rebuild: a level converted by an older rule keeps its own value through a re-cook (Emberstorm -711 for -1000)
  # The collision check of the convert (<Map>_cqa.txt) runs BEFORE the volume bodies of a repair: a node whose floor is a BlockingVolume
# (FR-Cheops n362, FR-D-Day-v3 n528/n529) failed there and the repair kept that stale verdict.  A check older than this run's volume bodies
# that still lists NODE-FAIL lines is repeated here, on the level as the volume step left it (MAPPORT_CQA_REFRESH=0 skips; qa_findings.py
# marks a check that is still older than the bodies STALE).
if [ "${MAPPORT_CQA_REFRESH:-1}" = 1 ] && has volumes && [ -f "$W/${MAP}_cqa.txt" ] && [ -f "$W/${MAP}_rebuildvols.txt" ] \
   && [ "$W/${MAP}_rebuildvols.txt" -nt "$W/${MAP}_cqa.txt" ] && grep -aq '^NODE-FAIL' "$W/${MAP}_cqa.txt" && [ -f "$SC/run_editor_mainloop.sh" ]; then
  say "=== [1b3/7] collision check repeated after the volume bodies (the stored one is older than they are)"
  mv -f "$W/${MAP}_cqa.txt" "$W/${MAP}_cqa.stale.txt"
  MAPPORT_BASEPAK_LIST=$W/basepak-mac.list MAPPORT_TRUTH_DIR=$W/truth415/$MAP MAPPORT_MAINLOOP=1 MAPPORT_STATUS=$W/${MAP}_cqa.txt \
    MAPPORT_DOCKER_NAME=ut4-rebake-loop bash "$SC/run_editor_mainloop.sh" "$SC/collision_qa.py" "$W/${MAP}_cqa.log" "$W/${MAP}_cqa.txt" >/dev/null 2>&1 || true
  [ -s "$W/${MAP}_cqa.txt" ] || mv -f "$W/${MAP}_cqa.stale.txt" "$W/${MAP}_cqa.txt"      # the repeat produced nothing: keep the old verdict (it is marked STALE)
  say "  $(grep -a 'QA-COLLISION:' "$W/${MAP}_cqa.txt" 2>/dev/null | tail -1 | cut -c1-300)"
fi

if [ -f "$SC/auto_killz.py" ] && [ -s "$MAPPORT_JSON" ] && [ "${MAPPORT_KILLZ_REBAKE:-1}" = 1 ]; then
    rm -f "$W/${MAP}_killz.txt"
    MAPPORT_KILLZ_MARGIN=120 MAPPORT_STATUS=$W/${MAP}_killz.txt ml_add killz $SC/auto_killz.py $W/${MAP}_killz.log
  fi
  if has prep; then
    if [ -f "$SC/collfix.py" ] && [ "${MAPPORT_FCOLL_REBAKE:-0}" = 1 ]; then
      rm -f "$W/${MAP}_fcollfix.txt"
      MAPPORT_FCOLL_COPY_ONLY=1 MAPPORT_COLLISION_MODIFIED=$W/$MAP-collision-modified.txt MAPPORT_STATUS=$W/${MAP}_fcollfix.txt \
        ml_add fcollfix $SC/force_collision.py $W/${MAP}_fcollfix.log
    fi
    MD=""; for r in "$MAPPORT_DATA/mapsrc-out" "$MAPPORT_DATA/mapsrc-src"; do [ -z "$MD" ] && ls "$r/$MAP/bundle/meshes"/*.json >/dev/null 2>&1 && MD="$r/$MAP/bundle/meshes"; done
    if [ -n "$MD" ] && [ -f "$SC/mesh_uv_restore.py" ]; then
      MAPPORT_MESH_DIR="$MD" MAPPORT_STATUS=$W/${MAP}_meshuv.txt ml_add meshuv $SC/mesh_uv_restore.py $W/${MAP}_meshuv.log
    fi
    MAPPORT_STATUS=$W/${MAP}_rebakeprep.txt ml_add prep $SC/rebake_prep.py $W/${MAP}_rebakeprep.log "@stop=$W/${MAP}_rebakeprep.txt::^done"
    if [ -f "$SC/mesh_normals_inplace.py" ] && [ "${MAPPORT_ZN_INPLACE:-1}" = 1 ]; then
      MAPPORT_ZN_LEFT=$W/${MAP}_rebakeprep.txt MAPPORT_STATUS=$W/${MAP}_zninplace.txt \
        ml_add zninplace $SC/mesh_normals_inplace.py $W/${MAP}_zninplace.log "@runif=$W/${MAP}_rebakeprep.txt::^ZN-LEFT "
    fi
    if [ -f "$SC/matfix_usage.py" ] && [ "${MAPPORT_MATFIX_USAGE:-1}" = 1 ]; then
      MAPPORT_STATUS=$W/${MAP}_matfixusage.txt ml_add matfixusage $SC/matfix_usage.py $W/${MAP}_matfixusage.log
    fi
  fi
  say "=== group R1: one editor start"; MAPPORT_DOCKER_NAME=ut4-rebake ml_run R1 $W/${MAP}_R1.plan $W/${MAP}_R1.log | tee -a "$ST"
fi

if has lights; then
  say "=== [1/7] restore source lights (faithful_restore, lights on)"
  grep -q '"ClassPath"' "$MAPPORT_JSON" 2>/dev/null || { say "FATAL: $MAPPORT_JSON has no ClassPath (re-run the dump leg with the v4 dumper)"; exit 3; }
  ml_ran R1 faith || MAPPORT_FAITHFUL_LIGHTS=1 MAPPORT_STATUS=$W/${MAP}_faithful_lights.txt \
    MAPPORT_FAITHFUL_T3D=$W/${MAP}-faithful-lights.t3d \
    ed "$SC/faithful_restore.py" "$W/${MAP}_faithful_lights.log"
  grep -q "^done" "$W/${MAP}_faithful_lights.txt" || { say "FATAL: faithful_restore failed"; tail -5 "$W/${MAP}_faithful_lights.txt"; exit 4; }
  say "  $(grep '^summary' $W/${MAP}_faithful_lights.txt)"
  # one status line per guard line (a FAIL is copied into claims/<Map>/buildwarn line by line)
  grep -a '^T3D-IMPORT\|^ACTOR-CHECK' "$W/${MAP}_faithful_lights.txt" 2>/dev/null | cut -c1-400 | sed 's/^/  /' | tee -a "$ST"
  FAITHFUL_RAN=1
  # actors of map-local Blueprint classes (the faithful leg's "unresolved classes"): built here for a map that was
  # converted before restore_bp_actors existed; a map that has them already is left alone (the leg skips an actor
  # whose label is in the map).  Before the relocation pass below, which repoints their /Game/Maps meshes too.
  if [ -f "$SC/restore_bp_actors.py" ] && [ "${MAPPORT_BPACTORS:-1}" = 1 ] && [ ! -f "$W/${MAP}_bpstatic.txt" ] && grep -q '^unresolved classes' "$W/${MAP}_faithful_lights.txt"; then
    ml_ran R1 bpactors || MAPPORT_BPCLASS_DIRS="$W/${MAP}-bpdump:$MAPPORT_DATA/mapsrc-out/$MAP/bundle/other" MAPPORT_STATUS=$W/${MAP}_bpactors.txt \
      MAPPORT_BPACTORS_JSON=$W/${MAP}-bpactors.json MAPPORT_BPACTORS_T3D=$W/${MAP}-bpactors.t3d \
      ed "$SC/restore_bp_actors.py" "$W/${MAP}_bpactors.log"
    leg_done bpactors "Blueprint actors"
    say "  $(grep -a '^BP-ACTORS' $W/${MAP}_bpactors.txt 2>/dev/null | tail -1 | cut -c1-200)"
    if [ -f "$SC/spline_bodies.py" ]; then
      ml_ran R1 splinebodies || MAPPORT_STATUS=$W/${MAP}_splinebodies.txt ed "$SC/spline_bodies.py" "$W/${MAP}_splinebodies.log"
      grep -aq '^done' "$W/${MAP}_splinebodies.txt" 2>/dev/null || { echo "SPLINE-BODY-CHECK FAIL the leg did not finish" >> "$W/${MAP}_splinebodies.txt"; say "  SPLINE-BODY-CHECK FAIL the leg did not finish (see ${MAP}_splinebodies.log)"; }
      say "  $(grep -a '^SPLINE-BODIES' $W/${MAP}_splinebodies.txt 2>/dev/null | tail -1 | cut -c1-200)"
    fi
  fi
  # The faithful restore re-applies the DUMPED properties, and with them the original /Game/Maps/<folder> paths the
  # early relocation leg had repointed (FR-8-Ball-v02: 30 packages relocated, 15 still missing in the client because
  # its spheres' OverrideMaterials came back).  Run the relocation's repoint pass again on the restored actors.
  if [ -f "$SC/relocate_maplocal.py" ] && grep -qiE '(UnrealTournament/Content|/Game)/maps/' "$MAPPORT_JSON" 2>/dev/null; then
    ml_ran R1 reloc2 || MAPPORT_STATUS=$W/${MAP}_reloc2.txt MAPPORT_MATFIX_DIR=/Game/RecoveredMaps/MatFix ed "$SC/relocate_maplocal.py" "$W/${MAP}_reloc2.log"
    leg_done reloc2 "relocation after the restore"
    say "  relocation after restore: $(grep -E '^repointed|^relocated=' $W/${MAP}_reloc2.txt 2>/dev/null | tr '\n' ' ')"
  fi
fi

# Volume collision bodies.  The T3D import gives a volume its brush polygons and no body (a BlockingVolume does not
# block in the client, a game volume never registers a pawn), so every run of the faithful restore above is followed
# by rebuild_volumes.py, which builds the bodies and probes them (VOLUME-BODIES OK|INFO|FAIL).  Without the lights
# step the leg runs only when "volumes" is named (repair of a map converted before the fix; never in the default
# steps, never added to a plain prep,... list).  A FAIL does not stop the run: it is a finding that holds the map
# (claims/<Map>/buildwarn), like PREP-CHECK FAIL.
if has volumes || [ "${FAITHFUL_RAN:-0}" = 1 ]; then
  say "=== [1b/7] volume collision bodies (rebuild_volumes.py)"
  if has volumes && [ -f "$SC/reconstruct_volumes.py" ] && [ "${MAPPORT_VOLREC:-1}" = 1 ]; then
    ml_ran R1 volrec || { rm -f "$W/${MAP}_volrec.txt"; MAPPORT_STATUS=$W/${MAP}_volrec.txt ed "$SC/reconstruct_volumes.py" "$W/${MAP}_volrec.log"; }
    leg_done volrec "volume reconstruction (reconstruct_volumes.py)"
    grep -aE '^(VOLUME-BOX-CHECK|VOLUME-DEDUPE-CHECK|VOLUME-CLASSES|VOLUME-PARTS-CHECK|PARTS-|ROTATED )' "$W/${MAP}_volrec.txt" 2>/dev/null | cut -c1-500 | while IFS= read -r L_; do say "  $L_"; done      # FAIL holds the map (buildwarn_lines.sh)
    grep -aq '^VOLUME-BOX-CHECK' "$W/${MAP}_volrec.txt" 2>/dev/null || say "  VOLUME-BOX-CHECK FAIL the leg wrote no verdict (see ${MAP}_volrec.log)"
    grep -aq '^VOLUME-DEDUPE-CHECK' "$W/${MAP}_volrec.txt" 2>/dev/null || say "  VOLUME-DEDUPE-CHECK FAIL the leg wrote no verdict (see ${MAP}_volrec.log)"
  fi
  ml_ran R1 vols || rm -f "$W/${MAP}_rebuildvols.txt"
  [ -f "$SC/rebuild_volumes.py" ] && { ml_ran R1 vols || MAPPORT_STATUS=$W/${MAP}_rebuildvols.txt ed "$SC/rebuild_volumes.py" "$W/${MAP}_rebuildvols.log"; }
  VB="$(grep -a '^VOLUME-BODIES' "$W/${MAP}_rebuildvols.txt" 2>/dev/null | tail -1 | cut -c1-300)"
  say "  ${VB:-VOLUME-BODIES FAIL the leg did not finish (see $W/${MAP}_rebuildvols.log)}"
  VP="$(grep -a '^VOLUME-PROPS-CHECK' "$W/${MAP}_rebuildvols.txt" 2>/dev/null | tail -1 | cut -c1-300)"
  [ -n "$VP" ] && say "  $VP"                      # the author's gameplay properties of every volume (volume_props.py); FAIL holds the map
  VE="$(grep -a '^VOLUME-EXTENT-CHECK' "$W/${MAP}_rebuildvols.txt" 2>/dev/null | tail -1 | cut -c1-400)"
  [ -n "$VE" ] && say "  $VE"                      # a body that reaches outside its authored hull bounds (bv_tops.extent_probes); FAIL holds the map
  grep -a '^VOLUME-PRIORITY' "$W/${MAP}_rebuildvols.txt" 2>/dev/null | cut -c1-300 | while IFS= read -r L_; do say "  $L_"; done      # a team volume raised over an author kill slab (volume_priority.py): one line per change, for the release note
  # every PostProcessVolume of the source is in the level with its brush, priority, blend and every overridden setting (ppv_fidelity.py); a level
  # that differs is repaired by respawning the source volumes, then checked again.  FAIL holds the map (buildwarn).
  if [ -f "$SC/restore_ppv.py" ]; then
    ml_ran R1 ppv || { rm -f "$W/${MAP}_ppv.txt"; MAPPORT_PPV_MODE=$PPV_MODE MAPPORT_STATUS=$W/${MAP}_ppv.txt ed "$SC/restore_ppv.py" "$W/${MAP}_ppv.log"; }
    PPVL="$(grep -aE '^((before|after) )?PPV-CHECK ' "$W/${MAP}_ppv.txt" 2>/dev/null | tail -1 | sed -E 's/^(before|after) //' | cut -c1-400)"      # the leg writes "before PPV-CHECK ..." / "after PPV-CHECK ..."
    [ "$PPV_MODE" != check ] || PPVL=$(printf '%s' "$PPVL" | sed 's/^PPV-CHECK FAIL/PPV-KEPT (no light bake: exposure left as it was) differs from the source:/')      # PPV-KEEP-FILTER
    say "  ${PPVL:-PPV-CHECK FAIL the leg did not finish (see $W/${MAP}_ppv.log)}"
    grep -a '^PPV-SETTINGS-NO-COUNTERPART' "$W/${MAP}_ppv.txt" 2>/dev/null | tail -1 | cut -c1-300 | sed 's/^/  /' | tee -a "$ST"
  fi
  # the author's per-instance light values of stock Blueprint actors (BP_WallTorch intensity / radius, bp_light_values.py): written, the script run again,
  # what the construction script puts back carried by a stand-alone light.  FAIL = a lamp of the source differs in the level (buildwarn).
  if [ -f "$SC/restore_bp_light_values.py" ]; then
    ml_ran R1 bplv || { rm -f "$W/${MAP}_bplv.txt"; MAPPORT_STATUS=$W/${MAP}_bplv.txt ed "$SC/restore_bp_light_values.py" "$W/${MAP}_bplv.log"; }
    BPLV="$(grep -a '^BP-LIGHT-VALUES-CHECK' "$W/${MAP}_bplv.txt" 2>/dev/null | tail -1 | cut -c1-400)"
    say "  ${BPLV:-BP-LIGHT-VALUES-CHECK FAIL the leg did not finish (see $W/${MAP}_bplv.log)}"
  fi
  # every author PointLight / SpotLight against the level: intensity, radius, colour, and Movable where the source is not (= unbaked)
  if [ -f "$SC/light_values_check.py" ]; then
    ml_ran R1 lvc || { rm -f "$W/${MAP}_lvc.txt"; MAPPORT_STATUS=$W/${MAP}_lvc.txt ed "$SC/light_values_check.py" "$W/${MAP}_lvc.log"; }
    LVC="$(grep -a '^LIGHT-VALUES-CHECK' "$W/${MAP}_lvc.txt" 2>/dev/null | tail -1 | cut -c1-400)"
    say "  ${LVC:-LIGHT-VALUES-CHECK FAIL the leg did not finish (see $W/${MAP}_lvc.log)}"
    lvc_guard "$LVC"      # FAIL or no line = TROUBLE "step not run: light_values_check" (mapport_env.sh)
  else
    lvc_guard ""
  fi
  # the direction of every author DirectionalLight / SpotLight (a rotation missing in the dump is the class default: class_rot_default.py).  FAIL or no line = TROUBLE.
  if [ -f "$SC/light_rotation_check.py" ]; then
    ml_ran R1 lrc || { rm -f "$W/${MAP}_lrc.txt"; MAPPORT_STATUS=$W/${MAP}_lrc.txt ed "$SC/light_rotation_check.py" "$W/${MAP}_lrc.log"; }
    LRC="$(grep -a '^LIGHT-ROTATION-CHECK' "$W/${MAP}_lrc.txt" 2>/dev/null | tail -1 | cut -c1-400)"
    say "  ${LRC:-LIGHT-ROTATION-CHECK FAIL the leg did not finish (see $W/${MAP}_lrc.log)}"
    # a repair without a bake leaves the lights (and the lightmap that belongs to them) alone: there a wrong rotation is a known item for the next bake, not a failed step
    if ! has lights && [ "${FAITHFUL_RAN:-0}" != 1 ] && case "$LRC" in "LIGHT-ROTATION-CHECK FAIL"*) true;; *) false;; esac; then say "  LIGHT-ROTATION INFO known, waits for the next light bake"; notrun_clear light_rotation_check
    else case "$LRC" in "LIGHT-ROTATION-CHECK OK"*) notrun_clear light_rotation_check;; *) notrun_add light_rotation_check "${LRC:-no LIGHT-ROTATION-CHECK line: the check did not run or did not finish}";; esac; fi
  fi
fi

if [ -f "$SC/auto_killz.py" ] && [ -s "$MAPPORT_JSON" ] && [ "${MAPPORT_KILLZ_REBAKE:-1}" = 1 ] && { has volumes || has lights || has prep || [ "${FAITHFUL_RAN:-0}" = 1 ]; }; then
  say "=== [1b2/7] kill height = the author's (auto_killz.py, rule=source)"
  ml_ran R1 killz || { rm -f "$W/${MAP}_killz.txt"; MAPPORT_KILLZ_MARGIN=120 MAPPORT_STATUS=$W/${MAP}_killz.txt ed "$SC/auto_killz.py" "$W/${MAP}_killz.log"; }
  KC="$(grep -a '^KILLZ-CHECK' "$W/${MAP}_killz.txt" 2>/dev/null | tail -1 | cut -c1-300)"
  say "  ${KC:-KILLZ-CHECK FAIL the leg did not finish (see $W/${MAP}_killz.log)}"
  grep -a '^rule=\|^source KillZ' "$W/${MAP}_killz.txt" 2>/dev/null | cut -c1-200 | while IFS= read -r L_; do say "  $L_"; done
fi

if has bpactors; then
  say "=== [1c/7] Blueprint actors on a lit level (restore_bp_actors.py, LIT)"
  rm -f "$W/${MAP}_bpactors.txt"
  if [ -f "$SC/restore_bp_actors.py" ]; then
    MAPPORT_BPACTORS_LIT=1 MAPPORT_BPCLASS_DIRS="$W/${MAP}-bpdump:$MAPPORT_DATA/mapsrc-out/$MAP/bundle/other" MAPPORT_STATUS=$W/${MAP}_bpactors.txt \
      MAPPORT_BPACTORS_JSON=$W/${MAP}-bpactors.json MAPPORT_BPACTORS_T3D=$W/${MAP}-bpactors.t3d \
      ed "$SC/restore_bp_actors.py" "$W/${MAP}_bpactors.log"
  fi
  if [ -f "$SC/spline_bodies.py" ]; then       # the author's bodies of spline mesh components, after the Blueprint step and before the navigation
    rm -f "$W/${MAP}_splinebodies.txt"
    MAPPORT_STATUS=$W/${MAP}_splinebodies.txt ed "$SC/spline_bodies.py" "$W/${MAP}_splinebodies.log"
    grep -aq '^done' "$W/${MAP}_splinebodies.txt" 2>/dev/null || echo "SPLINE-BODY-CHECK FAIL the leg did not finish (see ${MAP}_splinebodies.log)" >> "$W/${MAP}_splinebodies.txt"
    grep -a '^SPLINE-BODIES\|^SPLINE-BODY-CHECK FAIL\|^AUTHOR-HULL' "$W/${MAP}_splinebodies.txt" 2>/dev/null | cut -c1-300 | sed 's/^/  /' | tee -a "$ST"
  fi
  grep -aq '^done' "$W/${MAP}_bpactors.txt" 2>/dev/null || say "  BP-ACTOR-CHECK FAIL the leg did not finish (see ${MAP}_bpactors.log)"
  grep -a '^BP-ACTORS\|^BP-ACTOR-CHECK\|^SKY-ACTOR-CHECK\|^LAUNCH\|^LIT ' "$W/${MAP}_bpactors.txt" 2>/dev/null | cut -c1-400 | sed 's/^/  /' | tee -a "$ST"
fi
if has bplights; then
  say "=== [1d/7] Blueprint lights (repair_bp_lights.py)"
  rm -f "$W/${MAP}_bplights.txt"
  if [ -f "$SC/repair_bp_lights.py" ]; then
    MAPPORT_BPCLASS_DIRS="$W/${MAP}-bpdump:$MAPPORT_DATA/mapsrc-out/$MAP/bundle/other" MAPPORT_STATUS=$W/${MAP}_bplights.txt \
      ed "$SC/repair_bp_lights.py" "$W/${MAP}_bplights.log"
  fi
  grep -aq '^done' "$W/${MAP}_bplights.txt" 2>/dev/null || say "  BP-LIGHT-CHECK FAIL the leg did not finish (see ${MAP}_bplights.log)"
  grep -a '^BP-LIGHTS\|^BP-LIGHT-CHECK' "$W/${MAP}_bplights.txt" 2>/dev/null | cut -c1-400 | sed 's/^/  /' | tee -a "$ST"
fi

if has skymat; then
  say "=== [1e/7] sky material overrides (repair_sky_material.py)"
  rm -f "$W/${MAP}_skymat.txt"
  if [ -f "$SC/repair_sky_material.py" ]; then
    MAPPORT_BPCLASS_DIRS="$W/${MAP}-bpdump:$MAPPORT_DATA/mapsrc-out/$MAP/bundle/other" MAPPORT_STATUS=$W/${MAP}_skymat.txt \
      ed "$SC/repair_sky_material.py" "$W/${MAP}_skymat.log"
  fi
  grep -aq '^done' "$W/${MAP}_skymat.txt" 2>/dev/null || say "  SKYMAT-CHECK FAIL the leg did not finish (see ${MAP}_skymat.log)"
  grep -a '^SKYMAT' "$W/${MAP}_skymat.txt" 2>/dev/null | cut -c1-400 | sed 's/^/  /' | tee -a "$ST"
fi

if has prep; then
  say "=== [2/7] bake prep (lightmap UVs, importance volume)"
  # A map converted before 0f5cd87 relies on stock tree meshes that the collision leg had flagged IN PLACE; once the
  # tree file is pristine again the cook would ship the mesh without collision.  force_collision.py in copy-only mode
  # moves such components onto /Game/RecoveredMaps/CollFix copies (no profile, liquid or in-place change; saves the map
  # only when it repointed something; nothing to do on a map converted in copy mode).  Off unless MAPPORT_FCOLL_REBAKE=1 (no proof run on a finished map yet, 2026-12-25).
  # A failure of the leg does not stop the rebake.
  if [ -f "$SC/collfix.py" ] && [ "${MAPPORT_FCOLL_REBAKE:-0}" = 1 ]; then
    ml_ran R1 fcollfix || rm -f "$W/${MAP}_fcollfix.txt"
    ml_ran R1 fcollfix || MAPPORT_FCOLL_COPY_ONLY=1 MAPPORT_COLLISION_MODIFIED=$W/$MAP-collision-modified.txt MAPPORT_STATUS=$W/${MAP}_fcollfix.txt \
      ed "$SC/force_collision.py" "$W/${MAP}_fcollfix.log" || true
    if grep -q "^done" "$W/${MAP}_fcollfix.txt" 2>/dev/null; then say "  $(grep -a '^FORCE-COLLISION' "$W/${MAP}_fcollfix.txt" | tail -1)"
    else say "  WARN: collision copy step did not finish (see ${MAP}_fcollfix.log); the map keeps its stock mesh references"; fi
    grep -a '^NOT FIXED' "$W/${MAP}_fcollfix.txt" 2>/dev/null | head -5 | cut -c1-300 | sed 's/^/  /' | tee -a "$ST"
  fi
  # the map's own meshes get the author's UV channels + lightmap index back (mapsrc bundle meshes/*.json) before prep looks at them
  MD=""; for r in "$MAPPORT_DATA/mapsrc-out" "$MAPPORT_DATA/mapsrc-src"; do [ -z "$MD" ] && ls "$r/$MAP/bundle/meshes"/*.json >/dev/null 2>&1 && MD="$r/$MAP/bundle/meshes"; done
  if [ -n "$MD" ] && [ -f "$SC/mesh_uv_restore.py" ]; then
    ml_ran R1 meshuv || MAPPORT_MESH_DIR="$MD" MAPPORT_STATUS=$W/${MAP}_meshuv.txt ed "$SC/mesh_uv_restore.py" "$W/${MAP}_meshuv.log"
    leg_done meshuv "mesh UV restore"
    say "  $(grep '^MESH-UV' $W/${MAP}_meshuv.txt 2>/dev/null | tail -1)"
  fi
  # the cap of the first try comes from the map's largest landscape block (<Map>_land.txt "tris="): a block of 1 M triangles or more needs the
  # unshared normal copy (about 3 GB on top of the editor) unless the landscape leg built it with split back vertices; 16g from the start,
  # not after a killed try.  Not below the lane's own cap.
  PREP_FIRST="$MAPPORT_MEM"
  LT=$(grep -ao 'tris=[0-9]*' "$W/${MAP}_land.txt" 2>/dev/null | cut -d= -f2 | sort -n | tail -1)
  if [ "${LT:-0}" -ge 1000000 ] && ! grep -aq 'landscape normals: split back vertices' "$W/${MAP}_land.txt" 2>/dev/null; then
    case "$MAPPORT_MEM" in 8g|4g|6g|[0-9]g|1[0-5]g) PREP_FIRST="${MAPPORT_PREP_MEM:-16g}"; say "  bake prep: largest landscape block has $LT triangles: first try at $PREP_FIRST";; esac
  fi
  # a cap that the job or the person running it SETS for the prep (MAPPORT_PREP_MEM, e.g. from the queue row) wins over the lane's cap: it is the first try, never only a later one
  if [ -n "${MAPPORT_PREP_MEM:-}" ] && [ "${MAPPORT_PREP_MEM%g}" -gt "${PREP_FIRST%g}" ] 2>/dev/null; then PREP_FIRST="$MAPPORT_PREP_MEM"; say "  bake prep: first try at $PREP_FIRST (MAPPORT_PREP_MEM)"; fi
  [ "$PREP_FIRST" = "$MAPPORT_MEM" ] || bake_lock
  ml_ran R1 prep || MAPPORT_MEM="$PREP_FIRST" MAPPORT_STATUS=$W/${MAP}_rebakeprep.txt ed "$SC/rebake_prep.py" "$W/${MAP}_rebakeprep.log"
  [ "$PREP_FIRST" = "$MAPPORT_MEM" ] || bake_unlock
  # prep rebuilds the zero-normal meshes; a landscape (SM_*_Landscape_*) has millions of corners and its unshared copy needs about 3 GB per mesh on top of the editor: at the 8 GB step cap the editor is
  # killed (rc=137 both tries) and the build ended rc=5 after two hours, again and again (FR-U-Party x3, FR-Mars).  Once more with the big cap (MAPPORT_PREP_MEM, else MAPPORT_BAKE_MEM, else 16g), one container
  # of that size at a time; the status files of the killed try are kept.  A prep that still has no `done` ends with its own code 33, not 5.
  if ! grep -q "^done" "$W/${MAP}_rebakeprep.txt" 2>/dev/null; then
    PREP_MEM="${MAPPORT_PREP_MEM:-${MAPPORT_BAKE_MEM:-16g}}"
    # never the same cap again after a kill: when the retry cap is not above the first try's, double the first try's (24 GB max)
    _gb() { echo "${1%g}"; }
    [ "$(_gb "$PREP_MEM")" -gt "$(_gb "$PREP_FIRST")" ] 2>/dev/null || { PREP_MEM="$(( $(_gb "$PREP_FIRST") * 2 ))g"; [ "$(_gb "$PREP_MEM")" -le 24 ] || PREP_MEM=24g; }
    if [ "$PREP_MEM" != "$PREP_FIRST" ]; then
      say "  bake prep did not finish at $PREP_FIRST (killed by the memory cap?): again with $PREP_MEM (one at a time on this host)"
      cp "$W/${MAP}_rebakeprep.log" "$W/${MAP}_rebakeprep.killed.log" 2>/dev/null || true
      bake_lock
      MAPPORT_MEM="$PREP_MEM" MAPPORT_STATUS=$W/${MAP}_rebakeprep.txt ed "$SC/rebake_prep.py" "$W/${MAP}_rebakeprep.log"
      bake_unlock
    fi
  fi
  grep -q "^done" "$W/${MAP}_rebakeprep.txt" || { say "FATAL: rebake_prep did not finish at ${PREP_MEM:-$MAPPORT_MEM} either (see ${MAP}_rebakeprep.log: $(tail -c 200 "$W/${MAP}_rebakeprep.log" 2>/dev/null | tr '\n' ' ' | cut -c1-160)); not a transient host fault, the same call fails the same way"; exit 33; }
  grep "^LIGHT-CHECK" "$W/${MAP}_rebakeprep.txt" | tail -1 | cut -c1-240 | sed 's/^/  /' | tee -a "$ST"
  grep "^LIGHT-SUM" "$W/${MAP}_rebakeprep.txt" | tail -1 | cut -c1-400 | sed 's/^/  /' | tee -a "$ST"     # the light power at bake start against the source (light_sum.py)
  grep "^LIGHT-ID-CHECK" "$W/${MAP}_rebakeprep.txt" | tail -1 | cut -c1-240 | sed 's/^/  /' | tee -a "$ST"    # hidden collision meshes: a Lightmass id each (light_guid.py)
  say "  $(grep -E 'lightmap UVs|LightmassImportanceVolume' $W/${MAP}_rebakeprep.txt | tr '\n' ' ')"
  # zero-normal meshes still in use after prep (users a Blueprint rebuilds on load): the map's own mesh asset is
  # replaced in place by a copy of its _N clone; that leg repeats the check, and its verdict is the one shown
  PC="$(grep -E '^PREP-CHECK' $W/${MAP}_rebakeprep.txt | tail -1)"
  if grep -q '^ZN-LEFT ' "$W/${MAP}_rebakeprep.txt" && [ -f "$SC/mesh_normals_inplace.py" ] && [ "${MAPPORT_ZN_INPLACE:-1}" = 1 ]; then
    ml_ran R1 zninplace || MAPPORT_ZN_LEFT=$W/${MAP}_rebakeprep.txt MAPPORT_STATUS=$W/${MAP}_zninplace.txt ed "$SC/mesh_normals_inplace.py" "$W/${MAP}_zninplace.log"
    grep -a '^ZN-INPLACE' "$W/${MAP}_zninplace.txt" 2>/dev/null | head -20 | cut -c1-300 | sed 's/^/  /' | tee -a "$ST"
    # a host whose content tree is read-only (a lent machine) cannot repair these meshes: the queue gives the map to another host (bq.py, "not-on")
    if grep -aq '^ZN-INPLACE skipped .*read-only content here' "$W/${MAP}_zninplace.txt" 2>/dev/null; then say "FATAL: WRONG-HOST read-only content here: meshes without normals cannot be replaced"; exit 29; fi
    P2="$(grep -a '^PREP-CHECK' "$W/${MAP}_zninplace.txt" 2>/dev/null | tail -1)"
    if [ -n "$P2" ]; then PC="$P2"; else leg_done zninplace "zero-normal repair"; say "  ZN-INPLACE leg did not finish (see $W/${MAP}_zninplace.log); prep's check stands"; fi
  fi
  say "  $PC"
  # stock materials on lightmapped / instanced meshes without the usage flag: map-local flagged copies, set as
  # component overrides (the client would draw the default material: "missing usage flag StaticLighting")
  if [ -f "$SC/matfix_usage.py" ] && [ "${MAPPORT_MATFIX_USAGE:-1}" = 1 ]; then
    ml_ran R1 matfixusage || MAPPORT_STATUS=$W/${MAP}_matfixusage.txt ed "$SC/matfix_usage.py" "$W/${MAP}_matfixusage.log"
    grep -aE '^MATFIX-USAGE-(MAT|BSP) ' "$W/${MAP}_matfixusage.txt" 2>/dev/null | head -40 | cut -c1-320 | sed 's/^/  /' | tee -a "$ST"
    leg_done matfixusage "material usage copies"
    say "  $(grep -a '^MATFIX-USAGE ' "$W/${MAP}_matfixusage.txt" 2>/dev/null | tail -1 | grep . || echo 'MATFIX-USAGE leg did not finish (see '"$W/${MAP}_matfixusage.log"')')"
  fi
fi

if has bake; then
  say "=== [3/7] LIGHTING: CPU Lightmass ($QUALITY) + reflection captures"
  t0=$(date +%s)
  rm -f "$BUILT"
  # UV-warning regression check (uvwarn_check.py).  ${MAP}_uvwarn.tsv = per-mesh warning counts of the latest bake,
  # ${MAP}_uvwarn.tsv.prev = the REFERENCE: the last bake that did not regress (it does not move while a regression
  # stands; to accept one: cp the .tsv over the .prev).  A map baked before this check existed gets its reference
  # from the log this bake is about to overwrite.
  UVW="$W/${MAP}_uvwarn.tsv"
  if [ -f "$SC/uvwarn_check.py" ] && [ ! -f "$UVW.prev" ] && grep -aqE "Lightmass on .*total" "$W/${MAP}_lightmass.log" 2>/dev/null; then
    python3 "$SC/uvwarn_check.py" counts "$W/${MAP}_lightmass.log" "$UVW.prev" >/dev/null 2>&1 || rm -f "$UVW.prev"
  fi
  # -filemapcachesize=0: on 5.9 the commandlet could not move the freshly written
  # <Map>_BuiltData temp file from Saved/ into Content/ ("MoveFile was unable to
  # move ... Error Code 2"): the Unix file layer's case-insensitive path cache
  # did not see the temp file.  Disabling that cache for the bake avoids it.
  # The editor talks to UnrealLightmass over UDP messaging (Swarm), and the
  # Swarm layer first checks that it can join the 230.0.0.1 multicast group.
  # That needs an interface with a multicast route: it fails with --network
  # none ("Failed to connect to Swarm") and on an --internal network (no
  # gateway).  So the bake alone runs on the default bridge, with name
  # resolution pointed at nothing (--dns 127.0.0.1) so the engine cannot
  # look up - and therefore cannot upload to - any outside host.
  BAKE_NET="${MAPPORT_BAKE_NET:-bridge}"
  # Lightmass uses every core: with several workers on the host, bakes take turns (MAPPORT_BAKE_LOCK: ONE file per host, work-mapport/batch59/bake.lock,
  # the same for every lane).  The bake container alone gets MAPPORT_BAKE_MEM (the lane's big cap); every other step MAPPORT_MEM.
  bake_lock; t0=$(date +%s)
  # the bake starts only with MAPPORT_BAKE_MIN_AVAIL_MB available (the other legs: MAPPORT_MIN_AVAIL_MB); after the lock, so the figure is the one that holds now
  [ -n "${MAPPORT_BAKE_MIN_AVAIL_MB:-}" ] && { mapport_wait_mem "$MAPPORT_BAKE_MIN_AVAIL_MB" || say "  WAIT the bake started with less than $MAPPORT_BAKE_MIN_AVAIL_MB MB available after the wait"; }
  # A Lightmass that crashes or stops working does not end the editor: it waits for ever and keeps the host's bake lock
  # (MeltDown family, 2026-12-25).  bake_watchdog.sh stops THIS bake's container by its exact name when that happens.
  BAKE_CT="ut4-rebake-${MAP//[^A-Za-z0-9_.-]/_}${MAPPORT_WORKER_ID:+-w$MAPPORT_WORKER_ID}"; rm -f "$W/${MAP}_bakestall.txt"; WD=""
  if [ -f "$SC/bake_watchdog.sh" ]; then
    bash "$SC/bake_watchdog.sh" "$BAKE_CT" "$W/${MAP}_lightmass.log" "$W/${MAP}_bakestall.txt" $$ 9>&- >/dev/null 2>&1 & WD=$!
  fi
  # ResavePackages splits -MAP= at "+" (FR-Heist+ baked and OVERWROTE the stock map FR-Heist); -PACKAGE= is taken whole.
  BAKE_MAP_ARG="-MAP=$MAP"; case "$MAP" in *+*) BAKE_MAP_ARG="-PACKAGE=$PKG";; esac
  # MAPPORT_BAKE_MEM (default: unset = the host cap): a host that gives the lighting container more memory than the other legs
  bake_run() {  # $1 = memory cap
  MAPPORT_MEM="$1" MAPPORT_CPUS="${MAPPORT_BAKE_CPUS:-$MAPPORT_CPUS}" MAPPORT_DOCKER_NET="$BAKE_NET" MAPPORT_DOCKER_ARGS="$GPU_ARGS --dns 127.0.0.1" MAPPORT_NOTRUN_STEP=bake mapport_docker "ut4-rebake-${MAP//[^A-Za-z0-9_.-]/_}" \
    ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd /ue/UnrealTournament/UnrealTournament.uproject \
    -run=ResavePackages -buildlighting -buildreflectioncaptures -AllowCommandletRendering -RenderOffscreen \
    -Quality="$QUALITY" "$BAKE_MAP_ARG" -Messaging -UDPMESSAGING_TRANSPORT_UNICAST=127.0.0.1:16665 \
    -unattended -onethread -stdout -NoLogTimes -filemapcachesize=0 $RHI_ARGS $MAPPORT_DDC_ARGS $MAPPORT_COLLISION_ARGS > "$W/${MAP}_lightmass.log" 2>&1
  }
  # bake_retry_cap <wanted g> <cap g> <available MB>: the wanted cap, or less when the host has less besides the 6000 MB of the others; a cap that is not bigger than
  # the first one = no second try.  (2026-12-31: 25722 MB available, 24g wanted, and the map was given up although 19g could have run.)
  bake_retry_cap() { local g=$1 fit=$(( ($3 - 6000) / 1024 )); [ "$g" -le "$fit" ] || g=$fit; [ "$g" -gt "$2" ] || g=$2; echo "$g"; }
  BAKE_CAP="${MAPPORT_BAKE_MEM:-$MAPPORT_MEM}"
  bake_run "$BAKE_CAP"
  rc=$?
  # Lightmass killed by the memory cap (the container's kernel OOM kill takes the Lightmass child, the editor lives on): "Expected N tasks, only M were reported" or rc=137.
  # One more try at 1.5 times the cap (at most MAPPORT_BAKE_RETRY_MAX, 24 GB) when the host has that much available besides the 6 GB the others need (FR-Forever-Beta003 at 12 GB).
  if { [ $rc -eq 137 ] || grep -aqE "Expected [0-9]+ tasks, only [0-9]+ were reported|Lightmass.*(Killed|out of memory)" "$W/${MAP}_lightmass.log" 2>/dev/null; } && [ ! -s "$W/${MAP}_bakestall.txt" ]; then
    _g=$(( ${BAKE_CAP%g} * 3 / 2 )) 2>/dev/null || _g=0; _max="${MAPPORT_BAKE_RETRY_MAX:-24}"; _max="${_max%g}"; [ "$_g" -le "$_max" ] || _g="$_max"; _av=$(awk '/MemAvailable/{print int($2/1024)}' "${MAPPORT_MEMINFO:-/proc/meminfo}")
    _g=$(bake_retry_cap "$_g" "${BAKE_CAP%g}" "${_av:-0}")
    if [ "$_g" -gt "${BAKE_CAP%g}" ]; then
      say "  LIGHTING lost Lightmass tasks at ${BAKE_CAP} (memory cap): one more try at ${_g}g ($_av MB available)"
      cp "$W/${MAP}_lightmass.log" "$W/${MAP}_lightmass.oom.log" 2>/dev/null || true; rm -f "$BUILT"
      bake_run "${_g}g"; rc=$?
    else say "  LIGHTING lost Lightmass tasks at ${BAKE_CAP} (memory cap); no second try: no bigger cap fits, $_av MB available"; fi
  fi
  bake_unlock
  [ -n "$WD" ] && { kill "$WD" 2>/dev/null; wait "$WD" 2>/dev/null; }
  # the commandlet must have resaved THIS map and no other one
  other=$(grep -aoE "Resaving package \[[^]]*" "$W/${MAP}_lightmass.log" | sed 's/.*\[//' | grep -vF "/RecoveredMaps/$MAP.umap" | head -1)
  [ -n "$other" ] && say "  BAKE-CHECK FAIL the bake resaved another package: $other (restore it from a clean copy)"
  [ -s "$W/${MAP}_bakestall.txt" ] && say "  BAKE-CHECK FAIL bake stopped by the watchdog: $(head -1 "$W/${MAP}_bakestall.txt")"
  : 
  lm=$(grep -aE "Lightmass on .*total" "$W/${MAP}_lightmass.log" | tail -1 | cut -c1-200)
  # A map that already had built data elsewhere (an upgraded source map whose
  # registry lives at /Game/<mount>/<Map>_BuiltData) is rebuilt THERE, not next
  # to the map: accept the freshest <Map>_BuiltData anywhere in the content tree.
  if [ ! -f "$BUILT" ] || [ "$(stat -c %Y "$BUILT")" -lt "$t0" ]; then
    alt=$(find "$MAPPORT_CONTENT" -maxdepth 4 -name "${MAP}_BuiltData.uasset" -newermt "@$t0" 2>/dev/null | head -1)
    [ -n "$alt" ] && { BUILT="$alt"; say "  built data written at ${alt#$MAPPORT_CONTENT/} (the map's existing registry path)"; }
  fi
  if [ -f "$BUILT" ] && [ "$(stat -c %Y "$BUILT")" -ge "$t0" ] && [ -n "$lm" ]; then
    say "  LIGHTING OK rc=$rc secs=$(( $(date +%s)-t0 )) builtdata=$(du -h "$BUILT" | cut -f1)"
    rm -f "$NEEDSBAKE"
    say "  $lm"
    say "  $(grep -aoE "Scene radius [0-9.]+, Importance bounds radius [0-9.]+" "$W/${MAP}_lightmass.log" | tail -1)"
    say "  UV-WARNINGS wrapping=$(grep -ac "wrapping UVs" "$W/${MAP}_lightmass.log") overlapping=$(grep -ac "overlapping UVs" "$W/${MAP}_lightmass.log")"
    if [ -f "$SC/uvwarn_check.py" ] && python3 "$SC/uvwarn_check.py" counts "$W/${MAP}_lightmass.log" "$UVW" >/dev/null 2>&1; then
      if [ -f "$UVW.prev" ]; then
        # a mesh that gained more than a few warnings, or a total up by more than 10 %: "BAKE-CHECK FAIL UV-REGRESSION
        # ... <mesh> +n", which goes into claims/<Map>/buildwarn like every BAKE-CHECK FAIL (the map is held as pending)
        uvr="$(python3 "$SC/uvwarn_check.py" compare "$UVW.prev" "$UVW" 2>&1)"; uvrc=$?
        case $uvrc in 0) say "  $uvr"; cp "$UVW" "$UVW.prev";; 3) say "  $uvr";; *) say "  UV-REGRESSION check did not run (uvwarn_check.py rc=$uvrc)";; esac
      else
        cp "$UVW" "$UVW.prev"; say "  UV-REGRESSION none: first bake of this map with the check (reference written)"
      fi
    fi
    if grep -aqE "Importance bounds radius 0\.0\b" "$W/${MAP}_lightmass.log" && ! grep -aq "No importance volume found" "$W/${MAP}_lightmass.log"; then
      # Lightmass zeroes the radius when the volume's sphere is larger than the scene's (harmless: everything is inside
      # the volume, as the author made it) or when its centre lies outside the scene (a misplaced volume: a finding)
      sr=$(grep -aoE "Scene radius [0-9.]+" "$W/${MAP}_lightmass.log" | tail -1 | awk '{print $NF}')
      lr=$(grep -a '^LIV-BOUNDS radius=' "$W/${MAP}_rebakeprep.txt" 2>/dev/null | tail -1 | sed 's/.*radius=\([0-9.]*\).*/\1/')
      if [ -n "$lr" ] && [ -n "$sr" ] && awk "BEGIN{exit !($lr >= $sr)}"; then say "  importance volume (radius $lr) encloses the scene (radius $sr): Lightmass treats the whole scene as important"
      else say "  BAKE-CHECK FAIL importance volume is disabled by Lightmass (radius 0.0; volume radius ${lr:-unknown}, scene radius ${sr:-unknown}): its centre is outside the scene or it has no bounds"; fi
    fi
    grep -aq "No importance volume found" "$W/${MAP}_lightmass.log" && say "  BAKE-CHECK FAIL no importance volume reached Lightmass (indirect light is spread over the whole scene)"
    echo "lighting=baked quality=$QUALITY" > "$W/${MAP}_lightstatus.txt"
  else
    say "  LIGHTING FAILED rc=$rc (no fresh ${MAP}_BuiltData / no Lightmass summary) -- see $W/${MAP}_lightmass.log"
    grep -aE "Fatal|Error: .*[Ll]ightmass|Failed to|Out of memory|Killed" "$W/${MAP}_lightmass.log" | tail -5 | cut -c1-240 | tee -a "$ST"
    echo "lighting=FAILED" > "$W/${MAP}_lightstatus.txt"
    rc_all=10
    # no fresh light: nothing after it may be built, or a pak with stale light looks finished (FR-Forever-Beta003: Lightmass OOM-killed, 6 minutes of nav, cook and pak for nothing)
    for _st in nav closure cook pak; do STEPS="${STEPS//,$_st,/,}"; done
    say "  LIGHTING FAILED: nav, closure, cook and pak are skipped (no pak without fresh light)"
    grep -aq "Out of memory\|Expected [0-9]* tasks" "$W/${MAP}_lightmass.log" && say "  (Lightmass lost tasks: look for a memory-cgroup kill; rerun the bake alone with MAPPORT_BAKE_MEM raised and no other editor on the host)"
  fi
fi

if has bake && [ -f "$SC/bsp_collision_probe.py" ]; then
  # guard for maps with real BSP: every BSP component must still have its own collision after the lighting build
  MAPPORT_STATUS=$W/${MAP}_bspprobe.txt ed "$SC/bsp_collision_probe.py" "$W/${MAP}_bspprobe.log"
  bp=$(grep -a '^BSP-PROBE' "$W/${MAP}_bspprobe.txt" 2>/dev/null | tail -1)
  case "$bp" in "BSP-PROBE NA"*|"") ;; "BSP-PROBE OK"*) say "  $bp";; *) say "  $bp"; say "  BAKE-CHECK FAIL BSP collision lost ($bp)";; esac
fi

# NAV.  The nav build must be the LAST thing that saves the map: a map whose nav build was followed by another editor save
# shipped UT's path nodes WITHOUT the Recast tiles they point into (FR-andAction: .umap 248 KB smaller, every bot "Lost,
# wander randomly..." for the whole match, 0 captures; nav rebuilt last -> 3 captures in 270 s).  So the build runs
# whenever this run saved the map (lights / volumes / prep / bake), whatever the step list or MAPPORT_REBAKE_NAV say, and
# before a closure/cook the saved map is PROBED (nav_probe.py, read-only: player starts and objectives projected onto the
# nav mesh); a probe that fails gets one nav build and a second probe.  "NAV-CHECK FAIL ..." holds the map
# (claims/<Map>/acceptnav accepts a deliberately bot-less one).  MAPPORT_NAV_PROBE=0 switches the probe off.
nav_build() {
  say "=== [4/7] NAV: ticking-editor nav build ($1)"
  # complex-only meshes need allow_cpu_access or Recast sees no floor on them (SteakIsland 2 -> 13 of 13 starts on the nav mesh);
  # the meshes are separate assets: the level and its built lighting are not touched
  if [ -f "$SC/cas_flags.py" ]; then
    rm -f "$W/${MAP}_casflags.txt"; MAPPORT_CASFLAGS=fix MAPPORT_STATUS=$W/${MAP}_casflags.txt ed "$SC/cas_flags.py" "$W/${MAP}_casflags.log"
    say "  $(grep -a '^CAS-FLAGS-CHECK' "$W/${MAP}_casflags.txt" 2>/dev/null | tail -1 || true)"
  fi
  # a floor wound as a ceiling lets a pawn through (winding_check.py; FR-CWLv9d tower ring): the converter-owned mesh gets a reversed copy of exactly the connected
  # ceiling-wound region under the author's reach points (winding_fix.py), before the nav build sees the mesh.  MAPPORT_WINDING_FIX=0 switches it off (report only: =report).
  if [ "${MAPPORT_WINDING_FIX:-1}" != 0 ] && [ -f "$SC/winding_fix.py" ] && [ -s "${MAPPORT_JSON:-}" ] && python3 "$SC/winding_check.py" "$MAPPORT_JSON" "$W/${MAP}_windpts.json" >/dev/null 2>&1; then
    rm -f "$W/${MAP}_windfix.txt"
    MAPPORT_WINDING_FIX=$([ "${MAPPORT_WINDING_FIX:-1}" = report ] && echo 0 || echo 1) MAPPORT_WINDING_POINTS=$W/${MAP}_windpts.json MAPPORT_STATUS=$W/${MAP}_windfix.txt ed "$SC/winding_fix.py" "$W/${MAP}_windfix.log"
    say "  $(grep -a '^WINDING-FIX' "$W/${MAP}_windfix.txt" 2>/dev/null | tail -2 | cut -c1-300 | tr '\n' ' ' || true)"
  fi
  # UT adds its jump links one path node per editor tick: no background throttle (2-3 ticks/s) and no automatic second build (see nav_editor_build.py)
  MAPPORT_EDITOR_ARGS="${MAPPORT_EDITOR_ARGS:-} -ini:EditorSettings:[/Script/UnrealEd.EditorPerformanceSettings]:bThrottleCPUWhenNotForeground=False -ini:EditorPerProjectUserSettings:[/Script/UnrealEd.LevelEditorMiscSettings]:bNavigationAutoUpdate=False" \
  MAPPORT_NAV_MEM="${MAPPORT_NAV_MEM:-$(navmem_from_landscape "$W/${MAP}_land.txt")}" MAPPORT_MAINLOOP_TIMEOUT="${MAPPORT_NAV_TIMEOUT:-3600}" MAPPORT_DOCKER_NAME=ut4-rebake-loop bash "$SC/run_editor_mainloop.sh" "$SC/nav_editor_build.py" "$W/${MAP}_naved.log" "$W/${MAP}_naved.txt" >/dev/null
  # NAV-BOUNDS-CHECK FAIL (nav_bounds_guard.py, before the wait): the level carries the arena box although the source has its own NavMeshBoundsVolumes
  # (a repair keeps the box of the first build).  The bounds are refreshed with build_navmesh.py, then the graph is built, once.
  NBC=$(grep -a "^NAV-BOUNDS-CHECK" "$W/${MAP}_naved.txt" | tail -1)
  case "$NBC" in
    "NAV-BOUNDS-CHECK FAIL"*) if [ "${NAV_BOUNDS_REFRESHED:-0}" = 0 ] && [ -f "$SC/build_navmesh.py" ]; then
        NAV_BOUNDS_REFRESHED=1; say "  $NBC"; say "  refreshing the nav bounds (build_navmesh.py), then the graph again"
        MAPPORT_STATUS=$W/${MAP}_navbounds.txt ed "$SC/build_navmesh.py" "$W/${MAP}_navbounds.log"
        leg_done navbounds "nav bounds refresh"
        nav_build "bounds refreshed"; return
      else say "  $NBC"; fi;;
    "NAV-BOUNDS-CHECK OK"*) [ "${NAV_BOUNDS_REFRESHED:-0}" = 0 ] || say "  ${NBC/CHECK OK/CHECK OK (refreshed)}";;
  esac
  # NAV-FAIL = the graph was not finished, so nothing was saved
  NAVF=$(grep -a "^NAV-FAIL" "$W/${MAP}_naved.txt" | tail -1); [ -z "$NAVF" ] || say "  $NAVF"
  # the collision of the level was not ready (private collision buckets, collision_ready.py): nothing was built; the job is TROUBLE (a nav graph of a floor without geometry is wrong without an error)
  case "$NAVF" in *"collision not ready"*) type notrun_add >/dev/null 2>&1 && notrun_add nav "NAV-FAIL collision not ready: bodies without geometry after the wait"; say "  TROUBLE nav: $NAVF";; esac
  grep -a "^COLLISION-READY" "$W/${MAP}_naved.txt" 2>/dev/null | tail -1 | sed 's/^/  /' | while IFS= read -r _l; do say "$_l"; done
  # the nav editor was killed by the memory cap twice: nothing is known about the graph.  Said so, and not built a third and fourth time at the same cap
  NAVMEM=$(grep -a "^NOT-CHECKED memory" "$W/${MAP}_naved.txt" 2>/dev/null | tail -1)
  if [ -n "$NAVMEM" ]; then
    echo nav_incomplete > "$W/${MAP}_navstatus.txt"; NAV_BUILT=1
    say "  NAV NOT CHECKED: $NAVMEM (bots cannot path until it runs with more memory; this is not 'no path nodes')"
    say "  saved map: nav links NA not checked: memory"; return 0
  fi
  if [ -z "$NAVF" ] && grep -q "done - quitting" "$W/${MAP}_naved.txt"; then echo nav_complete > "$W/${MAP}_navstatus.txt"; say "  NAV OK";
  else echo nav_incomplete > "$W/${MAP}_navstatus.txt"; say "  NAV INCOMPLETE (bots cannot path; map still playable)"; fi
  NAV_BUILT=1
  # the new graph against the author's (PathNodes of the map source's nav.json.gz): outside 0.5 .. 2.0 is a WARN with both numbers, never a FAIL on its own
  if [ -z "$NAVF" ] && [ -f "$SC/nav_bounds_guard.py" ]; then
    NNOD=$(grep -a "NAV-SPECS before save" "$W/${MAP}_naved.txt" | tail -1 | grep -ao "UTPathNode=[0-9]*" | cut -d= -f2)
    say "  $(python3 "$SC/nav_bounds_guard.py" nodes "${NNOD:-0}" "$MAPPORT_DATA/mapsrc-out/$MAP/bundle/level/nav.json.gz" | tail -1)"
  fi
  # the saved graph must hold the team door / jump pad / lift links (nav_links_check.py); lost ones come back with a new build, at most twice
  [ -f "$SC/nav_links_check.py" ] || return 0
  NAVL=$(python3 "$SC/nav_links_check.py" "$MAPPORT_CONTENT/RecoveredMaps/$MAP.umap" | tail -1)
  [ -z "$NAVF" ] || NAVL="NAV-LINKS-CHECK FAIL $NAVF"
  say "  saved map: ${NAVL/NAV-LINKS-CHECK/nav links}"
  case "$NAVL" in "NAV-LINKS-CHECK FAIL"*) NAV_TRY=$(( ${NAV_TRY:-0} + 1 )); if [ $NAV_TRY -le 2 ]; then nav_build "links lost, build $((NAV_TRY+1)) of 3"; fi;; esac
}
nav_probe() {
  local py="${MAPPORT_NAV_PROBE_PY:-$SC/nav_probe.py}"
  [ -f "$py" ] || { NAVP="NAV-CHECK NA nav_probe.py not installed"; return; }
  : > "$W/${MAP}_navprobe.txt"; MAPPORT_STATUS=$W/${MAP}_navprobe.txt ed "$py" "$W/${MAP}_navprobe.log"
  NAVP=$(grep -a '^NAV-CHECK' "$W/${MAP}_navprobe.txt" 2>/dev/null | tail -1); NAVP=${NAVP:-NAV-CHECK FAIL the probe wrote no verdict}
}
NAV_BUILT=0; NAV_WHY=""
if has lights || has volumes || has prep || has bake || has bpactors || has bplights || [ "${FAITHFUL_RAN:-0}" = 1 ]; then NAV_WHY="this run saved the map"
elif has nav && [ "${MAPPORT_REBAKE_NAV:-0}" = "1" ]; then NAV_WHY="MAPPORT_REBAKE_NAV=1"
elif has nav && ! grep -q "nav_complete" "$W/${MAP}_navstatus.txt" 2>/dev/null; then NAV_WHY="no complete nav build on record"; fi
if [ -n "$NAV_WHY" ]; then nav_build "$NAV_WHY"; elif has nav; then say "=== [4/7] NAV: nav_complete on record and no map save in this run -- kept"; fi
if { has closure || has cook; } && [ "${MAPPORT_NAV_PROBE:-1}" = 1 ]; then
  nav_probe
  case "$NAVP" in "NAV-CHECK FAIL"*) if [ $NAV_BUILT = 0 ]; then say "  $NAVP"; nav_build "the saved map has no usable nav tiles"; nav_probe; fi;; esac
  # starts / bases off the mesh on a complex-only floor: ONE more build with thin proxy slabs under them (nav_proxy.py), removed before the save
  NAVOFF=$(grep -a '^NAV-OFF ' "$W/${MAP}_navprobe.txt" 2>/dev/null | tail -1 | cut -c9-)
  if [ -n "$NAVOFF" ] && [ "${MAPPORT_NAV_PROXY:-1}" = 1 ] && [ -f "$SC/nav_proxy.py" ]; then
    say "  $NAVP"; say "  points off the mesh: trying nav proxies (nav_proxy.py) in one more build"
    MAPPORT_NAV_PROXY_POINTS="$NAVOFF" nav_build "nav proxies under the starts off the mesh"
    grep -a '^NAV-PROXY' "$W/${MAP}_naved.txt" 2>/dev/null | while IFS= read -r l; do say "  $l"; done
    nav_probe; say "  after the proxies: $NAVP"
  fi
  say "  $NAVP"
  NAVW=$(grep -a '^NAV-WARN' "$W/${MAP}_navprobe.txt" 2>/dev/null | tail -1); [ -z "$NAVW" ] || say "  $NAVW"          # some (not all) player starts off the mesh: a warning, never a hold
fi

# FLOOR (floor_check.py, read-only, on the saved map as it will be cooked): the pawn's capsule swept down on simple
# collision from every PlayerStart, objective, pickup base and from the reachable nav surface, kill volumes resolved by
# Priority.  "FLOOR-CHECK FAIL ..." holds the map (buildwarn_lines.sh); all points in <Map>_floorcheck.tsv.
# MAPPORT_FLOOR_CHECK=0 switches it off; MAPPORT_FLOOR_CHECK_PY runs a copy from an agent dir (proofs).
if { has closure || has cook; } && [ "${MAPPORT_FLOOR_CHECK:-1}" = 1 ]; then
  FLOOR_PY="${MAPPORT_FLOOR_CHECK_PY:-$SC/floor_check.py}"
  if [ -f "$FLOOR_PY" ]; then
    : > "$W/${MAP}_floorcheck.txt"
    MAPPORT_STATUS=$W/${MAP}_floorcheck.txt MAPPORT_FLOOR_TSV=$W/${MAP}_floorcheck.tsv ed "$FLOOR_PY" "$W/${MAP}_floorcheck.log"
    FLOORP=$(grep -a '^FLOOR-CHECK' "$W/${MAP}_floorcheck.txt" 2>/dev/null | tail -1 | cut -c1-300)
    say "  ${FLOORP:-FLOOR-CHECK FAIL the check wrote no verdict (see $W/${MAP}_floorcheck.log)}"
  else say "  FLOOR-CHECK NA floor_check.py not installed"; fi
fi

# WINDING (winding_qa.py, read-only): an author point (reach point) that stands on a floor of a placed complex-as-simple mesh that is wound as a ceiling: the game's
# one-sided trimesh lets a pawn fall through it (FR-CWLv9d / FR-CanyonWIP4 tower ring, 2026-12-26).  Logs only ("WINDING-CHECK INFO ..."): MAPPORT_WINDING_HOLD=1 makes it "WINDING-CHECK FAIL" (holds the map, buildwarn_lines.sh).
# MAPPORT_WINDING_CHECK=0 switches it off.
if { has closure || has cook; } && [ "${MAPPORT_WINDING_CHECK:-1}" = 1 ] && [ -f "$SC/winding_qa.py" ] && [ -s "$MAPPORT_JSON" ]; then
  if python3 "$SC/winding_check.py" "$MAPPORT_JSON" "$W/${MAP}_windpts.json" >/dev/null 2>&1; then
    : > "$W/${MAP}_winding.txt"
    MAPPORT_WINDING_POINTS=$W/${MAP}_windpts.json MAPPORT_STATUS=$W/${MAP}_winding.txt ed "$SC/winding_qa.py" "$W/${MAP}_winding.log"
    WNDP=$(grep -a '^WINDING-CHECK' "$W/${MAP}_winding.txt" 2>/dev/null | tail -1 | cut -c1-400)
    say "  ${WNDP:-WINDING-CHECK FAIL the check wrote no verdict (see $W/${MAP}_winding.log)}"
  else say "  WINDING-CHECK NA no author points"; fi
fi

# OBJECTIVES.  By game type (blitz_objectives.py `type`: MAPPORT_GAMETYPE when set, else the map-name prefix):
# Flag Run - the saved map must hold exactly the source's flag spawner and delivery point, at the source transform (24
#   maps were built with a second pair at another map's coordinates, or a spawner there only).  Read-only run of the
#   objective leg (MAPPORT_OBJECTIVES_CHECK=1: nothing is changed or saved) on a map whose dump has Blitz objectives:
#   "OBJECTIVE-CHECK OK spawner=1 delivery=1 from=source" / "OBJECTIVE-CHECK FAIL ..." (holds the map; the repair is the
#   leg itself, fix_blitz_bases.py, then nav, closure, cook, pak).  Only with a leg that knows the check mode (an older
#   one would rewrite the map).
# CTF - objective_check.py (read-only): exactly one red and one blue flag base by class, each on the nav mesh:
#   "OBJECTIVE-CHECK OK red=1 blue=1 on_nav=2/2" / "OBJECTIVE-CHECK FAIL ...".
# any other type - "OBJECTIVE-CHECK N/A (not Flag Run)", no editor run.
# MAPPORT_OBJECTIVE_CHECK=0 switches it off.
if { has closure || has cook; } && [ "${MAPPORT_OBJECTIVE_CHECK:-1}" = 1 ] && [ -f "$SC/blitz_objectives.py" ]; then
  OBJT=$(python3 "$SC/blitz_objectives.py" type "$MAP" "${MAPPORT_GAMETYPE:-}" 2>/dev/null); OBJC=""
  [ -n "$OBJT" ] || case "$MAP" in FR-*) OBJT=FR;; CTF-*) OBJT=CTF;; *) OBJT=OTHER;; esac      # a blitz_objectives.py without `type`
  case "$OBJT" in
    FR) if grep -q MAPPORT_OBJECTIVES_CHECK "$SC/fix_blitz_bases.py" 2>/dev/null && grep -q -m1 "BlitzFlagSpawner\|BlitzDeliveryPoint" "$MAPPORT_JSON" 2>/dev/null; then
          : > "$W/${MAP}_objcheck.txt"; MAPPORT_OBJECTIVES_CHECK=1 MAPPORT_STATUS=$W/${MAP}_objcheck.txt ed "$SC/fix_blitz_bases.py" "$W/${MAP}_objcheck.log"
          OBJC=$(grep -a '^OBJECTIVE-CHECK' "$W/${MAP}_objcheck.txt" 2>/dev/null | tail -1); OBJC=${OBJC:-OBJECTIVE-CHECK FAIL the check wrote no verdict}
        fi;;
    CTF) if [ -f "$SC/objective_check.py" ]; then
          : > "$W/${MAP}_objcheck.txt"; MAPPORT_STATUS=$W/${MAP}_objcheck.txt ed "$SC/objective_check.py" "$W/${MAP}_objcheck.log"
          OBJC=$(grep -a '^OBJECTIVE-CHECK' "$W/${MAP}_objcheck.txt" 2>/dev/null | tail -1); OBJC=${OBJC:-OBJECTIVE-CHECK FAIL the check wrote no verdict}
        fi;;
    OTHER) OBJC="OBJECTIVE-CHECK N/A (not Flag Run)";;
  esac
  [ -n "$OBJC" ] && say "  $OBJC"
fi

if has closure; then
  say "=== [5/7] dependency closure of the baked map"
  MAPPORT_CLOSURE_OUT=$W/${MAP}-closure.txt MAPPORT_STATUS=$W/${MAP}_closure.txt ed "$SC/deps_closure.py" "$W/${MAP}_closure.log"
  [ -s "$W/${MAP}-closure.txt" ] || { say "FATAL: no closure list"; exit 6; }
  # the lighting build's BuiltData package is a sibling the closure walk may not name
  [ -f "$MAPPORT_CONTENT/RecoveredMaps/${MAP}_BuiltData.uasset" ] && ! grep -qx "$PKG"_BuiltData "$W/${MAP}-closure.txt" && echo "${PKG}_BuiltData" >> "$W/${MAP}-closure.txt"
  say "  closure packages: $(wc -l < $W/${MAP}-closure.txt)"
fi

# VOLUME-SET-CHECK: the level's KillZ / pain / water volumes are exactly the author's, after the last step that saves, before the cook (read-only editor start).
# FAIL holds the map.  MAPPORT_VOLSET_CHECK=0 turns it off.
if has cook && [ "${MAPPORT_VOLSET_CHECK:-1}" = 1 ] && [ -f "$SC/volume_set_check.py" ] && [ -s "$MAPPORT_JSON" ]; then
  rm -f "$W/${MAP}_volset.txt"
  MAPPORT_VOLREC_STATUS=$W/${MAP}_volrec.txt MAPPORT_STATUS=$W/${MAP}_volset.txt ed "$SC/volume_set_check.py" "$W/${MAP}_volset.log"
  # the saved level's volumes (class, place, gameplay properties) for the census credit (volume_credit.py); read-only
  if [ -f "$SC/volume_record.py" ]; then MAPPORT_STATUS=$W/${MAP}_volrecord.txt ed "$SC/volume_record.py" "$W/${MAP}_volrecord.log"; say "  $(grep -a '^VOLUME-RECORD' "$W/${MAP}_volrecord.txt" 2>/dev/null | tail -1 | cut -c1-200)"; fi
  VS="$(grep -a '^VOLUME-SET-CHECK' "$W/${MAP}_volset.txt" 2>/dev/null | tail -1 | cut -c1-500)"
  say "  ${VS:-VOLUME-SET-CHECK FAIL the check wrote no verdict (see ${MAP}_volset.log)}"
fi
# DOOR-SET-CHECK: every door of the author's level is in ours with the same function, team and lock state (door_set_plan.py; the doors in door_unlock.tsv are judged as decided).
# A door that is missing or only a plain Actor holds the map (FR-CYA 2026-12-26: no door at all; the Blueprint leg had never run).  Read-only editor start.  MAPPORT_DOORSET_CHECK=0 = off.
if has cook && [ "${MAPPORT_DOORSET_CHECK:-1}" = 1 ] && [ -f "$SC/door_set_check.py" ] && [ -s "$MAPPORT_JSON" ]; then
  rm -f "$W/${MAP}_doorset.txt"
  [ -f "$SC/door_unlock.tsv" ] || { say "  LIST-MISSING door_unlock.tsv is not in the script folder"; notrun_add door_unlock_list "LIST-MISSING door_unlock.tsv is not in the script folder"; }
  MAPPORT_DOORLIST="$SC/door_unlock.tsv" MAPPORT_STATUS=$W/${MAP}_doorset.txt ed "$SC/door_set_check.py" "$W/${MAP}_doorset.log"
  DS="$(grep -a '^DOOR-SET-CHECK' "$W/${MAP}_doorset.txt" 2>/dev/null | tail -1 | cut -c1-600)"
  say "  ${DS:-DOOR-SET-CHECK FAIL the check wrote no verdict (see ${MAP}_doorset.log)}"
fi
# CASE-FOLD-CHECK: two folders of the Content tree that differ only in case (Maps/P4V + Maps/p4v) hide each other from the cook: packages under the older one
# "do not exist" (FR-Emberstorm, RiverCity, Garden, Hill 2026-12-26).  Refuse before the cook, naming both spellings.  MAPPORT_CASE_FOLD_CHECK=0 = off.
if has cook && [ "${MAPPORT_CASE_FOLD_CHECK:-1}" = 1 ] && [ -f "$SC/case_fold.py" ]; then
  CF=$(python3 "$SC/case_fold.py" "$MAPPORT_CONTENT" "$W/${MAP}-closure.txt" 2>&1 | tail -1);
  say "  $CF"
  case "$CF" in "CASE-FOLD-CHECK FAIL"*) say "REBAKE INCOMPLETE rc=15: $MAP"; exit 15;; esac
fi

for PLAT in ${PLATFORMS//,/ }; do
  COOKDIR="$COOKROOT/$PLAT"
  if has cook; then
    say "=== [6/7] COOK $PLAT (-noiostore, private output dir)"
    t0=$(date +%s)
    rm -rf "$COOKDIR"; mkdir -p "$COOKDIR"
    # MAPPORT_COOK_GPU=none (default: unset = as before): the cook container does not get the render node even when the
    # bake does (hosts where the GPU is lent for the bake leg only; the cook needs no RHI)
    # -filemapcachesize=0: the Unix file layer's path cache ignores case, so beside Content/Textures a folder Content/textures
    # (another author's spelling, same tree) shadows it and the cook leaves out files that are there (FR-LavaGiant, FR-Morbias_Gothic)
    # the cook splits -Map= / -Package= at "+": such a name goes in through a list file (one package per line)
    COOK_MAP_ARG="-Map=$PKG"
    case "$MAP" in *+*) echo "$PKG" > "$W/${MAP}_cookmap.lst"; COOK_MAP_ARG="-PackageListFile=$W/${MAP}_cookmap.lst";; esac
    COOK_GPU_ARGS="$GPU_ARGS"; [ "${MAPPORT_COOK_GPU:-}" = none ] && COOK_GPU_ARGS=""
    cook_run() {
      # no navigation collision record of an earlier step reaches the cook (mapport_env.sh ddc_private_fresh)
      type ddc_private_fresh >/dev/null 2>&1 && ddc_private_fresh LegacyNavCollision
      MAPPORT_DOCKER_ARGS="$COOK_GPU_ARGS" MAPPORT_NOTRUN_STEP=cook mapport_docker "ut4-rebake-${MAP//[^A-Za-z0-9_.-]/_}" \
        ./UnrealTournament/Binaries/Linux/UnrealTournamentEditor-Cmd /ue/UnrealTournament/UnrealTournament.uproject \
        -run=Cook "$COOK_MAP_ARG" -TargetPlatform="$PLAT" -unversioned -noiostore -OutputDir="$COOKDIR" \
        -IgnoreCookErrors -unattended -stdout -NoLogTimes -filemapcachesize=0 \
        "-ini:Engine:[CookSettings]:MemoryMaxUsedPhysical=${MAPPORT_COOK_MAXMB:-4500}" \
        "-ini:Engine:[CookSettings]:MemoryMinFreePhysical=${MAPPORT_COOK_MINFREEMB:-1800}" \
        "-ini:Engine:[CookSettings]:CookProcessCount=1" $MAPPORT_DDC_ARGS $MAPPORT_COLLISION_ARGS \
        > "$W/${MAP}_cook_$PLAT.log" 2>&1
    }
    cook_run; rc=$?
    # a map with many textures the shared cache does not have yet needs more than a small step cap (FR-LostMemories: 8,828 packages, killed at 8 GB): once
    # more with the light bake's cap, under the host's bake lock, so only one container of that size runs at a time.  The textures done so far are cached.
    if [ $rc -eq 137 ] && [ -n "${MAPPORT_BAKE_MEM:-}" ] && [ "$MAPPORT_BAKE_MEM" != "$MAPPORT_MEM" ]; then
      say "  COOK $PLAT killed at $MAPPORT_MEM: again with $MAPPORT_BAKE_MEM (one at a time on this host)"
      cp "$W/${MAP}_cook_$PLAT.log" "$W/${MAP}_cook_$PLAT.killed.log"; rm -rf "$COOKDIR"; mkdir -p "$COOKDIR"
      bake_lock
      MAPPORT_MEM="$MAPPORT_BAKE_MEM" cook_run; rc=$?
      bake_unlock
    fi
    CU=$(find "$COOKDIR" -name "$MAP.umap" | head -1)
    # COOK-MISSING-GUARD: a package the cook called missing although its file is in stock content or the hand-off = no pak, TROUBLE naming file and asker; a missing or old log = TROUBLE too
    # (cook_missing_guard.py; judges the log of THIS cook: t0 is set before it).  Missing in both copies / preview pictures: one line each in ${MAP}_cook_missing_$PLAT.txt, no stop.
    if [ -f "$SC/cook_missing_guard.py" ] && [ "${MAPPORT_COOK_MISSING_GUARD:-1}" != 0 ]; then
      CMG=$(python3 "$SC/cook_missing_guard.py" "$W/${MAP}_cook_$PLAT.log" --since "$t0" --stock "${MAPPORT_STOCK_CONTENT:-$MAPPORT_CONTENT}" --handoff "${MAPPORT_HANDOFF_ROOT:-/mnt/ut4-ddc/handoff}/$MAP/Content" \
            --map "$MAP" --platform "$PLAT" --record "$W/${MAP}_cook_missing_$PLAT.txt" 2>&1 | tail -1); say "  $CMG"
      case "$CMG" in "COOK-MISSING-GUARD OK"*) type notrun_clear >/dev/null 2>&1 && notrun_clear cook-missing;;
        *) type notrun_add >/dev/null 2>&1 && notrun_add cook-missing "${CMG:-COOK-MISSING-GUARD gave no line}"; say "  TROUBLE cook-missing: no $PLAT pak for $MAP"; rm -rf "$COOKDIR"; rc_all=11; continue;; esac
    fi
    say "  $(python3 "$SC/cook_missing.py" "$W/${MAP}_cook_$PLAT.log" "$MAPPORT_CONTENT" "$MAP" 2>&1 | tail -1)"
    # colour rule decided TWIN / REBASE but the cooked asset is still the old mask-as-colour stand-in (FR-Gardens01 rocks): warn only, a repair (mat_upgrade2.sh) rebuilds them
    if [ -f "$SC/mat_stale.py" ] && [ -n "$CU" ]; then say "  $(python3 "$SC/mat_stale.py" "$W/recovered-assets/$MAP/materials" "${CU%%/Content/*}/Content" 2>&1 | tail -1 | cut -c1-400)"; fi
    if [ -f "$SC/cook_material_check.py" ]; then python3 "$SC/cook_material_check.py" "$W/${MAP}_cook_$PLAT.log" "$MAPPORT_CONTENT" "$PKG" 2>&1 | head -14 | sed 's/^/  /' | tee -a "$ST"; fi    # materials without a shader map: grey in the client
    if [ -n "$CU" ] && [ $rc -ne 137 ] && [ $rc -ne 143 ] && grep -aq "LogCook: Display: Done\!\|Cook by the book total time\|LogCook: Display: Finishing up" "$W/${MAP}_cook_$PLAT.log"; then
      say "  COOK $PLAT OK rc=$rc secs=$(( $(date +%s)-t0 )) cooked=$(du -sh "$COOKDIR" | cut -f1) builtdata=$(ls "$(dirname "$CU")/${MAP}_BuiltData".* 2>/dev/null | wc -l) files"
      # Keep the map's FULL cooked closure (not just what today's base pak lacks):
      # the pak step can then be redone against another base-pak list without
      # recooking.  The rest of the cook output (the whole game, ~5 GB) goes.
      KEEP="$MAPPORT_RECOVERED/$MAP/cooked/$PLAT"; rm -rf "$KEEP"; mkdir -p "$KEEP"
      CROOT=${CU%/UnrealTournament/Content/*}
      python3 "$SC/closure_from_cooked.py" "$W/${MAP}-closure.txt" "$CROOT" | tee -a "$ST"
      # What is kept = closure minus MAPPORT_BASEPAK_FLOOR: a file list every future
      # base pak is expected to CONTAIN (default: today's base list; /dev/null keeps
      # the whole closure, ~2.4 GB per map per OS).  A repack against a base that
      # ships less than the floor needs a recook (the pak step says so).
      FLOOR="${MAPPORT_BASEPAK_FLOOR:-${MAPPORT_BASEPAK_LIST:-$W/basepak-mac.list}}"; [ -e "$FLOOR" ] || FLOOR=/dev/null
      python3 "$SC/mac_make_paklist.py" "$MAP" "$W/${MAP}-closure.txt" "$FLOOR" "$CROOT" "$W/${MAP}-keep-$PLAT.rsp" >/dev/null
      { [ "$FLOOR" = /dev/null ] && echo none || sha256sum "$FLOOR" | cut -d' ' -f1; } > "$KEEP.floor"
      for f in "$CROOT/UnrealTournament/Content/RecoveredMaps/${MAP}_BuiltData".*; do [ -e "$f" ] && echo "\"$f\" \"../../../${f#$CROOT/}\"" >> "$W/${MAP}-keep-$PLAT.rsp"; done
      python3 - "$W/${MAP}-keep-$PLAT.rsp" "$KEEP" <<'PY'
import sys, os, shutil, re
n = 0
for line in open(sys.argv[1]):
    m = re.match(r'"([^"]+)" "\.\./\.\./\.\./([^"]+)"', line)
    if not m or not os.path.isfile(m.group(1)): continue
    d = os.path.join(sys.argv[2], m.group(2)); os.makedirs(os.path.dirname(d), exist_ok=True)
    if not os.path.exists(d): shutil.copy2(m.group(1), d); os.chmod(d, os.stat(d).st_mode | 0o200); n += 1
print(n)
PY
      [ -f "$SC/nav_links_check.py" ] && say "  $(python3 "$SC/nav_links_check.py" "$CU" --cooked "--log=$W/${MAP}_naved.txt" | tail -1)"      # what the game loads; FAIL holds the map
      say "  kept cooked closure: $(find "$KEEP" -type f | wc -l) files $(du -sh "$KEEP" | cut -f1) -> $KEEP"
      [ "${MAPPORT_KEEP_COOKED:-0}" = "1" ] || rm -rf "$COOKDIR"
    else
      say "  COOK $PLAT FAILED rc=$rc (killed, unfinished, or no cooked $MAP.umap) -- see $W/${MAP}_cook_$PLAT.log"
      grep -aE "Unknown platform|Fatal|LogCook: Error" "$W/${MAP}_cook_$PLAT.log" | tail -4 | cut -c1-240 | tee -a "$ST"
      rc_all=11; continue
    fi
  fi
  if has pak; then
    say "=== [7/7] PAK $PLAT"
    ROOT="$MAPPORT_RECOVERED/$MAP/cooked/$PLAT"        # the kept full closure (see COOK)
    [ -d "$ROOT/UnrealTournament" ] || { say "  PAK $PLAT FAILED: no kept cooked closure at $ROOT (run the cook step)"; rc_all=12; continue; }
    # validator chops the pak name at its LAST dash.  Reconstructions from cooked
    # paks are "<Map>-Recovered"; maps built from the author's real source keep the
    # plain "<Map>" stem (MAPPORT_PAK_PLAIN=1) so they replace earlier releases.
    STEM="$MAP-Recovered"; [ "${MAPPORT_PAK_PLAIN:-0}" = 1 ] && STEM="$MAP"
    PAK="$OUT/$STEM-${PLAT}NoEditor.pak"
    RSP="$W/${MAP}-rebake-$PLAT.rsp"
    BASELIST="${MAPPORT_BASEPAK_LIST:-$W/basepak-mac.list}"
    [ -s "$BASELIST" ] || { say "  PAK $PLAT FAILED: base pak list $BASELIST missing/empty"; rc_all=12; continue; }
    BASESHA=$(sha256sum "$BASELIST" | cut -d' ' -f1)
    # the kept closure only covers bases that contain its floor list
    if [ -s "$ROOT.floor" ] && [ "$(cat "$ROOT.floor")" != none ] && [ "$(cat "$ROOT.floor")" != "$BASESHA" ]; then
      FL="${MAPPORT_BASEPAK_FLOOR:-}"
      if [ -z "$FL" ] || [ -n "$(comm -23 <(sort "$FL") <(sort "$BASELIST") | head -1)" ]; then
        say "  PAK $PLAT FAILED: kept closure was cut against another base list and this base does not contain it -- rerun the cook step"; rc_all=12; continue
      fi
    fi
    say "  PAK $PLAT base=$BASELIST files=$(wc -l < "$BASELIST") base_sha256=$BASESHA (must match the target client, see tools/basepak_list.sh)"
    python3 "$SC/mac_make_paklist.py" "$MAP" "$W/${MAP}-closure.txt" "$BASELIST" "$ROOT" "$RSP" | tee -a "$ST"
    for f in "$ROOT/UnrealTournament/Content/RecoveredMaps/${MAP}_BuiltData".*; do
      [ -e "$f" ] && ! grep -qF "\"$f\"" "$RSP" && echo "\"$f\" \"../../../${f#$ROOT/}\"" >> "$RSP"
    done
    # every installed map pak shares one path space: a shared collision copy without its source hash in the name (made by a converter before 30737cc, or left
    # in a level built by one) can be a different mesh under the same path in another map's pak.  A fresh build that carries one is held.
    UNHASHED=$(grep -oE 'RecoveredMaps/CollFix/[^".]+\.uasset' "$RSP" | grep -vE '_[0-9a-f]{8}([0-9a-f]{8})?(__[^/]+)?\.uasset$' | sed 's|.*/||; s|\.uasset$||' | sort -u | tr '\n' ' ')
    if [ -z "$UNHASHED" ]; then say "  SHARED-COPY-CHECK OK"
    elif [ "${RECONVERT_MODE:-}" = repair ]; then say "  SHARED-COPY INFO repair keeps old unhashed copies, needs a full rebuild: $(printf %s "$UNHASHED" | cut -c1-200)"
    else say "  SHARED-COPY-CHECK FAIL collision copies without a source hash in the name: $(printf %s "$UNHASHED" | cut -c1-200)"; fi
    printf '%s\r\n' "$NETVER" > "$W/$STEM-version.txt"
    echo "\"$W/$STEM-version.txt\" \"../../../UnrealTournament/$STEM-version.txt\"" >> "$RSP"
    # the new pak is written under another name and replaces $PAK only after the collision guard (collision_guard_swap.sh); a kill before that leaves the old pak in place
    NEWPAK="$OUT/$STEM-${PLAT}NoEditor.new.pak"
    rm -f "$NEWPAK"; for _o in "$OUT/$MAP-Recovered-${PLAT}NoEditor.pak" "$OUT/$MAP-${PLAT}NoEditor.pak"; do [ "$_o" = "$PAK" ] || rm -f "$_o"; done   # never leave the other stem behind
    MAPPORT_NOTRUN_STEP=pak mapport_docker "ut4-rebake-${MAP//[^A-Za-z0-9_.-]/_}" ./Engine/Binaries/Linux/UnrealPak "$NEWPAK" -create="$RSP" -compress -mountpoint=../../../ \
      > "$W/${MAP}_pak_$PLAT.log" 2>&1
    if [ -s "$NEWPAK" ] && grep -q "/$MAP.umap\"" "$RSP"; then
      say "  PAK $PLAT OK $(du -h "$NEWPAK" | cut -f1) entries=$(wc -l < "$RSP") md5=$(md5sum "$NEWPAK" | cut -d' ' -f1) -> $PAK (after the collision guard)"
      # collision guard (cc_check --guard through collision_guard_swap.sh): player collision must be what was written, no mesh with an empty or reduced nav part.
      # PASS and NOT-JUDGED put the new pak under the final name (NOT-JUDGED also writes <pak>.collision-not-judged: the build is finished, the release is held and release_map.py refuses it);
      # FAIL and a check that did not run keep the old pak and leave the new one aside (rc 14 / 16).  Side files below belong to the pak under the final name, so only a pass writes them.
      MAPPORT_LOSS_REPORT_ONLY=$(has bake && echo 1 || echo 0) bash "$SC/collision_guard_swap.sh" "$MAP" "$PLAT" "$NEWPAK" "$PAK" "$W/${MAP}_collguard_$PLAT.txt" | tee -a "$ST"; grc=${PIPESTATUS[0]}
      if [ $grc -eq 1 ]; then rc_all=14; elif [ $grc -ne 0 ] && [ $grc -ne 3 ]; then rc_all=16; fi
      if [ $grc -eq 0 ] || [ $grc -eq 3 ]; then
        # the level this pak was cooked from (level_sha.sh): beside the pak and in the status; stage_handoff.sh, ready_record.py and the Mac/Windows cooks compare against it
        if [ -f "$SC/level_sha.sh" ]; then
          . "$SC/level_sha.sh"; LV=$(level_sha256 "$MAPPORT_CONTENT/RecoveredMaps/$MAP.umap" "$MAPPORT_CONTENT/RecoveredMaps/${MAP}_BuiltData.uasset") \
            && { printf '%s\n' "$LV" > "$PAK.level_sha256"; say "  LEVEL-SHA256 $LV"; } || say "  LEVEL-SHA256 none (umap or BuiltData missing)"
        fi
      fi
    else
      say "  PAK $PLAT FAILED (no pak, or the map umap is not in the pak list) -- see $W/${MAP}_pak_$PLAT.log"; rm -f "$NEWPAK"; rc_all=13
    fi
  fi
done
rmdir "$COOKROOT" 2>/dev/null || true
cp "$UMAP" "$MAPPORT_RECOVERED/$MAP/$MAP.umap" 2>/dev/null
[ -f "$BUILT" ] && cp "$BUILT" "$MAPPORT_RECOVERED/$MAP/" 2>/dev/null
cp "$ST" "$MAPPORT_RECOVERED/$MAP/rebake-status.txt" 2>/dev/null
# LAST STEP: the Blitz gates on the finished level and pak (gates/gates_final.sh).  A gate FAIL does not fail this build (the pak stays held in release_map.py);
# a gate step that did not run is a step not run (notrun.py: TROUBLE "step not run: blitz-gates").  MAPPORT_FINAL_GATES=0 = off.
if has pak && [ $rc_all -eq 0 ] && [ "${MAPPORT_FINAL_GATES:-1}" = 1 ] && [ -f "$SC/gates/gates_final.sh" ]; then
  say "=== [8/8] Blitz gates on the finished level and pak"
  MAPPORT_WORKDIR="$W" MAPPORT_RECOVERED="$MAPPORT_RECOVERED" bash "$SC/gates/gates_final.sh" "$MAP" 2>&1 | tail -n 40 | tee -a "$ST"; grc=${PIPESTATUS[0]}
  if [ "$grc" = 0 ]; then notrun_clear blitz-gates; else notrun_add blitz-gates "the gate step did not run (rc $grc), see ${MAP}_blitzgates.log"; fi
fi
say "REBAKE $([ $rc_all -eq 0 ] && echo OK || echo "INCOMPLETE rc=$rc_all"): $MAP"
exit $rc_all
