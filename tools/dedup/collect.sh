#!/usr/bin/env bash
# collect.sh <data dir> <out dir>   - gather the inputs from the build hosts and run analyze.py.  Read only on the hosts, low
# priority, nothing written there.  Needs python3 on every host, and here an authenticated `gh`.  Settings (no defaults: host
# names do not belong in git):
#   UT_DEDUP_SSH       ssh targets that hold built paks / source records, most authoritative first
#   UT_DEDUP_ROOTS     directories searched for *.pak on each target (missing ones are skipped)
#   UT_DEDUP_SRC       source-record directories (mapsrc-out) on each target (missing ones are skipped)
#   UT_DEDUP_ORIG      <ssh target> holding the original 4.15 community paks, and UT_DEDUP_ORIG_DIRS (their directories)
#   UT_DEDUP_BASE      <ssh target>:<path of the current Linux client's base pak>
#   UT_DEDUP_REPOS     local clones of the public ut4-map-sources / ut4-mapsrc-* repos
set -euo pipefail
D="${1:?data dir}"; OUT="${2:?out dir}"; HERE="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$D" "$OUT"
: "${UT_DEDUP_SSH:?}" "${UT_DEDUP_ROOTS:?}" "${UT_DEDUP_SRC:?}" "${UT_DEDUP_ORIG:?}" "${UT_DEDUP_ORIG_DIRS:?}" "${UT_DEDUP_BASE:?}" "${UT_DEDUP_REPOS:?}"
remote() {   # remote <target> <script.py> [args]: run a local python script on a host
  local t="$1" c; c=$(base64 < "$2" | tr -d '\n'); shift 2
  ssh "$t" "nice -n19 ionice -c3 python3 -I -c \"\$(echo $c | base64 -d)\" $*"
}
for p in linux mac win; do
  gh release view "maps-$p-v2" -R ut4-hub/ut4-install --json assets -q '.assets[]|[.name,.size,.digest]|@tsv' > "$D/rel-$p.tsv"
done
i=0
for t in $UT_DEDUP_SSH; do
  i=$((i+1))
  ssh "$t" "for r in $UT_DEDUP_ROOTS; do [ -d \$r ] && nice -n19 ionice -c3 find \$r -name '*.pak' -type f -printf '%s\t%T@\t%p\n' 2>/dev/null; done; true" </dev/null > "$D/paks-$i.tsv"
  remote "$t" "$HERE/mapsrc_refs.py" "$UT_DEDUP_SRC" </dev/null > "$D/r$i.tsv"
done
python3 -I "$HERE/mapsrc_refs.py" $UT_DEDUP_REPOS > "$D/r$((i+1)).tsv"
(cd "$D" && python3 -I "$HERE/select_paks.py")
i=0
for t in $UT_DEDUP_SSH; do
  i=$((i+1))
  [ -s "$D/sel-$i.txt" ] && remote "$t" "$HERE/pak_hashes.py" - < "$D/sel-$i.txt" > "$D/h59-$i.tsv"
done
ssh "$UT_DEDUP_ORIG" "find $UT_DEDUP_ORIG_DIRS -name '*.pak' ! -path '*base415*'" </dev/null > "$D/orig.txt"
remote "$UT_DEDUP_ORIG" "$HERE/pak_hashes.py" - < "$D/orig.txt" > "$D/horig.tsv"
remote "${UT_DEDUP_BASE%%:*}" "$HERE/pak_hashes.py" "${UT_DEDUP_BASE#*:}" </dev/null > "$D/hbase.tsv"
python3 -I "$HERE/analyze.py" "$D" "$OUT"
