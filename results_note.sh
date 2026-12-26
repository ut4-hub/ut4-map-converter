#!/usr/bin/env bash
# results_note.sh <Map>_rebake.status  ->  one short note for the 10th column of batch59/results.tsv (nothing printed = nothing to note)
# A first build is never stopped by a finding (Pick's rule: a gate failure blocks the RELEASE, not the build), but the results row must show it:
#   NAV-CHECK-FAIL on_nav=2/13   the saved map has no navigation tiles at the player starts (bots cannot path; FR-SteakIsland 2026-12-26)
# Only the LAST rebake run in the file counts (as buildwarn_lines.sh).
f="${1:?status file}"; [ -f "$f" ] || exit 0
awk '{ if (ended) { n = 0; ended = 0 } buf[++n] = $0 } /^REBAKE (OK|INCOMPLETE)/ { ended = 1 } END { for (i = 1; i <= n; i++) print buf[i] }' "$f" \
  | grep -a "NAV-CHECK FAIL" | tail -1 | grep -ao "on_nav=[0-9]*/[0-9]*" | sed 's/^/NAV-CHECK-FAIL /'
exit 0
