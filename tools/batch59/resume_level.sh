#!/usr/bin/env bash
# resume_level.sh -- sourced by reconvert_map.sh.  RESUME=cook: a full build whose light finished but whose own check failed afterwards keeps its FINISHED level beside the
# backup of that run (<backup>/<Map>/<stamp>/resume/: the level, its BuiltData, the status, RESUME = converter + source checksums and the time).  A later run with
# RECONVERT_MODE=resume (or RESUME=cook) puts that level back and builds only closure, cook and pak (no convert, no light bake: hours saved), but ONLY when the
# converter's level-changing scripts and the map's source are the very ones the level was built with; any difference refuses (rc 26) and touches nothing.
#   resume_digest conv|src <scripts dir> <mapsrc dir>   one checksum line
#   resume_save <backup dir of this run> <level dir> <Map> <status file> <scripts dir> <mapsrc dir>
#   resume_find <backup root> <Map> <scripts dir> <mapsrc dir>   prints the newest resume dir that is still valid; rc 26 + the reason otherwise
#   resume_apply <resume dir> <level dir> <Map> <status file>      puts the saved level and status back
#   level_put_back <backup dir> <level dir> <Map>                  files of that backup that differ are copied back (prints their names)
_rl_sha() { if command -v sha256sum >/dev/null 2>&1; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }
resume_digest() {      # $1 conv|src  $2 scripts dir  $3 mapsrc dir
  case "$1" in
    conv) ( cd "$2" 2>/dev/null && for f in $(ls *.py convert_map.sh build_from_mapsrc.sh rebake.sh 2>/dev/null | grep -v '^test_' | LC_ALL=C sort); do _rl_sha "$f"; done ) | _rl_sha | cut -c1-64;;
    src)  ( cd "$3" 2>/dev/null && find . -type f | LC_ALL=C sort | while read -r f; do _rl_sha "$f"; done ) | _rl_sha | cut -c1-64;;
  esac
}
resume_save() {
  local bk=$1 lv=$2 m=$3 st=$4 sc=$5 src=$6 d f
  grep -aq "LIGHTING OK" "$st" 2>/dev/null || return 0          # the light did not finish: nothing worth keeping
  [ -s "$lv/$m.umap" ] && [ -s "$lv/${m}_BuiltData.uasset" ] || return 0
  d=$bk/resume; rm -rf "$d"; mkdir -p "$d" || return 0
  for f in $m.umap ${m}_BuiltData.uasset; do cp -p "$lv/$f" "$d/$f" || { rm -rf "$d"; return 0; }; done
  cp -p "$st" "$d/rebake.status" 2>/dev/null || :
  { echo "converter=$(resume_digest conv "$sc" "$src")"; echo "source=$(resume_digest src "$sc" "$src")"; echo "saved=$(date -u +%FT%TZ)"
    echo "umap=$(_rl_sha "$d/$m.umap" | cut -c1-64)"; echo "builtdata=$(_rl_sha "$d/${m}_BuiltData.uasset" | cut -c1-64)"; } > "$d/RESUME.tmp" && mv "$d/RESUME.tmp" "$d/RESUME"
  echo "RESUME saved: the finished level of $m is in $d (RECONVERT_MODE=resume builds closure, cook and pak from it)"
}
resume_find() {
  local root=$1 m=$2 sc=$3 src=$4 d="" x c s
  for x in $(ls -d "$root/$m"/*/resume 2>/dev/null | LC_ALL=C sort); do [ -s "$x/RESUME" ] && d=$x; done
  [ -n "$d" ] || { echo "RESUME refused: no saved level of $m under $root"; return 26; }
  c=$(sed -n 's/^converter=//p' "$d/RESUME"); s=$(sed -n 's/^source=//p' "$d/RESUME")
  [ "$c" = "$(resume_digest conv "$sc" "$src")" ] || { echo "RESUME refused: the converter's level-changing scripts are not the ones that built the level saved in $d"; return 26; }
  [ "$s" = "$(resume_digest src "$sc" "$src")" ] || { echo "RESUME refused: the source of $m is not the one that built the level saved in $d"; return 26; }
  [ "$(sed -n 's/^umap=//p' "$d/RESUME")" = "$(_rl_sha "$d/$m.umap" | cut -c1-64)" ] && [ "$(sed -n 's/^builtdata=//p' "$d/RESUME")" = "$(_rl_sha "$d/${m}_BuiltData.uasset" | cut -c1-64)" ] || { echo "RESUME refused: the saved level in $d is damaged"; return 26; }
  echo "$d"
}
resume_apply() {
  local d=$1 lv=$2 m=$3 st=$4 f
  for f in $m.umap ${m}_BuiltData.uasset; do cmp -s "$d/$f" "$lv/$f" && continue; cp "$d/$f" "$lv/$f.tmp" && mv -f "$lv/$f.tmp" "$lv/$f" || return 26; done
  cp "$d/rebake.status" "$st" 2>/dev/null || :
}
level_put_back() {
  local bk=$1 d=$2 m=$3 f back=""
  for f in $m.umap ${m}_BuiltData.uasset; do
    [ -s "$bk/$f" ] || continue; cmp -s "$bk/$f" "$d/$f" && continue
    cp "$bk/$f" "$d/$f.tmp" && { touch -r "$bk/$f" "$d/$f.tmp" 2>/dev/null || :; } && mv -f "$d/$f.tmp" "$d/$f" && back="$back $f"
  done
  printf '%s' "$back"
}
