#!/usr/bin/env bash
# extract_batch.sh [-j N] [pak ...]
# DUMP/extraction stage only (no editor): for every cooked pak write the
# engine-independent raw material under $MAPPORT_EXTRACT/<Map>/ :
#   actors.json        every export of the map package, with true ClassPath
#   landheights.json   decoded landscape heightfields
#   meshes/ textures/ materials/ other/  manifest.json packages.json
#                      every package in the pak (dumper `extractall`)
#   pak.sha256 pak.md5 source pak identity
# Runs the dumper from a published build ($MAPPORT_DUMPER_DLL) inside a dotnet
# container when the host has no dotnet (MAPPORT_DOTNET_IMAGE), N maps at once.
set -uo pipefail
. "$(dirname "$(readlink -f "$0")")/mapport_env.sh"
J=4; [ "${1:-}" = "-j" ] && { J=$2; shift 2; }
: "${MAPPORT_EXTRACT:=$MAPPORT_DATA/extract}"
: "${MAPPORT_DUMPER_DLL:=$MAPPORT_WORK/dumper/publish/umapdump.dll}"
: "${MAPPORT_DOTNET_IMAGE:=mcr.microsoft.com/dotnet/sdk:8.0}"
: "${ZLIBNG_PATH:=$MAPPORT_WORK/libz-ng.so}"
: "${MAPPORT_DUMPER_CPUS:=2}"; : "${MAPPORT_DUMPER_MEM:=8g}"
export MAPPORT_EXTRACT MAPPORT_DUMPER_DLL MAPPORT_DOTNET_IMAGE ZLIBNG_PATH MAPPORT_DATA MAPPORT_DUMPER_CPUS MAPPORT_DUMPER_MEM
mkdir -p "$MAPPORT_EXTRACT"
one() {
  pak="$1"; map=$(basename "$pak"); map=${map%-WindowsNoEditor.pak}; map=${map%.pak}
  # MAPPORT_EXTRACT_AS=<dir name>: extract ONE pak under another name (a pak name shared by two UTCC entries is
  # extracted as <Map>__utcc<id>); the dumper is still given the map name the pak file carries
  out="$MAPPORT_EXTRACT/${MAPPORT_EXTRACT_AS:-$map}"
  [ -f "$out/DONE" ] && { echo "skip $map"; return 0; }
  mkdir -p "$out/pak"; ln -f "$pak" "$out/pak/" 2>/dev/null || cp "$pak" "$out/pak/"
  sha256sum "$pak" | cut -d' ' -f1 > "$out/pak.sha256"; md5sum "$pak" | cut -d' ' -f1 > "$out/pak.md5"
  basename "$pak" > "$out/pak.name"
  run() {
    if command -v dotnet >/dev/null 2>&1; then ZLIBNG_PATH="$ZLIBNG_PATH" dotnet "$MAPPORT_DUMPER_DLL" "$@"
    else docker run --rm --network none --cpus "${MAPPORT_DUMPER_CPUS:-2}" --memory "${MAPPORT_DUMPER_MEM:-8g}" --memory-swap "${MAPPORT_DUMPER_MEM:-8g}" --oom-score-adj 1000 -u "$(id -u):$(id -g)" -e HOME=/tmp -e ZLIBNG_PATH="$ZLIBNG_PATH" \
           -e DOTNET_CLI_TELEMETRY_OPTOUT=1 -v "$MAPPORT_DATA:$MAPPORT_DATA" -v "$(dirname "$MAPPORT_DUMPER_DLL"):$(dirname "$MAPPORT_DUMPER_DLL"):ro" \
           -v "$ZLIBNG_PATH:$ZLIBNG_PATH:ro" "$MAPPORT_DOTNET_IMAGE" dotnet "$MAPPORT_DUMPER_DLL" "$@"; fi
  }
  t0=$(date +%s)
  { run "$out/pak" "$map" "$out/actors.json"
    run landheights "$out/pak" "$map" "$out/landheights.json" || echo "(no landscape)"
    run extractall "$out/pak" "$out"; } > "$out/extract.log" 2>&1
  # A source world that streams sublevels (World.StreamingLevels) has part of its geometry in another .umap of the pak, which the dumper above did not
  # read (FR-RuinCombat_FlagRun_Demo: its whole arena and landscape in FR-Ruins_Landscape.umap).  Dump each as a map of its own and merge it into
  # actors.json / landheights.json (merge_sublevels.py).  A map without StreamingLevels: nothing here runs, its files stay byte for byte.
  subs=$(python3 "$(dirname "$(readlink -f "$0")")/merge_sublevels.py" list "$out/actors.json" 2>/dev/null)
  if [ -n "$subs" ]; then
    for sn in $subs; do
      { run "$out/pak" "$sn" "$out/sub-$sn-actors.json"
        run landheights "$out/pak" "$sn" "$out/sub-$sn-landheights.json" || echo "(no landscape in $sn)"; } >> "$out/extract.log" 2>&1
    done
    python3 "$(dirname "$(readlink -f "$0")")/merge_sublevels.py" merge "$out" "$map" $subs >> "$out/extract.log" 2>&1 || echo "SUBLEVEL-MERGE FAIL: $subs" >> "$out/extract.log"
  fi
  rm -rf "$out/pak"
  if grep -aq "^SUBLEVEL-MERGE FAIL" "$out/extract.log" 2>/dev/null; then
    echo "FAIL $map (streamed sublevels not merged, see $out/extract.log)"; tail -2 "$out/extract.log"; return 0
  fi
  if [ -s "$out/actors.json" ] && [ -s "$out/packages.json" ]; then
    echo "ok secs=$(( $(date +%s)-t0 )) actors=$(grep -c '"ClassPath"' "$out/actors.json") pkgs=$(grep -c '"path"' "$out/packages.json") size=$(du -sh "$out" | cut -f1)" > "$out/DONE"
    echo "OK   $(basename "$out") $(cat "$out/DONE")"
  else
    echo "FAIL $map (see $out/extract.log)"; tail -2 "$out/extract.log"
  fi
}
export -f one
if [ $# -gt 0 ]; then printf '%s\n' "$@"; else ls "$MAPPORT_PAKS"/*.pak; fi | xargs -P "$J" -I{} bash -c 'one "$@"' _ {}
echo "EXTRACT-BATCH-EXIT done=$(ls "$MAPPORT_EXTRACT"/*/DONE 2>/dev/null | wc -l)"
