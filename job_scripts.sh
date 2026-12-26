# job_scripts.sh (sourced): a build job's own copy of the scripts.
# job_scripts_make <live work dir> <clone> <target>: <target>/work = the scripts of the work dir (*.py *.sh, gates/, local/, auto/, class_registry.json),
# <target>/clone = the files that run from the clone (top level, tools/batch59/local).  An install that goes live while a job runs is for the next job:
# until 2026-12-26 a running build took the new version of every later step.  The copy is taken under the shared side of the installer's lock
# (.scripts.lock), into a new folder that replaces the previous job's by rename; a worker id has one job at a time, so its old copy is unused.
# <target>/COMMIT = the last install this copy contains.  2-5 MB per lane, no growth.  Must lie under the data volume: the editor container reads it.
job_scripts_make() {
  local w="$1" c="$2" t="$3" n; n="$t.new.$$"
  rm -rf "$n"; mkdir -p "$n/work" "$n/clone/tools/batch59" || return 1
  ( if command -v flock >/dev/null 2>&1; then exec 8> "$w/.scripts.lock"; flock -s -w 300 8 || exit 1; fi
    cp -p "$w"/*.py "$w"/*.sh "$n/work/" || exit 1
    for f in gates local auto class_registry.json; do [ ! -e "$w/$f" ] || cp -rp "$w/$f" "$n/work/" || exit 1; done
    cp -p "$c"/*.py "$c"/*.sh "$n/clone/" || exit 1
    for f in "$c"/*.json; do [ ! -f "$f" ] || cp -p "$f" "$n/clone/" || exit 1; done
    [ ! -d "$c/tools/batch59/local" ] || cp -rp "$c/tools/batch59/local" "$n/clone/tools/batch59/" || exit 1
    tail -n 1 "$w/install.log" 2>/dev/null | cut -f2 > "$n/COMMIT"; exit 0 ) || { rm -rf "$n"; return 1; }
  rm -rf "$t" && mv "$n" "$t"
}
