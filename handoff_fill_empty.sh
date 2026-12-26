#!/bin/bash
# handoff_fill_empty.sh <hand-off dir> [stock content dir]: no empty asset may leave in a hand-off.
# A stock file that the build container binds over the content tree leaves an EMPTY placeholder in the host's tree: the Linux cook reads the real file, a copy of the
# host's tree takes the placeholder, and the Mac and Windows cooks then lack the asset (FR-SteakIsland chairs, FR-Foundry-WIP6 glass, 2026-12-26).
# Every empty .uasset/.umap/.uexp/.ubulk below Content/ is replaced by the stock file of the same path; with no stock file it is taken out (the cook's own stock tree is used then).
# The map's own packages (RecoveredMaps/) are never touched: an empty one = exit 4.  Prints one line per file; the caller writes SHA256SUMS afterwards.
set -u
H=${1:?hand-off dir}; S=${2:-${MAPPORT_STOCK_CONTENT:-}}; n=0; bad=0
[ -d "$H/Content" ] || { echo "EMPTY-ASSETS: no Content/ in the hand-off"; exit 3; }
while IFS= read -r f; do
  r=${f#"$H/Content/"}; n=$((n+1))
  case "$r" in RecoveredMaps/*) echo "EMPTY-ASSETS FAIL: $r is the map's own package"; bad=1; continue;; esac
  if [ -n "$S" ] && [ -s "$S/$r" ]; then cp "$S/$r" "$f.fill" && mv -f "$f.fill" "$f" && echo "EMPTY-ASSETS filled from stock: $r" || bad=1
  else rm -f "$f" && echo "EMPTY-ASSETS taken out (no stock copy here): $r" || bad=1; fi
done < <(find "$H/Content" -type f -size 0 \( -name '*.uasset' -o -name '*.umap' -o -name '*.uexp' -o -name '*.ubulk' \) | LC_ALL=C sort)
[ $bad = 0 ] || exit 4
echo "EMPTY-ASSETS OK $n"
