# level_sha.sh - source it.  The level checksum: ONE value for the level a Linux pak was cooked from.
#   level_sha256 <Map.umap> <Map_BuiltData.uasset>   -> sha256 of the two lines "<sha256 of the umap>" "<sha256 of the BuiltData>"; non-zero (prints nothing) when a file is missing.
# rebake.sh writes it beside the Linux pak (<pak>.level_sha256) and into the status (LEVEL-SHA256 ...); stage_handoff.sh writes the same value for the staged files
# (<hand-off>/LEVEL_SHA256); the Mac and Windows cooks copy it beside their pak; ready_record.py and publish_ready.sh refuse a pak whose value is not the Linux pak's.
_lv_sha() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | cut -c1-64; else shasum -a 256 "$1" | cut -c1-64; fi; }
level_sha256() {
  [ -s "${1:-}" ] && [ -s "${2:-}" ] || return 1
  local a b; a=$(_lv_sha "$1") && b=$(_lv_sha "$2") && [ -n "$a" ] && [ -n "$b" ] || return 1
  printf '%s\n%s\n' "$a" "$b" | { if command -v sha256sum >/dev/null 2>&1; then sha256sum; else shasum -a 256; fi; } | cut -c1-64
}
