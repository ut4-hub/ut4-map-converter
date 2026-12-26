#!/bin/bash
# relay_done.sh: one pass that ends by itself (run it by hand or from a loop every 10 minutes; no service, no crontab).
# The pipeline host holds events.log and the finished paks; the test host's daemon cannot reach it, so this script, run where both are
# reachable, carries the log and the paks the daemon asked for (routing/need_pak.tsv) across.  The paks are checked by sha256 prefix.
#
#   SRC=<ssh target of the pipeline host>  SRC_EVENTS=<path of its events.log>  SRC_PAKS=<folder of <Map>/paks/<Map>-Recovered-LinuxNoEditor.pak>
#   DST=<ssh target of the test host>      DST_HOME=<the daemon's --home folder>
#   relay_done.sh
set -u
: "${SRC:?}" "${SRC_EVENTS:?}" "${SRC_PAKS:?}" "${DST:?}" "${DST_HOME:?}"
ssh -n "$SRC" "cat '$SRC_EVENTS'" | ssh "$DST" "cat > '$DST_HOME/events.log.part' && mv '$DST_HOME/events.log.part' '$DST_HOME/events.log'" || { echo "events.log not copied" >&2; exit 1; }
need=$(ssh -n "$DST" "cat '$DST_HOME/routing/need_pak.tsv' 2>/dev/null" | awk -F'\t' 'NF>=2 && !seen[$1 FS $2]++ {print $1, $2}')
[ -z "$need" ] && { echo "events.log copied; no pak is wanted"; exit 0; }
while read -r map s12; do
  case "$map$s12" in *[!A-Za-z0-9_.-]*) echo "skipped odd name: $map $s12" >&2; continue;; esac
  ssh -n "$DST" "test -s '$DST_HOME/inbox/$map-$s12.pak'" && continue
  ssh -n "$SRC" "cat '$SRC_PAKS/$map/paks/$map-Recovered-LinuxNoEditor.pak'" | ssh "$DST" "cat > '$DST_HOME/inbox/$map-$s12.pak.part'" || { echo "copy failed: $map" >&2; continue; }
  if ssh -n "$DST" "sha256sum '$DST_HOME/inbox/$map-$s12.pak.part' | cut -c1-12 | grep -qx '$s12'"; then
    ssh -n "$DST" "mv '$DST_HOME/inbox/$map-$s12.pak.part' '$DST_HOME/inbox/$map-$s12.pak' && rm -f '$DST_HOME/routing/.need-$map-$s12'"; echo "pak copied: $map $s12"
  else
    ssh -n "$DST" "rm -f '$DST_HOME/inbox/$map-$s12.pak.part'"; echo "checksum differs, not kept: $map $s12" >&2
  fi
done <<< "$need"
