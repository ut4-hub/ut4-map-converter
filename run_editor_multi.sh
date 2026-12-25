#!/usr/bin/env bash
# Run several leg scripts in ONE editor start (multi_legs.py).  usage: run_editor_multi.sh PLAN [logfile]
# PLAN: json lines made by multi_legs.sh (ml_add).  Same editor, image, memory cap and low-memory retry as run_editor.sh.
# Prints the per-leg lines and one MULTI-LEG-GROUP line; the per-leg logs named in the plan are cut out of the group log.
# Exit code: 0 every leg ran or was skipped by its run rule; 1 the group ended early (a leg raised, exited non-zero, hit its stop
# rule, or the editor was killed); 2 no result at all.  The caller's own greps on the status files decide what happens next.
set -u
HERE="$(dirname "$(readlink -f "$0")")"
PLAN="$1"
LOG="${2:-$PLAN.log}"
[ -s "$PLAN" ] || { echo "MULTI-LEG-GROUP NO-PLAN $PLAN"; exit 2; }
rm -f "$PLAN.result"
MAPPORT_MULTI_PLAN="$PLAN" bash "$HERE/run_editor.sh" "$HERE/multi_legs.py" "$LOG"
python3 "$HERE/multi_legs.py" split "$LOG" "$PLAN"
python3 "$HERE/multi_legs.py" report "$PLAN"
