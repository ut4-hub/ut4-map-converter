#!/usr/bin/env bash
# merge_case_twins.sh <Content dir> [--do]: folders that differ only in case (Content/Maps + Content/maps).
# UE keeps package paths case-insensitively, a Linux disk does not: with both folders present the cook calls packages missing that
# are on disk (FR-Morbias_Gothic 14, FR-LavaGiant 1; 0 after the merge).  The files of the lower-case folder are hard-linked into the
# capitalised one (the stock spelling), then the lower-case folder becomes a symlink to it, so every spelling keeps working and an importer cannot make the twin again.
# Safe next to running builds: every path resolves at all times except for the moment between two renames; files written in
# that moment are linked over afterwards.  The old folder stays as <dir>/../.case-twin-<name>-<date> until it is removed by hand.
# A file that exists in both with different content is a CONFLICT: nothing is changed for that pair.
set -euo pipefail
C=$(cd "$1" && pwd); DO=${2:-}; OLD=$(dirname "$C")/.case-twins; n=0
link() {  # $1 from  $2 to   (relative names inside $C or absolute)
  (cd "$1" && find . -type f -print0) | while IFS= read -r -d '' f; do
    [ -e "$2/$f" ] && continue; mkdir -p "$2/$(dirname "$f")"; ln "$1/$f" "$2/$f"; done; }
while IFS=$'\t' read -r A B; do
  [ -n "$A" ] || continue; n=$((n+1))
  a=$(find "$C/$A" -type f | wc -l); b=$(find "$C/$B" -type f | wc -l); [ "$(printf '%s\n%s\n' "$A" "$B" | LC_ALL=C sort | head -1)" = "$A" ] && { K=$A; S=$B; } || { K=$B; S=$A; }
  conf=$( (cd "$C/$S" && find . -type f -print0) | while IFS= read -r -d '' f; do [ -e "$C/$K/$f" ] && ! cmp -s "$C/$K/$f" "$C/$S/$f" && echo "$f"; done || true)
  low=$( { (cd "$C/$K" && find . -type f); (cd "$C/$S" && find . -type f); } | sort -u | tr A-Z a-z | sort | uniq -d | head -5)
  echo "TWIN $K ($([ $K = $A ] && echo $a || echo $b)) <- $S ($([ $K = $A ] && echo $b || echo $a)) conflicts=$(printf '%s' "$conf" | grep -c . || true) case-only file pairs: ${low:-none}"
  [ -z "$conf" ] || { printf '%s\n' "$conf" | head -5; continue; }
  [ "$DO" = --do ] || continue
  link "$C/$S" "$C/$K"; mkdir -p "$OLD"; o="$OLD/$(echo "$S" | tr / _)-$(date -u +%Y%m%d-%H%M%S)"
  mv -T "$C/$S" "$o" && ln -s "$(basename "$K")" "$C/$S"; link "$o" "$C/$K"; echo "  merged, old folder $o"
done < <(cd "$C" && find . -type d -printf '%P\n' | awk 'length { l=tolower($0); if (l in s) print s[l] "\t" $0; else s[l]=$0 }')
echo "CASE-TWINS $([ "$DO" = --do ] && echo merged || echo found) $n"
