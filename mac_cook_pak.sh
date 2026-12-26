#!/usr/bin/env bash
# mac_cook_pak.sh <Map> <handoff dir> [closure.txt] [basepak.list]
# Mac leg of a three-OS build: cook an already converted + lit map for Mac and
# pak it.  Input is the hand-off folder the Linux build stages
# (<handoff>/Content/RecoveredMaps/... + closure.txt).  Nothing in the engine
# or game tree is written: the cook runs from a scratch project whose Content/
# is a directory of symlinks to the real content plus a private RecoveredMaps/.
# Env: UE59MAC (engine root, default /Volumes/UE59Mac/UnrealEngine),
#      MAC_SCRATCH (default /Volumes/UE59Mac/mapport-scratch), MAPPORT_DDC (default ~/mnt/ut4-ddc),
#      MAPPORT_NETVERSION (default: the tree's compatible changelist).
set -uo pipefail
MAP="$1"; HAND="$2"; S="${MAC_SCRATCH:-/Volumes/UE59Mac/mapport-scratch}"; mkdir -p "$S"; CLOSURE="$S/${1}-closure.txt"; cp "${3:-$2/closure.txt}" "$CLOSURE"; BASELIST="${4:-${MAPPORT_BASEPAK_LIST:-}}"
HERE="$(cd "$(dirname "$0")" && pwd)"
U="${UE59MAC:-/Volumes/UE59Mac/UnrealEngine}"; P="$U/UnrealTournament"; S="${MAC_SCRATCH:-/Volumes/UE59Mac/mapport-scratch}"
DDC="${MAPPORT_DDC:-$HOME/mnt/ut4-ddc}"; OUT="$S/paks"; ST="$S/${MAP}_mac.status"
say() { echo "$*" | tee -a "$ST"; }
: > "$ST"
[ -f "$HAND/Content/RecoveredMaps/$MAP.umap" ] || { say "FATAL: no $HAND/Content/RecoveredMaps/$MAP.umap"; exit 2; }
[ -n "$BASELIST" ] && [ -s "$BASELIST" ] || { say "FATAL: need the Mac client's base pak file list (4th arg or MAPPORT_BASEPAK_LIST)"; exit 2; }
pgrep -f "UnrealTournamentEditor.*-run=Cook" >/dev/null && { say "FATAL: a cook is already running on this Mac; wait"; exit 3; }
free_gb=$(df -g "$S" 2>/dev/null | tail -1 | awk '{print $4}'); [ "${free_gb:-0}" -ge 12 ] || { say "FATAL: only ${free_gb:-?} GB free on $S"; exit 3; }
[ -d "$DDC/Buckets" ] || [ -d "$DDC/Content" ] || say "WARN: shared DDC not mounted at $DDC (cook will be cold)"
# scratch project view
PROJ="$S/proj"; rm -rf "$PROJ"; mkdir -p "$PROJ/Content"
cp "$P/UnrealTournament.uproject" "$PROJ/"
for d in Config Binaries Plugins Source Build; do [ -e "$P/$d" ] && ln -s "$P/$d" "$PROJ/$d"; done
for e in "$P"/Content/*; do b=$(basename "$e"); [ "$b" = RecoveredMaps ] || ln -s "$e" "$PROJ/Content/$b" 2>/dev/null || true; done
# every top-level folder of the hand-off Content/ becomes a private real dir (RecoveredMaps, 58, ...)
for hd in "$HAND"/Content/*/; do b=$(basename "$hd"); rm -f "$PROJ/Content/$b"; mkdir -p "$PROJ/Content/$b"; cp -R "$hd." "$PROJ/Content/$b/"; done
COOK="$S/cooked/$MAP/Mac"; rm -rf "$S/cooked/$MAP"; mkdir -p "$COOK" "$OUT"
t0=$(date +%s)
# the cook splits -Map= at "+": such a name (FR-Heist+) goes in through a list file, as in rebake.sh
COOK_MAP_ARG="-Map=/Game/RecoveredMaps/$MAP"
case "$MAP" in *+*) echo "/Game/RecoveredMaps/$MAP" > "$S/${MAP}_cookmap.lst"; COOK_MAP_ARG="-PackageListFile=$S/${MAP}_cookmap.lst";; esac
"$P/Binaries/Mac/UnrealTournamentEditor" "$PROJ/UnrealTournament.uproject" -run=Cook "$COOK_MAP_ARG" -TargetPlatform=Mac \
  -unversioned -noiostore -OutputDir="$COOK" -IgnoreCookErrors -unattended -stdout -NoLogTimes -nocrashreports \
  "-ini:Engine:[CookSettings]:CookProcessCount=1" "-DDC=(ProjectPak,EnginePak,ZenLocal,ZenShared,Shared,Cloud)" -SharedDataCachePath="$DDC" \
  > "$S/${MAP}_cook_mac.log" 2>&1
rc=$?
CU="$COOK/UnrealTournament/Content/RecoveredMaps/$MAP.umap"
if [ -s "$CU" ] && grep -q "Cook by the book total time" "$S/${MAP}_cook_mac.log"; then
  say "COOK Mac OK rc=$rc secs=$(( $(date +%s)-t0 )) builtdata=$(ls "${CU%.umap}_BuiltData".* 2>/dev/null | wc -l | tr -d ' ') files"
else say "COOK Mac FAILED rc=$rc (see $S/${MAP}_cook_mac.log)"; exit 11; fi
NETVER="${MAPPORT_NETVERSION:-$(python3 -c 'import json,sys; v=json.load(open(sys.argv[1])); print(v.get("CompatibleChangelist") or v.get("Changelist"))' "$U/Engine/Build/Build.version")}"
STEM="$MAP-Recovered"; [ "${MAPPORT_PAK_PLAIN:-0}" = 1 ] && STEM="$MAP"
RSP="$S/${MAP}_paklist.txt"; VF="$S/$STEM-version.txt"; printf '%s\r\n' "$NETVER" > "$VF"
python3 "$HERE/closure_from_cooked.py" "$CLOSURE" "$COOK" | tee -a "$ST" || true
python3 "$HERE/mac_make_paklist.py" "$MAP" "$CLOSURE" "$BASELIST" "$COOK" "$RSP" | tee -a "$ST"
for f in "$COOK/UnrealTournament/Content/RecoveredMaps/${MAP}_BuiltData".*; do
  [ -f "$f" ] && ! grep -qF "\"$f\"" "$RSP" && echo "\"$f\" \"../../../UnrealTournament/Content/RecoveredMaps/$(basename "$f")\"" >> "$RSP"
done
echo "\"$VF\" \"../../../UnrealTournament/$STEM-version.txt\"" >> "$RSP"
PAK="$OUT/$STEM-MacNoEditor.pak"; rm -f "$PAK"
"$U/Engine/Binaries/Mac/UnrealPak" "$PAK" -create="$RSP" -compress -mountpoint=../../../ > "$S/${MAP}_pak_mac.log" 2>&1
n=$(grep -c . "$RSP")
if [ -s "$PAK" ] && [ "$n" -ge 3 ]; then say "PAK Mac OK $(du -h "$PAK" | cut -f1) entries=$n sha256=$(shasum -a 256 "$PAK" | cut -d' ' -f1) base=$(basename "$BASELIST") -> $PAK"
printf "%s\n" "$(shasum -a 256 "$BASELIST" | cut -d" " -f1)" > "$PAK.base_sha256"
else say "PAK Mac FAILED (see $S/${MAP}_pak_mac.log)"; exit 12; fi
[ "${MAC_KEEP_COOKED:-0}" = 1 ] || rm -rf "$S/cooked/$MAP"      # the cooked tree is ~5 GB; the image has little room
