# batch59_notjudged.sh: source it.  "The client died, the map was not judged" - decision logic shared by batch59_check.sh
# (pure shell, no client; `bash test_notjudged.sh`).  On the Intel integrated GPUs of the check hosts the client itself can
# grow to the container's memory cap within minutes on ANY map, stock maps included, and it sometimes crashes before a
# map is loaded: neither says anything about the map.  Such a run is neither a FAIL nor a PASS.
#
# notjudged_kind <view.log of the last try> <loaded 0|n> [client stdout.log]     prints the kind, or nothing when the run can be judged:
#     client-oom      ut4view.sh reported "oom=true" (docker's OOMKilled of the client container: the memory cap)
#     client-crash    the map never loaded and the client ended on a signal (rc 139 / 134 / 137 without oom) - after the
#                     checker's own retry of a run that did not load
# client_bug <client stdout.log>   prints the known CLIENT bug the log ends in, or nothing.  Counted as "not judged" whenever
#     it happens, also after the map loaded and in the last seconds of a match:
#     issue9   "Assertion failed: !bPostEvaluatingAnimation" (SkeletalMeshComponent.cpp; ut4-hub/UnrealTournament#9)
client_bug() { grep -aqE 'Assertion failed: !bPostEvaluatingAnimation' "$1" 2>/dev/null && echo issue9; return 0; }
# notjudged_decide <kind> <earlier not-judged runs of this map> [max, default NOTJUDGED_MAX or 3]
#     prints "retry\t<n>"            n = the new count: no record is written, the queue entry stays, results line
#                                    "NOTJUDGED <kind>"
#         or "pending\t<reason>"     the max-th run in a row: the map goes pending with a reason that says it is not a
#                                    map verdict (somebody must look; the count starts again)
notjudged_kind() {
  local log="$1" loaded="${2:-0}" line rc
  line=$(grep -a '^\[ut4view\] client rc=' "$log" 2>/dev/null | tail -1)
  case "$line" in *" oom=true"*) echo client-oom; return;; esac
  rc=$(printf '%s\n' "$line" | sed -n 's/.*client rc=\([0-9]*\).*/\1/p')
  if [ -n "${rc:-}" ] && [ "$rc" != 0 ] && [ -n "$(client_bug "${3:-}")" ]; then echo client-bug; return; fi
  if [ "${loaded:-0}" = 0 ]; then case "$rc" in 139|134|137) echo client-crash;; esac; fi
}
notjudged_decide() {
  local kind="$1" seen="${2:-0}" max="${3:-${NOTJUDGED_MAX:-3}}" n why
  case "$seen" in ''|*[!0-9]*) seen=0;; esac; n=$((seen + 1))
  if [ "$n" -lt "$max" ]; then printf 'retry\t%s\n' "$n"; return; fi
  case "$kind" in client-oom) why="client killed for memory during the check";; client-bug) why="client crashed on a known client bug (UnrealTournament#9)";; *) why="client crashed before the map loaded";; esac
  printf 'pending\t%s, %s times in a row (not a map verdict)\n' "$why" "$n"
}
