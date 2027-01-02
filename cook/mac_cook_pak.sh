#!/usr/bin/env bash
# mac_cook_pak.sh <Map> <handoff dir> [closure.txt] [basepak.list]
# Mac leg of a three-OS build: cook an already converted + lit map for Mac and
# pak it.  Input is the hand-off folder the Linux build stages
# (<handoff>/Content/RecoveredMaps/... + closure.txt).  Nothing in the engine
# or game tree is written: the cook runs from a scratch project whose Content/
# is a directory of symlinks to the real content plus a private RecoveredMaps/.
# Env: UE59MAC (engine root, default /Volumes/UE59Mac/UnrealEngine),
#      MAC_SCRATCH (default /Volumes/UE59Mac/mapport-scratch), MAPPORT_DDC (a LOCAL folder, default $MAC_SCRATCH/ddc-local; never a network share),
#      MAPPORT_NETVERSION (default: the tree's compatible changelist).
set -uo pipefail
MAP="$1"; HAND="$2"; S="${MAC_SCRATCH:-/Volumes/UE59Mac/mapport-scratch}"; mkdir -p "$S"; CLOSURE="$S/${1}-closure.txt"; cp "${3:-$2/closure.txt}" "$CLOSURE"; BASELIST="${4:-${MAPPORT_BASEPAK_LIST:-}}"
HERE="$(cd "$(dirname "$0")" && pwd)"
U="${UE59MAC:-/Volumes/UE59Mac/UnrealEngine}"; P="$U/UnrealTournament"; S="${MAC_SCRATCH:-/Volumes/UE59Mac/mapport-scratch}"
DDC="${MAPPORT_DDC:-$S/ddc-local}"; OUT="$S/paks"; ST="$S/${MAP}_mac.status"
say() { echo "$*" | tee -a "$ST"; }
# no network share anywhere on this path (a hung smb/nfs mount blocks even a test -d): hand-off, cache and scratch must be local folders (mac_noshare.sh; the wrapper mac_cook_remote.sh fetches the hand-off)
. "$HERE/mac_noshare.sh"
for _pair in "hand-off:$HAND" "cache:$DDC" "scratch:$S"; do _m=$(mac_noshare_assert "${_pair%%:*}" "${_pair#*:}") || { echo "$_m"; exit 6; }; done
: > "$ST"
[ -f "$HAND/Content/RecoveredMaps/$MAP.umap" ] || { say "FATAL: no $HAND/Content/RecoveredMaps/$MAP.umap"; exit 2; }
# the hand-off must be the level of the Linux pak (handoff_fresh.sh: level checksums, else times); the caller passes LINUX_LEVEL_SHA / LINUX_PAK_EPOCH (batch59_mac.sh reads them from the build host)
fv=$(bash "$HERE/handoff_fresh.sh" "$HAND" "${LINUX_LEVEL_SHA:--}" "${LINUX_PAK_EPOCH:--}") || { say "FATAL: $fv"; exit 4; }; say "$fv"
[ -n "$BASELIST" ] && [ -s "$BASELIST" ] || { say "FATAL: need the Mac client's base pak file list (4th arg or MAPPORT_BASEPAK_LIST)"; exit 2; }
pgrep -f "UnrealTournamentEditor.*-run=Cook" >/dev/null && { say "FATAL: a cook is already running on this Mac; wait"; exit 3; }
free_gb=$(df -g "$S" 2>/dev/null | tail -1 | awk '{print $4}'); [ "${free_gb:-0}" -ge 12 ] || { say "FATAL: only ${free_gb:-?} GB free on $S"; exit 3; }
[ -d "$DDC/Buckets" ] || [ -d "$DDC/Content" ] || say "WARN: shared DDC not mounted at $DDC (cook will be cold)"
# collision records (UT4_DDC_COLLISION=private, default; =shared = the old way).  No bind mounts here: the cook gets a job-own shared-store folder that links every top-level entry and every bucket
# of the share EXCEPT the two collision buckets (LegacyChaosGeometryData, LegacyNavCollision), which are empty folders of the job; the graph has no Zen layer (ZenLocal and ZenShared keep records
# fetched from the share).  Shaders, textures and mesh data still come from the share (and new ones go to it, as before); the two buckets are rebuilt by this cook and removed with the folder.
DDC_GRAPH="(ProjectPak,EnginePak,ZenLocal,ZenShared,Shared,Cloud)"; DDC_USE="$DDC"; DDC_PRIV=""
if [ "${UT4_DDC_COLLISION:-private}" = private ] && [ -d "$DDC/Buckets" ]; then
  DDC_PRIV="$S/ddc-private-$MAP"; rm -rf "$DDC_PRIV"; mkdir -p "$DDC_PRIV/Buckets" || { say "FATAL: cannot make $DDC_PRIV"; exit 6; }
  for e in "$DDC"/* "$DDC"/.ut4-ddc; do [ -e "$e" ] || continue; b=$(basename "$e"); [ "$b" = Buckets ] || ln -s "$e" "$DDC_PRIV/$b"; done
  for e in "$DDC"/Buckets/*; do b=$(basename "$e"); case "$b" in LegacyChaosGeometryData|LegacyNavCollision) ;; *) ln -s "$e" "$DDC_PRIV/Buckets/$b";; esac; done
  mkdir -p "$DDC_PRIV/Buckets/LegacyChaosGeometryData" "$DDC_PRIV/Buckets/LegacyNavCollision"
  for b in LegacyChaosGeometryData LegacyNavCollision; do [ -z "$(ls -A "$DDC_PRIV/Buckets/$b")" ] && [ ! -L "$DDC_PRIV/Buckets/$b" ] || { say "FATAL: DDC-COLLISION $b is not an empty folder of the job"; rm -rf "$DDC_PRIV"; exit 6; }; done
  DDC_GRAPH="(ProjectPak,EnginePak,Shared)"; DDC_USE="$DDC_PRIV"; say "DDC-COLLISION private $DDC_PRIV"
elif [ "${UT4_DDC_COLLISION:-private}" = private ]; then say "FATAL: DDC-COLLISION private was asked for but is not active: no $DDC/Buckets (mac_ddc_prepare makes it; UT4_DDC_COLLISION=shared is the old way): no cook"; exit 6
else say "DDC-COLLISION shared $DDC"; fi
# scratch project view
PROJ="$S/proj"; rm -rf "$PROJ"; mkdir -p "$PROJ/Content"
cp "$P/UnrealTournament.uproject" "$PROJ/"
for d in Config Binaries Plugins Source Build; do [ -e "$P/$d" ] && ln -s "$P/$d" "$PROJ/$d"; done
for e in "$P"/Content/*; do b=$(basename "$e"); [ "$b" = RecoveredMaps ] || ln -s "$e" "$PROJ/Content/$b" 2>/dev/null || true; done
# every top-level folder of the hand-off Content/ becomes a private real dir (RecoveredMaps, 58, ...)
for hd in "$HAND"/Content/*/; do b=$(basename "$hd"); rm -f "$PROJ/Content/$b"; mkdir -p "$PROJ/Content/$b"; cp -R "$hd." "$PROJ/Content/$b/" || { say "FATAL: copy of $hd failed (share gone?): no cook"; exit 5; }; done
# files directly in the hand-off's Content/ (a map's own root assets) too: only folders were copied, and the SHA256SUMS check refused the cook (CTF-TropicalIsland-v3, CTF-VaultCity_jd2004)
for hf in "$HAND"/Content/*; do [ -f "$hf" ] || continue; b=$(basename "$hf"); rm -f "$PROJ/Content/$b"; cp "$hf" "$PROJ/Content/$b" || { say "FATAL: copy of $hf failed: no cook"; exit 5; }; done
# a top folder that the stock game has too (StarterContent, Assets, ...) is the union of both: the hand-off's files win, every other stock file is linked in.
# (2026-12-26 Ceres: the hand-off's 26 StarterContent textures hid the stock game's 104, and the cook left out what the map's own materials use)
. "$HERE/mac_stock_union.sh" || { say "FATAL: mac_stock_union.sh is missing: no cook"; exit 5; }
for hd in "$HAND"/Content/*/; do b=$(basename "$hd"); [ "$b" = RecoveredMaps ] && continue; [ -d "$P/Content/$b" ] || continue
  stock_union "$P/Content/$b" "$PROJ/Content/$b" || { say "FATAL: cannot link the stock files of $b: no cook"; exit 5; }; done
# the finished copy must be the hand-off: every file of SHA256SUMS (paths relative to the hand-off; Content/<top>/... = $PROJ/Content/<top>/...) present with the same checksum, else no cook
# (2026-12-26: a cook ran on a copy without BuiltData while the share was down: a pak without lighting or collision)
[ -s "$HAND/SHA256SUMS" ] || { say "FATAL: no SHA256SUMS in the hand-off: cannot check the copy"; exit 5; }
bad=$(cd "$HAND" && grep -E '^[0-9a-f]{64}  Content/' SHA256SUMS | while read -r h f; do g="$PROJ/$f"; [ -f "$g" ] && [ "$(shasum -a 256 "$g" | cut -c1-64)" = "$h" ] || echo "$f"; done | head -n 5)
[ -z "$bad" ] || { say "FATAL: the copy differs from the hand-off (missing or other checksum), no cook: $(echo $bad | cut -c1-300)"; exit 5; }
nsum=$(grep -cE '^[0-9a-f]{64}  Content/' "$HAND/SHA256SUMS")
# a SHA256SUMS that names no Content file, or not the level itself, or not a BuiltData file that is there, checks nothing: no cook (an empty list would pass the loop above)
[ "$nsum" -gt 0 ] || { say "FATAL: SHA256SUMS of the hand-off names no Content/ file (0 files checked): no cook"; exit 5; }
# (names are compared as text, not as patterns: FR-Heist+ has a plus sign)
insums() { awk -v p="$1" 'length($1)==64 && substr($0,67)==p {f=1} END{exit f?0:1}' "$HAND/SHA256SUMS"; }
insums "Content/RecoveredMaps/$MAP.umap" || { say "FATAL: the level Content/RecoveredMaps/$MAP.umap is not in SHA256SUMS: no cook"; exit 5; }
for bd in "$HAND"/Content/*/"${MAP}"_BuiltData.*; do [ -e "$bd" ] || continue; r="${bd#$HAND/}"
  insums "$r" || { say "FATAL: $r is in the hand-off but not in SHA256SUMS: no cook"; exit 5; }; done
say "copy checked against SHA256SUMS: $nsum files equal"
CF=$(python3 "$(dirname "$0")/case_fold.py" --sums "$HAND/SHA256SUMS" 2>&1 | tail -1); say "$CF"; case "$CF" in "CASE-FOLD-CHECK FAIL"*) say "FATAL: two folders that differ only in case in the hand-off: no cook"; exit 15;; esac
# MAC_CONTENT_OVERLAY=<folder>: files (paths relative to Content, files.txt + sums.txt beside them) that replace outdated stock files of the read-only project tree: the folders on their paths become
# real folders of links in the scratch project, every file is checked against sums.txt as the cook will see it; a difference = no cook.  Unset = nothing changes.  Nothing under the project tree is written.
if [ -n "${MAC_CONTENT_OVERLAY:-}" ]; then
  . "$HERE/mac_content_overlay.sh" || { say "FATAL: mac_content_overlay.sh is missing: no cook"; exit 7; }
  ovl=$(mac_overlay_apply "$MAC_CONTENT_OVERLAY" "$PROJ/Content" 2>&1) || { say "FATAL: CONTENT-OVERLAY $ovl: no cook"; exit 7; }
  say "$ovl"
fi
COOK="$S/cooked/$MAP/Mac"; rm -rf "$S/cooked/$MAP"; mkdir -p "$COOK" "$OUT"
t0=$(date +%s)
# the cook splits -Map= at "+": such a name (FR-Heist+) goes in through a list file, as in rebake.sh
COOK_MAP_ARG="-Map=/Game/RecoveredMaps/$MAP"
case "$MAP" in *+*) echo "/Game/RecoveredMaps/$MAP" > "$S/${MAP}_cookmap.lst"; COOK_MAP_ARG="-PackageListFile=$S/${MAP}_cookmap.lst";; esac
"$P/Binaries/Mac/UnrealTournamentEditor" "$PROJ/UnrealTournament.uproject" -run=Cook "$COOK_MAP_ARG" -TargetPlatform=Mac \
  -unversioned -noiostore -OutputDir="$COOK" -IgnoreCookErrors -unattended -stdout -NoLogTimes -nocrashreports \
  "-ini:Engine:[CookSettings]:CookProcessCount=1" "-DDC=$DDC_GRAPH" -SharedDataCachePath="$DDC_USE" \
  > "$S/${MAP}_cook_mac.log" 2>&1
rc=$?
# buckets the cook made new are real folders in the job folder: keep them in the local cache (all but the two private ones), or every cook starts cold
if [ -n "$DDC_PRIV" ]; then for e in "$DDC_PRIV"/Buckets/*; do b=$(basename "$e"); case "$b" in LegacyChaosGeometryData|LegacyNavCollision) continue;; esac
  [ -d "$e" ] && [ ! -L "$e" ] && [ ! -e "$DDC/Buckets/$b" ] && mv "$e" "$DDC/Buckets/$b"; done; fi
[ -z "$DDC_PRIV" ] || rm -rf "$DDC_PRIV"      # links and the two job folders only; the share itself is not touched
CU="$COOK/UnrealTournament/Content/RecoveredMaps/$MAP.umap"
if [ -s "$CU" ] && grep -q "Cook by the book total time" "$S/${MAP}_cook_mac.log"; then
  say "COOK Mac OK rc=$rc secs=$(( $(date +%s)-t0 )) builtdata=$(ls "${CU%.umap}_BuiltData".* 2>/dev/null | wc -l | tr -d ' ') files"
else say "COOK Mac FAILED rc=$rc (see $S/${MAP}_cook_mac.log)"; exit 11; fi
# COOK-MISSING-GUARD (cook_missing_guard.py): a package the cook called missing although it exists in stock content (MAC_STOCK_LIST: one package per line) or in the hand-off = no pak.  Without the overlay
# the Mac tree lacks stock files, so this stops the cook then: the message says so.  No list / no log / an old log = no pak as well (nothing could be judged).
CMGP="$HERE/cook_missing_guard.py"; [ -f "$CMGP" ] || CMGP="$HERE/../cook_missing_guard.py"
CMG=$(python3 "$CMGP" "$S/${MAP}_cook_mac.log" --since "$t0" --stock "${MAC_STOCK_LIST:-$HERE/stock-packages.txt}" --handoff "$HAND/Content" --map "$MAP" --platform Mac \
      --record "$S/${MAP}_cook_missing_mac.txt" --hint "overlay not active or incomplete" 2>&1 | tail -1); say "$CMG"
case "$CMG" in "COOK-MISSING-GUARD OK"*) ;; *) say "TROUBLE cook-missing: no Mac pak for $MAP"; exit 12;; esac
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
[ -s "$HAND/LEVEL_SHA256" ] && head -n 1 "$HAND/LEVEL_SHA256" > "$PAK.level_sha256"        # the level this pak was cooked from (level_sha.sh); the record and the publisher compare it with the Linux pak's
else say "PAK Mac FAILED (see $S/${MAP}_pak_mac.log)"; exit 12; fi
[ "${MAC_KEEP_COOKED:-0}" = 1 ] || rm -rf "$S/cooked/$MAP"      # the cooked tree is ~5 GB; the image has little room
