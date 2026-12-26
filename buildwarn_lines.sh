#!/usr/bin/env bash
# buildwarn_lines.sh <Map>_rebake.status [more status files]
# THE one place that says which build-time findings hold a map.  Prints, on one line, every finding of the LAST rebake
# run in the status file(s): all matching lines (not only the last one), leading blanks removed, duplicates dropped,
# joined with "; ".  Each FINDING is cut at BUILDWARN_ITEM characters (default 300); the line itself is never cut, so a long finding
# cannot push a later one out (2026-12-25: a 600-character cut across findings hid findings behind a long floor-node list).  Nothing printed = no finding.  The workers and
# finish scripts write that line into claims/<Map>/buildwarn; batch59_check.sh turns a non-empty buildwarn into
# "pending".  rebake.sh truncates its status at every start, so the file normally IS the last run; if a file holds
# several runs anyway (a concatenated copy), only what follows the previous "REBAKE OK|INCOMPLETE" line counts, EXCEPT an appended
# "=== repair without a bake" block (same build); and a later "<NAME>-CHECK OK" clears an earlier FAIL of that name.
# A leg that wants to hold a map prints a line containing  <NAME>-CHECK FAIL  (NAME = capitals, digits, dashes:
# PREP-CHECK, BAKE-CHECK, ACTOR-CHECK, OVERRIDE-CHECK, ...), T3D-IMPORT FAIL or VOLUME-BODIES FAIL into the status.
# For a status named <Map>_rebake.status the findings of the convert's QA are added (qa_findings.py, when installed
# next to this script): FLOORNODE-CHECK FAIL, HOLEPATCH-CHECK FAIL, LANDSCAPE-CHECK FAIL.
BUILDWARN_RE='[A-Z0-9-]+-CHECK FAIL|T3D-IMPORT FAIL|VOLUME-BODIES FAIL'
[ $# -ge 1 ] || { echo "usage: buildwarn_lines.sh <status file>..." >&2; exit 2; }
HERE="$(dirname "$(readlink -f "$0")")"
for f in "$@"; do
  [ -f "$f" ] || { echo "BUILDWARN-CHECK FAIL no status file $(basename "$f")"; continue; }
  # RUN BOUNDARY: a "REBAKE OK|INCOMPLETE" line ends a run, and a later rebake starts a new one.  A "=== repair without a bake" block
  # (kill height, volume bodies) is appended AFTER that line by the repair leg and belongs to the same build: it must not drop the
  # bake's findings (FR-Station 2026-12-26: OBJECTIVE-CHECK FAIL on line 12, REBAKE OK on line 25, four repair lines after it, no finding
  # reached buildwarn and the pak with two flag spawners went public).  VERDICT PER CHECK: a later "<NAME>-CHECK OK" clears an earlier
  # "<NAME>-CHECK FAIL" of the same name (the repair fixed it); a FAIL after the last OK of its name stays.
  awk '{ if (ended && $0 !~ /^=== repair/) { n = 0; ended = 0 } else ended = 0; buf[++n] = $0 }
       /^REBAKE (OK|INCOMPLETE)/ { ended = 1 }
       END { for (i = 1; i <= n; i++) if (match(buf[i], /[A-Z0-9-]+-CHECK (OK|FAIL)/)) { t = substr(buf[i], RSTART, RLENGTH); nm = t; sub(/ (OK|FAIL)$/, "", nm); if (t ~ / OK$/) lastok[nm] = i }
             for (i = 1; i <= n; i++) { keep = 1
               if (match(buf[i], /[A-Z0-9-]+-CHECK FAIL/)) { nm = substr(buf[i], RSTART, RLENGTH); sub(/ FAIL$/, "", nm); if ((nm in lastok) && lastok[nm] > i) keep = 0 }
               if (keep) print buf[i] } }' "$f" \
    | grep -aE "$BUILDWARN_RE" | sed 's/^[[:space:]]*//'
  # the convert's own QA (qa_findings.py: FLOORNODE-CHECK, HOLEPATCH-CHECK, LANDSCAPE-CHECK from <Map>_cqa.txt,
  # _patchnf.txt, _land.txt next to the status): its verdicts are in no rebake status, and a rebake does not repeat
  # those legs, so they are added here for every build of the map
  case "$(basename "$f")" in *_rebake.status)
    if [ -f "$HERE/qa_findings.py" ]; then
      python3 "$HERE/qa_findings.py" "$(dirname "$f")" "$(basename "$f" _rebake.status)" 2>/dev/null | grep -aE "$BUILDWARN_RE"
    fi;; esac
done | awk '!seen[$0]++' | awk -v max="${BUILDWARN_ITEM:-300}" 'NR > 1 { printf "; " } { printf "%s", substr($0, 1, max) } END { if (NR) print "" }'
exit 0
