#!/usr/bin/env bash
# run.sh <source pak> <Map> <out dir> : the level blueprint of the map's source pak -> <out dir>/level_funcs.json and <out dir>/<Map>-lvlevents.json
# (the file open_trigger_doors.py / convert_map.sh read as $W/<Map>-lvlevents.json).  Needs docker, the dotnet 8 sdk image, the CUE4Parse publish dir
# of the dumper (PUBDIR, the dlls) and libz-ng.so (ZLIBNG).  No network, 4 GB cap, the pak is only read.
set -eu
PAK=$1; MAP=$2; OUT=$3; HERE="$(cd "$(dirname "$0")" && pwd)"
PUBDIR=${PUBDIR:?set PUBDIR to the dumper publish dir}; ZLIBNG=${ZLIBNG:?set ZLIBNG to libz-ng.so}
T=$(mktemp -d); mkdir -p "$T/in" "$T/src" "$OUT"; ln -f "$PAK" "$T/in/" 2>/dev/null || cp "$PAK" "$T/in/"
cp "$HERE/Program.cs" "$HERE/levelscript.csproj" "$T/src/"; cp "$ZLIBNG" "$T/libz-ng.so"
docker run --rm --network none --memory 4g --memory-swap 4g -v "$PUBDIR:/pub:ro" -v "$T:/w" -v "$(cd "$OUT" && pwd):/out" -w /w/src mcr.microsoft.com/dotnet/sdk:8.0 sh -c \
  "dotnet build -c Release -o /w/bin >/dev/null && cp /pub/*.dll /w/bin/ 2>/dev/null; ZLIBNG_PATH=/w/libz-ng.so dotnet /w/bin/levelscript.dll /w/in /out /$MAP.umap"
rm -rf "$T"
python3 "$HERE/../../lvl_triggers.py" "$OUT/level_funcs.json" "$OUT/$MAP-lvlevents.json"
python3 "$HERE/../../lvl_calls.py" "$OUT/level_funcs.json" "$OUT/$MAP-lvlcalls.json" >/dev/null
