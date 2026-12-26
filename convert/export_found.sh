#!/usr/bin/env bash
# export_found.sh <MapName> <dir holding the found uncooked files> <umap file name> [-- mapsrc.py export args]
# Found ORIGINAL uncooked source -> mapsrc v1 without touching the shared
# editor content tree: the found files are overlaid (overlayfs: lower = shared
# Content read-only, upper = per-run scratch) at /Game/FoundSrc/<Map>/ for the
# export container only; the overlay is unmounted and deleted afterwards.
# Needs `sudo -n mount` (or run as root).
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
. "$HERE/mapport_env.sh"
MAP="${1:?usage}"; SRC="${2:?dir}"; UMAP="${3:?umap file}"; shift 3; [ "${1:-}" = "--" ] && shift
S=$MAPPORT_DATA/overlay/$MAP.$$; mkdir -p "$S/upper/FoundSrc/$MAP" "$S/work" "$S/merged"
cp -r "$SRC"/. "$S/upper/FoundSrc/$MAP/"
LOWER="$MAPPORT_CONTENT"
cleanup() { sudo -n umount "$S/merged" 2>/dev/null || true; sudo -n rm -rf "$S" 2>/dev/null || rm -rf "$S"; }
trap cleanup EXIT
sudo -n mount -t overlay overlay -o "lowerdir=$LOWER,upperdir=$S/upper,workdir=$S/work" "$S/merged"
REL=$(cd "$SRC" && find . -name "$UMAP" | head -1); REL=${REL#./}; REL=${REL%.umap}
[ -n "$REL" ] || { echo "FAIL $MAP: $UMAP not under $SRC"; exit 2; }
MAPPORT_CONTENT="$S/merged" bash "$HERE/export_uncooked.sh" "$MAP" "/Game/FoundSrc/$MAP/$REL" "$SRC/$REL.umap" -- "$@"
