#!/usr/bin/env bash
# basepak_list.sh <client base .pak> <out.list>
# List the files a client's base pak ships, one mount-relative path per line.
# rebake's pak step subtracts this list from the map's dependency closure, so
# it MUST come from the client build the map pak is for: a pak built against
# another build's list leaves out packages that client does not have, and the
# map then loads with default materials / missing meshes ("a dependent package
# ... was not available").  Set MAPPORT_BASEPAK_LIST to the output.
set -euo pipefail
. "$(dirname "$0")/../mapport_env.sh"
PAK="$1"; OUT="$2"
docker run --rm --network none -v "$MAPPORT_UE:/ue:ro" -v "$(dirname "$PAK"):/p:ro" "$MAPPORT_EDITOR_IMAGE" \
  bash -c "cd /ue/Engine/Binaries/Linux && ./UnrealPak '/p/$(basename "$PAK")' -List 2>/dev/null" \
  | grep -a -o 'Display: "[^"]*"' | cut -d'"' -f2 > "$OUT.tmp"
[ -s "$OUT.tmp" ] || { echo "basepak_list: no entries read from $PAK" >&2; rm -f "$OUT.tmp"; exit 1; }
mv "$OUT.tmp" "$OUT"; echo "basepak_list: $(wc -l < "$OUT") files -> $OUT"
