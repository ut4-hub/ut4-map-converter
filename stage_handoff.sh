#!/usr/bin/env bash
# stage_handoff.sh <Map> <handoff root>      (run on the Linux build host after rebake)
# Stage one converted + lit map for the Windows and Mac cooks, which cannot run
# in the Linux editor: <root>/<Map>/Content/RecoveredMaps/... (uncooked .umap,
# _BuiltData and every /Game/RecoveredMaps package of the closure), closure.txt,
# SHA256SUMS and a README with the cook command line.  Idempotent; writes
# <root>/<Map>/STAGED last, so a consumer can wait for that file.
set -euo pipefail
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
MAP="$1"; HF="$2/$MAP"; H="$HF.new.$$"; W="$MAPPORT_WORK"; C="$MAPPORT_CONTENT"
[ -s "$W/${MAP}-closure.txt" ] || { echo "FATAL: no closure for $MAP (run rebake)"; exit 2; }
ls "$C/RecoveredMaps/${MAP}_BuiltData.uasset" >/dev/null 2>&1 || grep -q "_BuiltData$" "$W/${MAP}-closure.txt" || { [ "${HANDOFF_NOLIGHT:-0}" = 1 ] && echo "WARN: $MAP has no built lighting data" || { echo "FATAL: $MAP has no built lighting data"; exit 4; }; }
# the new hand-off is built NEXT TO the old one (<Map>.new.<pid>) and swapped in by renaming at the very end: a script that dies in the middle leaves the old hand-off as it was (and the exit code is not 0)
trap 'rc=$?; [ "$rc" = 0 ] || rm -rf "$H"' EXIT
rm -rf "$H"; mkdir -p "$H/Content"
cp "$W/${MAP}-closure.txt" "$H/closure.txt"
{ grep "^/Game/RecoveredMaps/" "$H/closure.txt" | sed 's#^/Game/##'; echo "RecoveredMaps/${MAP}_BuiltData"; } | sort -u | while read -r r; do
  for e in uasset umap; do if [ -f "$C/$r.$e" ]; then mkdir -p "$H/Content/$(dirname "$r")"; cp "$C/$r.$e" "$H/Content/$r.$e"; fi; done
done
# (a closure with no such line is fine: without the || true a map with only its own packages ended here without a word)
# maps upgraded from a source tree keep assets at their own mount (builtdata.mount), e.g. /Game/58
{ grep -v "^/Game/RecoveredMaps/\|^/Game/RestrictedAssets/\|^/Engine/\|^/Game/EpicInternal/" "$H/closure.txt" || true; } | { grep "^/Game/" || true; } | sed 's#^/Game/##' | while read -r r; do
  for e in uasset umap; do if [ -f "$C/$r.$e" ] && ! grep -qxF "UnrealTournament/Content/$r.$e" "${MAPPORT_BASEPAK_LIST:-/dev/null}" 2>/dev/null; then mkdir -p "$H/Content/$(dirname "$r")"; cp "$C/$r.$e" "$H/Content/$r.$e"; fi; done
done
# packages this build created in a worker's writable content layer (rootless_layer_harvest.sh): they exist nowhere else, whatever folder they sit in
# (RestrictedAssets/Maps/WIP/<map>/..., a base-game sub folder): staged unconditionally, each with the sha256 the harvest took
if [ -n "${MAPPORT_LAYER_NEW:-}" ] && [ -s "$MAPPORT_LAYER_NEW" ]; then
  while IFS=$'\t' read -r _sha _sz _rel; do
    [ -f "$C/$_rel" ] || { echo "MISSING layer package $_rel"; exit 3; }
    [ "$(sha256sum "$C/$_rel" | cut -c1-64)" = "$_sha" ] || { echo "LAYER package $_rel changed since the harvest"; exit 3; }
    mkdir -p "$H/Content/$(dirname "$_rel")"; cp "$C/$_rel" "$H/Content/$_rel"
  done < "$MAPPORT_LAYER_NEW"
fi
[ -f "$H/Content/RecoveredMaps/$MAP.umap" ] || { echo "FATAL: $MAP.umap not staged"; exit 3; }
# every RecoveredMaps package the Linux cook of this map wrote must be in the hand-off too: the Windows and Mac cooks read CollFix/MatFix from their own project folders, and a package that only this
# host made (FR-Canyon_MMT 2026-12-26: MatFix/M_Proc_RK_Rock_PLR_Rebuilt) is then missing from their paks.  Taken from this host's Content; not there either = FATAL 5 (HANDOFF_ANY_CLOSURE=1 = looked at).
CK="$MAPPORT_RECOVERED/$MAP/cooked/Linux/UnrealTournament/Content/RecoveredMaps"
if [ -d "$CK" ]; then
  _nomiss=0
  while IFS= read -r f; do
    [ -f "$H/Content/RecoveredMaps/$f" ] && continue
    base="${f%.*}"; got=0
    for e in uasset umap; do if [ -f "$C/RecoveredMaps/$base.$e" ]; then mkdir -p "$H/Content/RecoveredMaps/$(dirname "$f")"; cp "$C/RecoveredMaps/$base.$e" "$H/Content/RecoveredMaps/$base.$e"; got=1; fi; done
    [ $got = 1 ] || { echo "MISSING from this host's Content: RecoveredMaps/$base (cooked into the Linux pak)"; _nomiss=$((_nomiss+1)); }
  done < <(cd "$CK" && find . -type f \( -name '*.uasset' -o -name '*.umap' \) | sed 's#^\./##' | LC_ALL=C sort)
  if [ "$_nomiss" -gt 0 ] && [ "${HANDOFF_ANY_CLOSURE:-0}" != 1 ]; then echo "FATAL: $_nomiss package(s) of the Linux cook of $MAP are not in this host's Content (HANDOFF_ANY_CLOSURE=1 = looked at)"; rm -f "$H/STAGED"; exit 5; fi
fi
NETVER=$(python3 -c 'import json,sys; v=json.load(open(sys.argv[1])); print(v.get("CompatibleChangelist") or v.get("Changelist"))' "$MAPPORT_UE/Engine/Build/Build.version")
# The pak stem every platform must use, machine-readable (PAKSTEM, one line): "<Map>" for a map built from the author's
# own source, "<Map>-Recovered" for a reconstruction.  It is the stem of this host's Linux pak (rebake.sh:
# MAPPORT_PAK_PLAIN), so Windows / Mac name the map as Linux does: <stem>-<Plat>NoEditor.pak, <stem>-version.txt.
STEM="$MAP-Recovered"; [ "${MAPPORT_PAK_PLAIN:-0}" = 1 ] && STEM="$MAP"
L=$(ls "$MAPPORT_RECOVERED/$MAP/paks/" 2>/dev/null | grep -E -- '-LinuxNoEditor\.pak$' | head -1) || true; [ -n "$L" ] && STEM="${L%-LinuxNoEditor.pak}"
printf '%s\n' "$STEM" > "$H/PAKSTEM"
cat > "$H/README.txt" <<EOF
$MAP - uncooked UE $MAPPORT_UE_VERSION map, staged $(date -u +%FT%TZ)
Content/ here == <project>/Content/ (copy or mount RecoveredMaps/; do not write into a shared Content tree).
Map package: /Game/RecoveredMaps/$MAP      built lighting: /Game/RecoveredMaps/${MAP}_BuiltData

Cook (same flags as the Linux reference cook; set -TargetPlatform=Windows or Mac):
  UnrealTournamentEditor-Cmd <proj>/UnrealTournament.uproject -run=Cook
    -Map=/Game/RecoveredMaps/$MAP -TargetPlatform=<Plat> -unversioned -noiostore
    -OutputDir=<private dir> -IgnoreCookErrors -unattended -stdout -NoLogTimes -nocrashreports
    -ini:Engine:[CookSettings]:CookProcessCount=1
    -DDC=(ProjectPak,EnginePak,ZenLocal,ZenShared,Shared,Cloud) -SharedDataCachePath=<shared ddc>
Pak: every package of closure.txt that the target client's base pak does not ship (see the converter's
  mac_make_paklist.py / closure_from_cooked.py), mounted at ../../../<cooked-relative path>, plus
  ../../../UnrealTournament/$STEM-version.txt holding "$NETVER\\r\\n".
Name: $STEM-<Windows|Mac>NoEditor.pak   (stem = the PAKSTEM file beside this README; same on every platform)
Record the sha256 of the base-pak file list used; the publisher refuses paks built against another list.
Level checksum: LEVEL_SHA256 beside this README (level_sha.sh).  Write it beside the pak you make, as <pak>.level_sha256: the publisher refuses a pak whose value is not the Linux pak's.
EOF
# the level checksum (level_sha.sh): of the files just staged.  The Linux pak of this host carries the one of the level it was cooked from (<pak>.level_sha256, rebake.sh): a staged level that
# is not that one is the wrong level for the Mac and Windows cooks (FR-Station 2026-12-26: staged 25th, repaired 26th, and the old hand-off was cooked) = no hand-off at all.
# it lies beside this script in a checkout; on a build host this script runs from the clone (or a job's own copy of it) and the helper is in the work dir
_sd=$(dirname "$(readlink -f "$0")"); _ls=""; for _p in "$_sd" "$_sd/../work" "$_sd/../work-mapport" "${MAPPORT_SCRIPTS:-/nonexistent}"; do [ -f "$_p/level_sha.sh" ] && { _ls="$_p/level_sha.sh"; break; }; done
[ -n "$_ls" ] || { echo "HANDOFF FAILED: level_sha.sh is not beside stage_handoff.sh nor in the work dir"; exit 9; }
. "$_ls"
LV=$(level_sha256 "$H/Content/RecoveredMaps/$MAP.umap" "$H/Content/RecoveredMaps/${MAP}_BuiltData.uasset") || LV=""
if [ -n "$LV" ]; then
  printf '%s\n' "$LV" > "$H/LEVEL_SHA256"
  PS=$( { cat "$MAPPORT_RECOVERED/$MAP/paks/"*-LinuxNoEditor.pak.level_sha256 "$MAPPORT_RECOVERED/$MAP/paks/$MAP-LinuxNoEditor.pak.level_sha256" 2>/dev/null || true; } | head -n 1 | tr -d ' \r\n') || PS=""
  if [ -n "$PS" ] && [ "$PS" != "$LV" ] && [ "${HANDOFF_ANY_LEVEL:-0}" != 1 ]; then
    echo "FATAL: the level in this tree (${LV:0:12}) is not the level the Linux pak of $MAP was cooked from (${PS:0:12}): stage it on the host that built the pak (HANDOFF_ANY_LEVEL=1 = looked at)"; rm -f "$H/STAGED"; rm -rf "$H"; exit 4
  fi
else echo "WARN: no level checksum (umap or BuiltData missing)"; fi
# the map's own packages outside RecoveredMaps/, RestrictedAssets/ included (handoff_own_packages.py); HANDOFF_ANY_CLOSURE=1 = looked at
_op=""; for _p in "$_sd" "$_sd/../work" "$_sd/../work-mapport" "${MAPPORT_SCRIPTS:-/nonexistent}"; do [ -f "$_p/handoff_own_packages.py" ] && { _op="$_p/handoff_own_packages.py"; break; }; done
[ -n "$_op" ] || { echo "HANDOFF FAILED: handoff_own_packages.py is not beside stage_handoff.sh nor in the work dir"; exit 9; }
_rc=0; python3 "$_op" "$H" "$C" "$H/closure.txt" "$MAPPORT_RECOVERED/$MAP/cooked/Linux/UnrealTournament/Content" "${MAPPORT_PRISTINE_SUMS:-$W/pristine-sums.tsv}" "${HANDOFF_LINUX_PAK:-$(ls "$MAPPORT_RECOVERED/$MAP/paks/"*LinuxNoEditor.pak 2>/dev/null | head -1)}" || _rc=$?
[ "$_rc" = 0 ] || [ "${HANDOFF_ANY_CLOSURE:-0}" = 1 ] || { echo "FATAL: packages of $MAP are missing in the hand-off (HANDOFF_ANY_CLOSURE=1 = looked at)"; rm -f "$H/STAGED"; exit 5; }
# empty placeholders of stock files that the container binds over this tree (handoff_fill_empty.sh); found the same way as level_sha.sh
_fe=""; for _p in "$_sd" "$_sd/../work" "$_sd/../work-mapport" "${MAPPORT_SCRIPTS:-/nonexistent}"; do [ -f "$_p/handoff_fill_empty.sh" ] && { _fe="$_p/handoff_fill_empty.sh"; break; }; done
[ -n "$_fe" ] || { echo "HANDOFF FAILED: handoff_fill_empty.sh is not beside stage_handoff.sh nor in the work dir"; exit 9; }
bash "$_fe" "$H" "${MAPPORT_STOCK_CONTENT:-$(dirname "$MAPPORT_RECOVERED")/stock-content}" || { echo "FATAL: empty package of $MAP in the hand-off"; rm -f "$H/STAGED"; exit 6; }
( cd "$H" && find Content closure.txt -type f | sort | xargs sha256sum > SHA256SUMS )
date -u +%FT%TZ > "$H/STAGED"
# checks of the new folder before the swap: STAGED, the level umap, the level checksum (when there is one), the checksum list matches the files
{ [ -s "$H/STAGED" ] && [ -f "$H/Content/RecoveredMaps/$MAP.umap" ] && [ -s "$H/SHA256SUMS" ] && { [ -z "$LV" ] || [ "$(cat "$H/LEVEL_SHA256" 2>/dev/null)" = "$LV" ]; } && ( cd "$H" && sha256sum -c --quiet SHA256SUMS >/dev/null 2>&1 ); } || { echo "FATAL: the new hand-off of $MAP did not pass its own check; the old one is untouched"; exit 6; }
# swap by renaming.  The old one goes to <root>/.old/<Map>-<time> (one previous version per map); its win64/ and mac64/ (the cooks' results) are copied into the new one ONLY when the level checksum is the same
OLDLV=""; [ -d "$HF" ] && { OLDLV=$(cat "$HF/LEVEL_SHA256" 2>/dev/null | head -n 1 | tr -d ' \r\n') || true; [ -n "$OLDLV" ] || OLDLV=$(level_sha256 "$HF/Content/RecoveredMaps/$MAP.umap" "$HF/Content/RecoveredMaps/${MAP}_BuiltData.uasset" 2>/dev/null) || OLDLV=""; }
if [ -d "$HF" ]; then
  if [ -n "$LV" ] && [ "$OLDLV" = "$LV" ]; then
    for _d in win64 mac64; do [ -d "$HF/$_d" ] && cp -a "$HF/$_d" "$H/$_d" && chmod -R u+w "$H/$_d" && echo "kept $_d (same level ${LV:0:12})"; done
  else
    for _d in win64 mac64; do [ -d "$HF/$_d" ] && echo "NOT kept: $_d (the level is not the same: old ${OLDLV:0:12}, new ${LV:0:12}); it stays in $2/.old/$MAP-<time>"; done
  fi
  mkdir -p "$2/.old"; rm -rf "$2/.old/$MAP-"*; OLDDIR="$2/.old/$MAP-$(date -u +%Y%m%dT%H%M%SZ)"
  mv "$HF" "$OLDDIR" || { echo "FATAL: could not move the old hand-off of $MAP aside; it is untouched"; exit 7; }
fi
mv "$H" "$HF" || { [ -n "${OLDDIR:-}" ] && mv "$OLDDIR" "$HF"; echo "FATAL: could not swap the new hand-off of $MAP in; the old one is back"; exit 7; }
H="$HF"
echo "staged $MAP: $(find "$H/Content" -type f | wc -l) files $(du -sh "$H" | cut -f1) -> $H (old one in $2/.old)"
