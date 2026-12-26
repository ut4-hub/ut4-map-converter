#!/usr/bin/env bash
# install_legs.sh <host id> <commit> <file> [file...]      (host ids and their ssh targets/dirs: tools/batch59/local/hosts.local.env, not in git)
# THE ONLY WAY a leg reaches a live work dir (coordinator's rule, 2026-12-25): from a commit that is pushed to
# origin/fidelity-v4, never from a working tree.  For each file it takes the file's content AT THAT COMMIT on the host's
# clone, compiles it, import-tests it when it is pure Python (no `import unreal`), installs it into the host's work dir by
# rename, and appends one line per file to <work dir>/install.log (time, commit, file, sha256, who).
# CLONE-RUN files (they run from the host's clone, not from the work dir): ready_record.py batch59_worker.sh
# batch59_worker_remote.sh batch59_remote_lib.sh build_from_mapsrc.sh mapsrc.py stage_handoff.sh map_aliases.json map_name_ok.sh, 
# same rule (commit on origin/fidelity-v4, compile, RIDES ALONG + INSTALL_ACK, install.log), target = the CLONE's copy at the same
# repo path.  The clone's checkout is never touched otherwise (no checkout, no reset).  A host with H_<id>_BUNDLE=1 has no repository checkout:
# INSTALL_CLONE_DEST=<dir> names where its clone-run files live, else they are refused there.
# install_legs.sh <host> --status    EVERYTHING that runs on the host against the tip (origin/fidelity-v4): the work dir (also tools/batch59 scripts), its auto/ folder,
# the check loop's folders (H_<id>_CHECKDIRS), the clone-run files, and SECOND COPIES (twins) of clone-run files in the work dir / check folders; every script the tip's
# convert_map.sh / rebake.sh / batch59_check.sh call that is missing.  One line per difference, then ONE total line "SCRIPT-DRIFT <host id> <n> files: ...".  Read-only.
# The work is tools/batch59/script_drift.py (taken from the commit being compared, run on the host); the same script runs hourly from watch.sh.
# Only the clone's copy of a clone-run file is valid.  Installing one replaces its twin in the work dir / check folders by the same version (the old twin is kept as
# <name>.old-<date>), because some callers find the work dir's copy first (batch59_push_job.sh, level_b.sh).
# (the check folders travel as ONE argument joined by ":": ssh gives the remote shell one command line, a space would split it)
# H_<id>_CLONE_RUN=<dir> in hosts.local.env: where the host's clone-run files live (INSTALL_CLONE_DEST overrides it); H_<id>_CHECKDIRS="<dir> ...": the check loop's folders.
# INSTALL_DEST=<dir> installs into another live dir of that host instead of the work dir (the checker's dir).
# LOCAL FILES (hosts.local.env, lanes.conf, hosts.conf of tools/batch59/local/: real hosts, not in git, so outside the commit check): an install copies the ones the host lacks
# to <work dir>/local/ and <clone>/tools/batch59/local/ of the host and prints the sha256 of each; install_legs.sh <host> --local copies only them, also over older ones.  The scripts
# find them there; a host that still has the old files beside the scripts (auto/lanes.conf, auto/hosts.conf) keeps working until they are removed.
# A dependency goes BEFORE its importer on the command line (files are installed in the order given); if any file fails
# its checks NOTHING is installed.  Run it from the Mac; it does everything on the host over ssh.
set -euo pipefail
_HD="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; for _p in "$_HD" "$_HD/.." "$_HD/../.." "$_HD/../../.."; do [ -f "$_p/hostenv.sh" ] && { . "$_p/hostenv.sh"; break; }; done; type hostenv_need >/dev/null 2>&1 || { echo "$0: hostenv.sh not found next to the scripts" >&2; exit 78; }
hostenv_need
H="${1:?host id (see hosts.local.env)}"; MODE=install; [ "${2:-}" = "--status" ] && MODE=status; [ "${2:-}" = "--local" ] && MODE=local
if [ "$MODE" = install ]; then C="${2:?commit}"; shift 2; [ $# -ge 1 ] || { echo "no files"; exit 2; }; else shift 2; C=origin/fidelity-v4; fi
SSH=$(hostenv_var "$H" SSH); CLONE=$(hostenv_var "$H" CLONE); W=$(hostenv_var "$H" WORK); BUNDLE=$(hostenv_var "$H" BUNDLE)
[ -n "$SSH" ] && [ -n "$CLONE" ] && [ -n "$W" ] || { echo "unknown host id '$H': no H_<id>_SSH / _CLONE / _WORK in $HOSTENV_DIR/hosts.local.env"; exit 2; }
[ -n "${INSTALL_CLONE:-}" ] && CLONE="$INSTALL_CLONE"      # test hook: another clone (test_install_legs.sh)
[ -n "${INSTALL_DEST:-}" ] && W="$INSTALL_DEST"   # another live dir on that host (e.g. host-b /mnt/nvme/ut4/mapport/batch59check)
# the local files (not in git) go to the host beside the legs; output: one line per file and place with its sha256 (the remote one is verified)
local_keys() { grep -v "^[[:space:]]*\(#\|$\)" "$1" | sed "s/[=	].*//" | sort -u; }
copy_local() {
  local cur lack f d sum rsum places="$W/local" scr
  [ -n "${CLONE_RUN_DEST:-}" ] && places="$places $CLONE_RUN_DEST/tools/batch59/local"
  scr='mkdir -p "$1" && cat > "$1/.$2.new" && chmod 600 "$1/.$2.new" && mv "$1/.$2.new" "$1/$2" && sha256sum "$1/$2"'
  for f in hosts.local.env lanes.conf hosts.conf; do
    [ -f "$HOSTENV_DIR/$f" ] || { [ "$f" = hosts.local.env ] && { echo "REFUSED: $HOSTENV_DIR/hosts.local.env is missing"; exit 2; }; continue; }
    sum=$({ shasum -a 256 "$HOSTENV_DIR/$f" 2>/dev/null || sha256sum "$HOSTENV_DIR/$f"; } | cut -c1-64)
    for d in $places; do
      # an install never overwrites a host's own local file (2026-12-26: settings added on two hosts were lost that way); --local copies on purpose, but refuses
      # while the host's file has a setting (first word up to = or a tab) that the master copy lacks
      cur=$(mktemp); ssh "$SSH" "bash -c $(printf %q 'cat "$1/$2" 2>/dev/null || true') _ $(printf %q "$d") $(printf %q "$f")" < /dev/null > "$cur"
      if [ -s "$cur" ] && ! cmp -s "$cur" "$HOSTENV_DIR/$f"; then
        lack=$(comm -23 <(local_keys "$cur") <(local_keys "$HOSTENV_DIR/$f") | tr '\n' ' ')
        if [ "$MODE" != local ]; then echo "local file $f KEPT on the host ($d): it differs from the master${lack:+; the master lacks: $lack}"; rm -f "$cur"; continue; fi
        [ -z "$lack" ] || { rm -f "$cur"; echo "REFUSED: $d/$f on the host has settings the master copy lacks: $lack(add them to $HOSTENV_DIR/$f first)"; exit 9; }
      fi; rm -f "$cur"
      rsum=$(ssh "$SSH" "bash -c $(printf %q "$scr") _ $(printf %q "$d") $(printf %q "$f")" < "$HOSTENV_DIR/$f" | cut -c1-64)
      [ "$rsum" = "$sum" ] && echo "local file $f -> $d/$f sha256 $sum" || { echo "REFUSED: local file $f differs on the host after the copy ($d)"; exit 9; }
    done
  done
}
# the commit is resolved HERE, to a full hash: a name like HEAD would otherwise be resolved by the host's clone, whose
# HEAD is some old commit (2026-12-25: "HEAD" installed a stale rebake.sh for 14 s)
[ "$MODE" = status ] && { git fetch -q origin; C=origin/fidelity-v4; }
C=$(git rev-parse --verify "$C^{commit}") || { echo "REFUSED: cannot resolve the commit locally"; exit 2; }
WHO="${INSTALL_WHO:-$(whoami)}"
# REGRESSION GATE (level A): nothing is installed from a commit whose level-A regression set has not passed.  A stamp
# $REGRESS_STAMPS/<commit>.A (default ~/.cache/ut4-regress) means it did; without one the set is run HERE on the commit's own files
# (git archive, about a minute, offline) and the stamp is written on a pass.  A failing set refuses the install.
# REGRESS_OVERRIDE="<reason>" installs anyway: the reason goes to $REGRESS_STAMPS/override.log, to install.log (the who column) and to stdout.
# (clean environment: this script has the real host ids exported, and the tests' example ids must not be overridden by them)
# REGRESS_INNER=1 is set by run_regress.py for the install tests it runs itself (no recursion); it is not an override for real installs.
if [ "$MODE" = install ] && [ -z "${REGRESS_INNER:-}" ]; then
  STAMPS="${REGRESS_STAMPS:-$HOME/.cache/ut4-regress}"; mkdir -p "$STAMPS"
  if [ ! -f "$STAMPS/$C.A" ]; then
    RT=$(mktemp -d); git archive "$C" | tar -x -C "$RT"
    # a commit with folders (runtime.sh) is tested in its flat run folder, an older one as it lies; clean RT/flat is a new folder beside the archive
    RUNDIR="$RT"; if [ -f "$RT/runtime.sh" ]; then RUNDIR=$(mktemp -d)/flat; bash "$RT/runtime.sh" "$RUNDIR" "$RT" > "$RT/runtime.out" 2>&1 || { echo "REFUSED: the flat run folder of ${C:0:10} cannot be built: $(tail -2 "$RT/runtime.out")"; rm -rf "$RT"; exit 8; }; fi
    if [ -f "$RUNDIR/tools/batch59/regress/run_regress.py" ] && (cd "$RUNDIR" && env -i HOME="$HOME" PATH="$PATH" TMPDIR="${TMPDIR:-/tmp}" LANG="${LANG:-C}" REGRESS_INNER=1 python3 tools/batch59/regress/run_regress.py > "$RT/regress.out" 2>&1); then
      date -u +%FT%TZ > "$STAMPS/$C.A"; echo "regression level A passed for ${C:0:10} ($(tail -1 "$RT/regress.out"))"
    elif [ -n "${REGRESS_OVERRIDE:-}" ]; then
      printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "${C:0:10}" "$WHO" "$REGRESS_OVERRIDE" >> "$STAMPS/override.log"
      WHO="$WHO [REGRESS-OVERRIDE: ${REGRESS_OVERRIDE:0:80}]"; echo "WARNING: regression level A NOT passed for ${C:0:10}; installing on override: $REGRESS_OVERRIDE"
    else
      echo "REFUSED: regression level A did not pass for ${C:0:10} (or the commit has no regress set):"; { grep -E '^FAIL|level A' "$RT/regress.out" 2>/dev/null | head -8; } || true; rm -rf "$RT"
      echo "fix it, or install on purpose with REGRESS_OVERRIDE=\"<reason>\" (logged)"; exit 8
    fi
    rm -rf "$RT"; [ "$RUNDIR" = "$RT" ] || rm -rf "$(dirname "$RUNDIR")"
  fi
fi
# host-d has no clone with access to the repository: the pushed branch travels as a git bundle into a private repository
# there (its "origin"), so that the checks below run on the same history as on the other hosts
CLONE_RUN_DEST="${INSTALL_CLONE_DEST:-$(hostenv_var "$H" CLONE_RUN)}"; [ -z "$CLONE_RUN_DEST" ] && [ -z "$BUNDLE" ] && CLONE_RUN_DEST="$CLONE"
CHECKDIRS="${INSTALL_CHECKDIRS:-$(hostenv_var "$H" CHECKDIRS)}"
[ "$MODE" = local ] && { copy_local; exit 0; }
if [ "$MODE" = install ]; then for f in "$@"; do
  case "$(basename "$f")" in ready_record.py|batch59_worker.sh|batch59_worker_remote.sh|batch59_remote_lib.sh|build_from_mapsrc.sh|mapsrc.py|stage_handoff.sh|map_aliases.json|map_name_ok.sh)
    [ -n "$CLONE_RUN_DEST" ] || { echo "REFUSED: $f runs from the clone and $H has no clone destination (set INSTALL_CLONE_DEST)"; exit 2; };; esac
done; fi
if [ -n "$BUNDLE" ]; then
  git fetch -q origin; BT=$(mktemp -d); git bundle create -q "$BT/b" refs/remotes/origin/fidelity-v4
  ssh "$SSH" "bash -c 'set -e; mkdir -p $CLONE; cd $CLONE; [ -d .git ] || { git init -q; git remote add origin $CLONE/origin.bundle; git config remote.origin.fetch +refs/remotes/origin/fidelity-v4:refs/remotes/origin/fidelity-v4; }; cat > origin.bundle.new; mv origin.bundle.new origin.bundle'" < "$BT/b"; rm -rf "$BT"
fi
if [ "$MODE" = status ]; then
  # the comparison runs ON the host (script_drift.py of the commit that is compared goes over ssh as the program text)
  CA=(); for d in $CHECKDIRS; do CA+=(--check-dir "$d"); done
  echo "== $H: $W against origin/fidelity-v4 ${C:0:10}"
  { ssh "$SSH" "cd $(printf %q "$CLONE") && git fetch -q origin 2>/dev/null; python3 - --clone $(printf %q "$CLONE") --work $(printf %q "$W") --ref $(printf %q "$C") --host $(printf %q "$H") ${CLONE_RUN_DEST:+--clone-run $(printf %q "$CLONE_RUN_DEST")} $( [ ${#CA[@]} -gt 0 ] && printf '%q ' "${CA[@]}")" \
      < <(git show "$C:tools/batch59/script_drift.py") ; } 2>&1 || true
  [ -n "$CLONE_RUN_DEST" ] || echo "NOTE clone-run files not checked: no clone destination for $H (set H_<id>_CLONE_RUN in hosts.local.env)"
  exit 0
fi
INSTALL_ACK=$(printf %s "${INSTALL_ACK:-}" | tr -s " \n" ",")      # spaces would become extra file arguments on the other side
ssh "$SSH" "bash -s -- $(printf '%q ' "$CLONE" "$W" "$C" "$WHO" "${INSTALL_ACK:-none}" "${CLONE_RUN_DEST:--}" "$W${CHECKDIRS:+:$(printf %s "$CHECKDIRS" | tr -s " " ":")}" "$@")" <<'REMOTE'
set -euo pipefail
CLONE=$1; W=$2; C=$3; WHO=$4; ACK=$5; CD=$6; TWD=$(printf %s "$7" | tr ":" " "); [ "$CD" = - ] && CD=""; shift 7
cd "$CLONE"; git fetch -q origin
git merge-base --is-ancestor "$C" origin/fidelity-v4 || { echo "REFUSED: $C is not on origin/fidelity-v4 (commit and push first)"; exit 3; }
FULL=$(git rev-parse "$C"); T=$(mktemp -d "$W/.install.XXXXXX"); trap 'rm -rf "$T"' EXIT
# where a file lives in the work dir: flat, except the gate suite, which keeps its gates/ subdirectory
live_name() { case "$1" in gates/*) echo "$1";; *) basename "$1";; esac; }
# a file may be named by its bare name (the flat run folder's name) or by its repository path; at a commit with folders (runtime.sh) the bare name is looked up
# in those folders.  repo_path <commit> <name|path> prints the repository path at that commit, nothing when there is none or it is ambiguous.
repo_path() {
  local c=$1 f=$2 fl h n
  git cat-file -e "$c:$f" 2>/dev/null && { echo "$f"; return 0; }
  case "$f" in */*) return 1;; esac
  fl=$(git show "$c:runtime.sh" 2>/dev/null | sed -n 's/^FOLDERS="\(.*\)"$/\1/p'); h=""; n=0
  for d in $fl; do git cat-file -e "$c:$d/$f" 2>/dev/null && { h="$d/$f"; n=$((n+1)); }; done
  [ "$n" = 1 ] && { echo "$h"; return 0; }; return 1
}
# the content of a file at an older commit, wherever it lay then (its path of today, or the bare name at the top level before the folders)
blob_at() { local p; p=$(repo_path "$1" "$2" || repo_path "$1" "$(basename "$2")") || return 1; git show "$1:$p"; }
# clone-run files install into the clone (CD) at the same repo path, everything else into the work dir
is_clone_run() { case "$(basename "$1")" in ready_record.py|batch59_worker.sh|batch59_worker_remote.sh|batch59_remote_lib.sh|build_from_mapsrc.sh|mapsrc.py|stage_handoff.sh|map_aliases.json|map_name_ok.sh) return 0;; *) return 1;; esac; }
dest_of() { if is_clone_run "$1"; then echo "$CD/$(basename "$1")"; else echo "$W/$(live_name "$1")"; fi; }
ARGS=(); for f in "$@"; do p=$(repo_path "$FULL" "$f") || { echo "REFUSED: $f not in $C"; exit 4; }; ARGS+=("$p"); done; set -- "${ARGS[@]}"
for f in "$@"; do is_clone_run "$f" && [ -z "$CD" ] && { echo "REFUSED: $f runs from the clone and this host has no clone destination (set INSTALL_CLONE_DEST)"; exit 2; }; done
for f in "$@"; do
  mkdir -p "$T/$(dirname "$(live_name "$f")")"; git show "$FULL:$f" > "$T/$(live_name "$f")" || { echo "REFUSED: $f not in $C"; exit 4; }
  case "$f" in
    *.py) python3 -m py_compile "$T/$(live_name "$f")" || { echo "REFUSED: $f does not compile"; exit 5; };;
    *.sh) bash -n "$T/$(live_name "$f")" || { echo "REFUSED: $f has a shell syntax error"; exit 5; };;
  esac
done
# import smoke test for pure-Python modules, against the staged set first and the live work dir second
for f in "$@"; do
  case "$f" in *.py) if ! grep -qE '^\s*(import|from) ([A-Za-z_., ]*[ ,])?unreal' "$T/$(live_name "$f")"; then
      (cd "$T" && PYTHONPATH="$T:$W" python3 -I -c "import importlib.util,sys; sys.path[:0]=['$T','$W','${CD:-$W}','$T/tools/batch59/auto','$W/auto']; s=importlib.util.spec_from_file_location('m','$T/$(live_name "$f")'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)" >/dev/null 2>"$T/err") \
        || { if grep -q "SystemExit\|usage\|argv" "$T/err"; then :; else echo "REFUSED: $f fails to import: $(tail -1 "$T/err")"; exit 6; fi; }
    else   # editor leg: every non-unreal module it imports at top level must exist in the staged set or the work dir
      for m in $(grep -E '^(import [A-Za-z_][A-Za-z0-9_.]*( as [A-Za-z_][A-Za-z0-9_]*)?(, *[A-Za-z_][A-Za-z0-9_.]*)* *(#.*)?$|from [A-Za-z_][A-Za-z0-9_.]* import )' "$T/$(live_name "$f")" | awk '{print $2}' | cut -d. -f1 | tr -d ',' | sort -u); do   # real import statements only (a docstring line starting with "from the ..." is not one)
        [ "$m" = unreal ] && continue
        python3 -c "import $m" 2>/dev/null || [ -f "$T/$m.py" ] || [ -f "$W/$m.py" ] || [ -f "$T/$(dirname "$f")/$m.py" ] || [ -f "$W/$(dirname "$f")/$m.py" ] || { echo "REFUSED: $f imports $m, which is neither staged nor in $W"; exit 6; }
      done
    fi;; esac
done
# what else rides along: every commit that touched the file between the version that is live and the one being installed
# (an unproven hunk of another agent in the same file would go live with it: read this list BEFORE relying on the install)
for f in "$@"; do
  b=$(live_name "$f"); lp=$(dest_of "$f"); [ -f "$lp" ] || continue; live=$(sha1sum "$lp" | cut -d' ' -f1); base=""
  for c in $(git log --format=%H -40 "$FULL" -- "$f" "$(basename "$f")"); do [ "$(blob_at "$c" "$f" | sha1sum | cut -d' ' -f1)" = "$live" ] && { base=$c; break; }; done
  if [ -z "$base" ]; then echo "NOTE $b: the live copy matches none of the last 40 commits of this file (hand-edited or older)";
  elif [ "$base" != "$(git log --format=%H -1 "$FULL" -- "$f" "$(basename "$f")")" ]; then echo "RIDES ALONG in $b since the live version ${base:0:8}:"; git log --format='   %h %s' "$base..$FULL" -- "$f" "$(basename "$f")" | cut -c1-150
    # more than one commit = somebody else's change may be in the file: the caller must name every one of them in
    # INSTALL_ACK (comma/space separated short hashes) to show the list was read; a single commit needs no ack
    n=0; miss=""; for h in $(git log --format=%h "$base..$FULL" -- "$f" "$(basename "$f")"); do n=$((n+1)); case " $(printf '%s' "$ACK" | tr ',' ' ') " in *" $h "*) ;; *) miss="$miss $h";; esac; done
    [ $n -le 1 ] || [ -z "$miss" ] || { echo "REFUSED: $b carries $n commits since its live version; acknowledge each with INSTALL_ACK (missing:$miss)"; exit 7; }
  fi
done
# LANES THAT RUN NOW (a lane ends itself when its scripts are replaced and the host's watcher is meant to start it again; on one host it did not and the lane stood still for 23 minutes):
# the start line of every running phase 3 lane (arguments, directory, environment of its process; own user, read from /proc, mode 600) is saved to <work>/batch59/auto-lanes/restart-p<n>.sh BEFORE the
# install; at the end the install waits up to INSTALL_LANE_WAIT_S (300) for each of them to run again, starts it from that file when it does not (not when its stop file p<n>.stop exists), and fails loudly
# (exit 12) when it is still not running.  A lane that was not running before the install is not touched.
LANES_BEFORE=""; LD="$W/batch59/auto-lanes"
# the lane processes of this host: bash p3lane.sh <host> <n> start|run.  A job of the lane is a child with the same command line, not another lane: the roots are the ones whose parent is none of them.
lane_roots() { ps -u "$(id -u)" -o pid=,ppid=,args= | awk -v want="${1:-}" '$3 ~ /bash$/ && $4 ~ /p3lane\.sh$/ && ($NF=="start"||$NF=="run") {pid[NR]=$1; par[NR]=$2; num[NR]=$6; all[$1]=1} END {for (i in pid) if (!(par[i] in all) && (want=="" || num[i]==want)) print pid[i] " " num[i]}'; }
while read -r lp ln; do
  [ -n "${lp:-}" ] || continue
  mkdir -p "$LD"; rs="$LD/restart-p$ln.sh"
  { echo "#!/usr/bin/env bash"; echo "# written by install_legs.sh $(date -u +%FT%TZ) from the running lane process $lp"; echo "cd $(printf %q "$(readlink /proc/$lp/cwd)")"
    tr '\0' '\n' < /proc/$lp/environ 2>/dev/null | grep -E '^[A-Za-z_][A-Za-z0-9_]*=' | grep -vE '^(_|SHLVL|OLDPWD|PWD|SSH_[A-Z_]*|XDG_[A-Z_]*|TERM|DISPLAY)=' | while IFS= read -r kv; do printf 'export %s=%q\n' "${kv%%=*}" "${kv#*=}"; done
    printf 'exec nohup %s </dev/null >> %q 2>&1\n' "$(tr '\0' '\n' < /proc/$lp/cmdline | while IFS= read -r w; do printf '%q ' "$w"; done)" "$LD/restart-p$ln.out"; } > "$rs.new" && chmod 600 "$rs.new" && mv "$rs.new" "$rs"
  LANES_BEFORE="$LANES_BEFORE $ln:$lp"
done < <(lane_roots)
# a job copies the scripts at its start (job_scripts.sh) under the shared side of this lock: it gets the set before or after this install, never a mixture
if command -v flock >/dev/null 2>&1; then exec 8> "$W/.scripts.lock"; flock -w 120 8 || { echo "REFUSED: a job has been copying the scripts for 2 minutes ($W/.scripts.lock)"; exit 10; }; fi
for f in "$@"; do
  b=$(live_name "$f"); dst=$(dest_of "$f"); is_clone_run "$f" && b="clone:$f"; mkdir -p "$(dirname "$dst")"; [ -f "$dst" ] && chmod --reference="$dst" "$T/$(live_name "$f")" 2>/dev/null || true
  cp "$T/$(live_name "$f")" "$dst.new.$$"; mv "$dst.new.$$" "$dst"
  printf '%s\t%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "${FULL:0:10}" "$b" "$(sha256sum "$dst" | cut -c1-16)" "$WHO" >> "$W/install.log"
  echo "installed $b @ ${FULL:0:10}"
  if is_clone_run "$f"; then      # the twin: a second copy of a clone-run file in the work dir / a check folder is replaced by the same version, the old one kept under a name
    for td in $TWD; do tw="$td/$(basename "$f")"
      [ -f "$tw" ] && [ "$tw" != "$dst" ] && ! cmp -s "$tw" "$dst" || continue
      mv "$tw" "$tw.old-$(date -u +%Y%m%d%H%M%S)"; cp "$dst" "$tw.new.$$"; mv "$tw.new.$$" "$tw"
      printf '%s\t%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "${FULL:0:10}" "twin:$tw" "$(sha256sum "$tw" | cut -c1-16)" "$WHO" >> "$W/install.log"
      echo "twin of $b replaced: $tw (the old one kept as $(basename "$tw").old-*)"
    done
  fi
done
# one complete hand-off with what is installed now (every file can be fine and the path between them broken); the lock goes first, the test takes its shared side
if command -v flock >/dev/null 2>&1; then exec 8>&-; fi
if ! git cat-file -e "$FULL:tools/batch59/handoff_selftest.sh" 2>/dev/null; then echo "NOTE no hand-off test in this commit"
elif [ -n "$CD" ] && [ -f "$CD/stage_handoff.sh" ] && [ -f "$W/job_scripts.sh" ]; then
  git show "$FULL:tools/batch59/handoff_selftest.sh" > "$T/handoff_selftest.sh"
  bash "$T/handoff_selftest.sh" "$W" "$CD" || { echo "INSTALLED, BUT THE HAND-OFF IS BROKEN ON THIS HOST: every build from now on has no Windows/Mac hand-off.  Fix or put the old files back now."; exit 11; }
else echo "NOTE no hand-off test here (no clone destination or no job_scripts.sh in $W)"; fi
# the lanes that ran before must run again (see above).  A lane that is still busy with its job runs the old files until the job ends (then it ends itself and the host's watcher starts it again):
# its old process is waited for, and no second copy is started beside it; "back" means a lane process with another pid than before.
lane_pids() { lane_roots "$1" | awk '{print $1}'; }
for lpn in $LANES_BEFORE; do
  ln=${lpn%%:*}; old=${lpn#*:}; t=0; w="${INSTALL_LANE_WAIT_S:-300}"
  while :; do
    new=$(lane_pids "$ln" | grep -vx "$old" | head -1 || true); [ -n "$new" ] && break
    [ -f "$LD/p$ln.stop" ] && break; [ $t -ge "$w" ] && break; sleep 5; t=$((t+5))
  done
  if [ -n "$new" ]; then echo "lane p$ln runs again (pid $new, after ${t}s)"; continue; fi
  [ -f "$LD/p$ln.stop" ] && { echo "lane p$ln is stopped on purpose (stop file): not started"; continue; }
  if lane_pids "$ln" | grep -qx "$old" || false; then echo "NOTE lane p$ln (pid $old) is still busy with its job and runs the OLD files; it ends after the job and the watcher starts it again: check it (lane_pids p$ln) when the job is over; restart line: $LD/restart-p$ln.sh"; continue; fi
  echo "lane p$ln did not come back within ${w}s: starting it from $LD/restart-p$ln.sh"; ( setsid bash "$LD/restart-p$ln.sh" >/dev/null 2>&1 < /dev/null & ); sleep 15
  [ -n "$(lane_pids "$ln" | head -1 || true)" ] && echo "lane p$ln runs again (started by the install)" || { echo "LANE p$ln IS NOT RUNNING after the install and could not be started: start it by hand ($LD/restart-p$ln.sh)"; LANE_FAIL=1; }
done
[ -z "${LANE_FAIL:-}" ] || exit 12
REMOTE
copy_local
