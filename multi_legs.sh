# multi_legs.sh - shell helpers for grouped editor legs (sourced by convert_map.sh and rebake.sh).  See multi_legs.py.
#   MAPPORT_MULTI_LEGS=1 or a list "G1,G2,R1": the groups that run as one editor start (default: none).
#   ml_on G1                       0 when the group is switched on
#   ml_open G1 PLAN                start a plan (the file is emptied)
#   VAR=val ml_add NAME script.py LOG [@status=F] [@stop=FILE::REGEX] [@runif=FILE::REGEX]
#                                  add a leg: its environment is every MAPPORT_* value set when the line runs (as run_editor.sh passes it)
#   ml_run G1 PLAN LOG             run the plan in one editor start (the report goes to stdout)
#   ml_ran G1 NAME                 0 when the group ran that leg (or its run rule skipped it): the old launch line is then not run
# The old launch lines stay in the scripts, each behind "ml_ran G NAME ||": a group that is off, a leg the group did not reach, or a
# group the editor killed leaves them to run as before.  The shell's own greps after the leg stay exactly where they were.
ML_PLAN_G1=""
ml_on() { case ",${MAPPORT_MULTI_LEGS:-}," in ,1,|*",$1,"*) return 0;; esac; return 1; }
ml_open() { ML_CUR="$1"; eval "ML_PLAN_$1=\"\$2\""; : > "$2"; rm -f "$2.result"; }
ml_add() {
  local name="$1" script="$2" log="$3"; shift 3
  local plan; eval "plan=\${ML_PLAN_$ML_CUR}"
  local envs=() v
  while IFS= read -r v; do envs+=("$v"); done < <(env | grep '^MAPPORT_' | grep -v '^MAPPORT_MULTI_PLAN=')
  python3 "$SC/multi_legs.py" add "$plan" "$name" "$script" "@log=$log" "$@" "${envs[@]}"
}
ml_run() {
  local g="$1" plan="$2" log="$3"
  echo "  one editor start for group $g: $(python3 -c 'import json,sys; print(" ".join(json.loads(l)["name"] for l in open(sys.argv[1]) if l.strip()))' "$plan")"
  MAPPORT_DOCKER_NAME="${MAPPORT_DOCKER_NAME:-ut4-mapport}" bash "$SC/run_editor_multi.sh" "$plan" "$log" | sed 's/^/  /'
  local n left=""; for n in $(python3 -c 'import json,sys; print(" ".join(json.loads(l)["name"] for l in open(sys.argv[1]) if l.strip()))' "$plan"); do ml_ran "$g" "$n" || left="$left $n"; done
  # a build step that did not run is never DONE (notrun.py): every member that never ran, or ran without a done marker, leaves a line (a member that never ran also runs on its own
  # below, and its own start clears the line); the group start's own line (multi_legs) goes: its members are accounted for one by one
  if type notrun_add >/dev/null 2>&1; then
    local _a _s _r; while IFS=$'\t' read -r _a _s _r; do
      case "$_a" in add) notrun_add "$_s" "$_r";; clear) notrun_clear "$_s";; esac
    done < <(python3 "$SC/multi_legs.py" notrun "$plan")
    notrun_clear multi_legs
  fi
  [ -z "$left" ] || echo "  GROUP-FALLBACK $g: not finished in the shared editor start, each runs in its own now:$left"
  return 0
}
ml_ran() { local plan; eval "plan=\${ML_PLAN_$1:-}"; [ -n "$plan" ] && [ -f "$plan.result" ] && python3 "$SC/multi_legs.py" ran "$plan" "$2"; }
