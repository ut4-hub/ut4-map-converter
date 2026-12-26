#!/usr/bin/env bash
# rootless_layer_harvest.sh <base dir> [reset]
# RL_CONTENT_LAYER=1 (rootless_worker_setup.sh): the editor saves the packages the shared tree lacks as REAL files in the
# worker's own layer <base>/content-layer/<dir>/ (the rest of the layer is symlinks to the read-only volume).
#   (no 2nd arg) copy every real file of the layer into the content view <base>/Content/<dir>/ (the host-side legs and the
#                hand-off stager read the view), write <base>/state/layer-new.tsv (sha256, bytes, package path), exit 0
#   reset        remove those files from layer and view (the per-map scratch goes; the farm's links stay)
# A real file that replaces a link of the farm would be a write to a package the tree HAS: that is reported (LAYER-OVERWRITE) and is a failure.
set -uo pipefail
B="${1:?base dir}"; L="$B/content-layer"; C="$B/Content"; T="$B/state/layer-new.tsv"
[ -d "$L" ] || { echo "layer: none (RL_CONTENT_LAYER off)"; exit 0; }
if [ "${2:-}" = reset ]; then
  [ -s "$T" ] && while IFS=$'\t' read -r sha sz rel; do rm -f "$L/$rel" "$C/$rel"; done < "$T"
  : > "$T"; echo "layer: reset"; exit 0
fi
: > "$T.new"; n=0
while IFS= read -r d; do
  [ -d "$L/$d" ] || continue
  while IFS= read -r -d '' f; do
    rel="${f#$L/}"; mkdir -p "$(dirname "$C/$rel")"
    cp -f "$f" "$C/$rel.layertmp" && mv -f "$C/$rel.layertmp" "$C/$rel" || { echo "layer: copy failed $rel"; exit 1; }
    printf '%s\t%s\t%s\n' "$(sha256sum "$f" | cut -c1-64)" "$(stat -c %s "$f")" "$rel" >> "$T.new"; n=$((n+1))
  done < <(find "$L/$d" -type f -print0)
done < "$C/.rootless-content-nfs"
mv -f "$T.new" "$T"; echo "layer: $n new package file(s) copied to the content view, list in state/layer-new.tsv"
