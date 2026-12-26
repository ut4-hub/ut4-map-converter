#!/usr/bin/env bash
# handoff_fresh.sh <hand-off folder of one map> [<level sha of the Linux pak> | -] [<mtime of the Linux pak, epoch seconds> | -]
# Is the staged level the one the Linux pak was cooked from?  Exit 0 = yes (or nothing to compare), 1 = REFUSE; ONE line on stdout either way.
#   1. both level checksums known (<hand-off>/LEVEL_SHA256 and the argument): they decide, equal or not (a time cannot: a pak-only rebuild, DM-Mik14b 2026-12-26, is newer than the
#      level it was cooked from and still right).
#   2. otherwise (older paks, no checksum): <hand-off>/STAGED (the staging time) must not be older than the Linux pak's mtime by more than 60 s.
# Called by batch59_mac.sh / mac_cook_pak.sh (before a cook), by the Windows cook, by ready_record.py's gate (same rule there) and by hand.
H="${1:?hand-off folder}"; LSHA="${2:--}"; LT="${3:--}"; M=$(basename "$H")
[ -f "$H/STAGED" ] || { echo "REFUSE $M: no STAGED in the hand-off"; exit 1; }
HSHA=$(head -n 1 "$H/LEVEL_SHA256" 2>/dev/null | tr -d ' \r\n')
if [ -n "$HSHA" ] && [ "$LSHA" != - ] && [ -n "$LSHA" ]; then
  [ "$HSHA" = "$LSHA" ] && { echo "OK $M: hand-off level ${HSHA:0:12} is the level of the Linux pak"; exit 0; }
  echo "REFUSE $M: hand-off level ${HSHA:0:12} is not the level of the Linux pak (${LSHA:0:12}): stage it again from the host that built the pak"; exit 1
fi
[ "$LT" != - ] && [ -n "$LT" ] || { echo "OK $M: nothing to compare (no level checksum, no pak time)"; exit 0; }
ST=$(head -n 1 "$H/STAGED" | tr -d ' \r\n')
ts=$(python3 - "$ST" <<'PY'
import sys, calendar, time
try: print(calendar.timegm(time.strptime(sys.argv[1], "%Y-%m-%dT%H:%M:%SZ")))
except Exception: print("")
PY
)
[ -n "$ts" ] || { echo "REFUSE $M: STAGED is not a time ($ST)"; exit 1; }
if [ "$ts" -lt $(( LT - 60 )) ]; then echo "REFUSE $M: hand-off staged $ST, $(( LT - ts )) s before the Linux pak was built (no level checksum to say it is still the same level)"; exit 1; fi
echo "OK $M: hand-off staged $ST, not older than the Linux pak"; exit 0
