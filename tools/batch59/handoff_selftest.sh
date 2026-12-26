#!/usr/bin/env bash
# handoff_selftest.sh <work dir> <clone>: one complete hand-off with the INSTALLED scripts, on a made-up map in a scratch folder (nothing live is read or written).
# install_legs.sh runs it after every install.  FR-Emberstorm 2026-12-26: stage_handoff.sh (runs from the clone) did not find level_sha.sh (installed in the work dir);
# every single file was fine, only the whole path failed, and every build after that install had no hand-off.
# Both ways it is called are tested: from a job's own copy of the scripts (job_scripts.sh) and from the clone.  Then the hand-off must pass handoff_fresh.sh.
set -u
W=$(readlink -f "$1"); C=$(readlink -f "$2"); T="$W/.handofftest.$$"; mkdir -p "$T"; trap 'rm -rf "$T"' EXIT; M=FR-HandoffSelftest
for f in "$W/job_scripts.sh" "$W/level_sha.sh" "$W/handoff_fresh.sh" "$W/handoff_fill_empty.sh" "$W/handoff_own_packages.py" "$C/stage_handoff.sh"; do [ -f "$f" ] || { echo "HANDOFF-SELFTEST FAIL $f is missing"; exit 1; }; done
mkdir -p "$T/w" "$T/c/RecoveredMaps" "$T/r/$M/paks" "$T/ue/Engine/Build" "$T/scripts"
echo '{"CompatibleChangelist": 1234, "MajorVersion": 5, "MinorVersion": 9}' > "$T/ue/Engine/Build/Build.version"
printf '/Game/RecoveredMaps/%s\n' "$M" > "$T/w/$M-closure.txt"; echo umap > "$T/c/RecoveredMaps/$M.umap"; echo light > "$T/c/RecoveredMaps/${M}_BuiltData.uasset"
: > "$T/r/$M/paks/$M-Recovered-LinuxNoEditor.pak"
_ck="$T/r/$M/cooked/Linux/UnrealTournament/Content/RecoveredMaps"; mkdir -p "$_ck"; echo cooked > "$_ck/$M.umap"      # the Linux cook of the fake map
. "$W/level_sha.sh"; LV=$(level_sha256 "$T/c/RecoveredMaps/$M.umap" "$T/c/RecoveredMaps/${M}_BuiltData.uasset") || { echo "HANDOFF-SELFTEST FAIL level_sha.sh gives no value"; exit 1; }
echo "$LV" > "$T/r/$M/paks/$M-Recovered-LinuxNoEditor.pak.level_sha256"
. "$W/job_scripts.sh"; job_scripts_make "$W" "$C" "$T/job" || { echo "HANDOFF-SELFTEST FAIL no job copy of the scripts"; exit 1; }
export MAPPORT_WORK="$T/w" MAPPORT_WORKDIR="$T/w" MAPPORT_CONTENT="$T/c" MAPPORT_RECOVERED="$T/r" MAPPORT_UE="$T/ue" MAPPORT_UE_VERSION=5.9 MAPPORT_DATA="$T" MAPPORT_UEHOME="$T/uehome" MAPPORT_PAK_PLAIN=0
unset MAPPORT_SCRIPTS HANDOFF_ANY_LEVEL MAPPORT_BASEPAK_LIST
rc=0
export HANDOFF_MIN_PRISTINE=0      # the fake map uses no original files
for way in "job:$T/job/clone/stage_handoff.sh" "clone:$C/stage_handoff.sh"; do
  n=${way%%:*}; s=${way#*:}; H="$T/out-$n"; mkdir -p "$H"
  if bash "$s" "$M" "$H" > "$T/log" 2>&1 && [ -s "$H/$M/STAGED" ] && [ "$(cat "$H/$M/LEVEL_SHA256" 2>/dev/null)" = "$LV" ] && [ -f "$H/$M/Content/RecoveredMaps/$M.umap" ] \
     && bash "$W/handoff_fresh.sh" "$H/$M" "$LV" - > "$T/log" 2>&1; then echo "HANDOFF-SELFTEST OK ($n)"
  else echo "HANDOFF-SELFTEST FAIL ($n): $(tail -n 2 "$T/log" | tr '\n' ' ' | sed "s#$W/##g; s#$C/##g" | cut -c1-300)"; rc=1; fi
done
exit $rc
