#!/usr/bin/env bash
# fp_scratch_guard.sh -- sourced by push_job_fp.sh: nothing of a map may be deleted on the lent host while a package of it exists nowhere else.
# 2026-12-26 FR-Heist+: the job's cleanup removed the laptop's SS_FR_Heist+ package, which had never been copied to the batch host (only the hand-off of a build
# that ended OK copies the content, and the result copy takes the map's recovered/ folder only).  A repair or hand-off could not be made any more.
# Rule: every file under the worker's Content/RecoveredMaps (cleared at the start of every job, so it is this map's) must be on the batch host with the same sha256
# in the map's hand-off, its recovered/ folder or the batch host's content tree; otherwise the scratch is KEPT, the job says which files, and a KEPT-<map> marker stops
# the worker's next preflight from wiping it.
# GUARD_LOOP reads "sha256  ./relative/path" lines on stdin, arguments are the directories to look in; prints the relative paths found in none of them.
GUARD_LOOP='while read -r sha rel; do rel=${rel#./}; [ -n "$rel" ] || continue; ok=0; for d in "$@"; do [ -f "$d/$rel" ] && [ "$(sha256sum "$d/$rel" | cut -c1-64)" = "$sha" ] && { ok=1; break; }; done; [ $ok = 1 ] || echo "$rel"; done'
guard_missing() { bash -c "$GUARD_LOOP" _ "$@"; }          # test entry point: list on stdin, directories as arguments
