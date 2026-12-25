#!/usr/bin/env bash
# stage_handoff.sh <Map> <handoff root>      (run on the Linux build host after rebake)
# Stage one converted + lit map for the Windows and Mac cooks, which cannot run
# in the Linux editor: <root>/<Map>/Content/RecoveredMaps/... (uncooked .umap,
# _BuiltData and every /Game/RecoveredMaps package of the closure), closure.txt,
# SHA256SUMS and a README with the cook command line.  Idempotent; writes
# <root>/<Map>/STAGED last, so a consumer can wait for that file.
set -euo pipefail
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
MAP="$1"; H="$2/$MAP"; W="$MAPPORT_WORK"; C="$MAPPORT_CONTENT"
[ -s "$W/${MAP}-closure.txt" ] || { echo "FATAL: no closure for $MAP (run rebake)"; exit 2; }
ls "$C/RecoveredMaps/${MAP}_BuiltData.uasset" >/dev/null 2>&1 || grep -q "_BuiltData$" "$W/${MAP}-closure.txt" || echo "WARN: $MAP has no built lighting data"
rm -rf "$H"; mkdir -p "$H/Content"
cp "$W/${MAP}-closure.txt" "$H/closure.txt"
{ grep "^/Game/RecoveredMaps/" "$H/closure.txt" | sed 's#^/Game/##'; echo "RecoveredMaps/${MAP}_BuiltData"; } | sort -u | while read -r r; do
  for e in uasset umap; do if [ -f "$C/$r.$e" ]; then mkdir -p "$H/Content/$(dirname "$r")"; cp "$C/$r.$e" "$H/Content/$r.$e"; fi; done
done
# maps upgraded from a source tree keep assets at their own mount (builtdata.mount), e.g. /Game/58
grep -v "^/Game/RecoveredMaps/\|^/Game/RestrictedAssets/\|^/Engine/\|^/Game/EpicInternal/" "$H/closure.txt" | grep "^/Game/" | sed 's#^/Game/##' | while read -r r; do
  for e in uasset umap; do if [ -f "$C/$r.$e" ] && ! grep -qxF "UnrealTournament/Content/$r.$e" "${MAPPORT_BASEPAK_LIST:-/dev/null}" 2>/dev/null; then mkdir -p "$H/Content/$(dirname "$r")"; cp "$C/$r.$e" "$H/Content/$r.$e"; fi; done
done
[ -f "$H/Content/RecoveredMaps/$MAP.umap" ] || { echo "FATAL: $MAP.umap not staged"; exit 3; }
NETVER=$(python3 -c 'import json,sys; v=json.load(open(sys.argv[1])); print(v.get("CompatibleChangelist") or v.get("Changelist"))' "$MAPPORT_UE/Engine/Build/Build.version")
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
  ../../../UnrealTournament/$MAP-Recovered-version.txt holding "$NETVER\\r\\n".
Name: $MAP-Recovered-<Windows|Mac>NoEditor.pak   (the name must contain a dash)
Record the sha256 of the base-pak file list used; the publisher refuses paks built against another list.
EOF
( cd "$H" && find Content closure.txt -type f | sort | xargs sha256sum > SHA256SUMS )
date -u +%FT%TZ > "$H/STAGED"
echo "staged $MAP: $(find "$H/Content" -type f | wc -l) files $(du -sh "$H" | cut -f1) -> $H"
