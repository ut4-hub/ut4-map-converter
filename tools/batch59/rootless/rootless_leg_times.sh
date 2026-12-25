#!/usr/bin/env bash
# rootless_leg_times.sh <work dir> <Map> [start epoch]      per-leg wall seconds of one map build, any host, read-only.
# A leg's end is the mtime of its log (<Map>_<leg>.log); its seconds are the gap to the previous leg's end (the
# first one to [start epoch], default: mtime of <Map>-actors.json, which the restore step writes first).
# Output: leg <TAB> end utc <TAB> seconds, in build order, then "TOTAL".  Legs re-run later (rebakes) show their LAST run.
set -u
W="${1:?work dir}"; M="${2:?map}"; cd "$W" || exit 2
t0="${3:-$(stat -c %Y "$M-actors.json" 2>/dev/null || echo 0)}"; prev=$t0; first=$t0
for f in $(ls -tr "${M}"_*.log 2>/dev/null); do
  case "$f" in "${M}"_*_*.log) : ;; esac
  e=$(stat -c %Y "$f"); [ "$e" -lt "$t0" ] && continue
  leg="${f#"${M}"_}"; leg="${leg%.log}"
  printf '%s\t%s\t%s\n' "$leg" "$(date -u -d "@$e" +%FT%TZ)" "$((e-prev))"; prev=$e
done
printf 'TOTAL\t%s\t%s\n' "$(date -u -d "@$prev" +%FT%TZ)" "$((prev-first))"
