#!/usr/bin/env bash
# fp_sync.sh <worker id> [--commit C] [--force]     bring a lent worker's script set (work-mapport/ and the clone-run files of its clone) to ONE commit of origin/fidelity-v4.
#   Without --commit: the commit the queue host last installed (last line of its work-mapport/install.log).  Same commit as the lane's own install.log = nothing to do (exit 0).
#   The commit's top-level *.py/*.sh/*.json and gates/ (of its flat run folder, runtime.sh, when it has folders) are staged inside the worker folder, checked there (python compiles, bash -n, every module-level import
#   resolves: fp_import_check.py), and only then moved live by rename under the scripts lock.  A failed check installs NOTHING (exit 3 = a module is missing
#   from the set: the lane must stop and alert).  Refuses while a job of the worker runs (exit 4).  install.log gets one line per changed file plus a marker line:
#   the last line's second column is the installed commit (job_scripts.sh reads it).  Env: FP_SSH, FP_BASE, BH_SSH, BD.  Exit 0 ok, 1 error, 3 missing module, 4 busy.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"; REPO="$(cd "$HERE/../../.." && pwd)"
WID="${1:?worker id}"; shift; C=""; FORCE=0
while [ $# -gt 0 ]; do case "$1" in --commit) C="$2"; shift 2;; --force) FORCE=1; shift;; *) echo "unknown $1"; exit 1;; esac; done
: "${FP_SSH:?FP_SSH not set}" "${FP_BASE:?FP_BASE not set}"; WB="$FP_BASE/w$WID"; BD="${BD:-/mnt/nvme/ut4/mapport}"
SSHO=(-o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=3)
fp() { ssh "${SSHO[@]}" -n "$FP_SSH" "bash -c $(printf %q "$1")" 2>/dev/null; }
cd "$REPO" || exit 1; git fetch -q origin 2>/dev/null || true
if [ -z "$C" ]; then
  : "${BH_SSH:?BH_SSH not set}"
  C=$(ssh "${SSHO[@]}" -n "$BH_SSH" "tail -n 1 '$BD/work-mapport/install.log' 2>/dev/null | cut -f2" 2>/dev/null | tail -n 1)
  [ -n "$C" ] || { echo "cannot read the queue host's installed commit"; exit 1; }
fi
FULL=$(git rev-parse --verify "$C^{commit}" 2>/dev/null) || { echo "unknown commit $C"; exit 1; }
git merge-base --is-ancestor "$FULL" origin/fidelity-v4 || { echo "REFUSED: ${FULL:0:10} is not on origin/fidelity-v4"; exit 1; }
have=$(fp "grep -a '(sync: ' '$WB/work-mapport/install.log' 2>/dev/null | tail -n 1 | cut -f2" | tail -n 1)
if [ "$FORCE" = 0 ] && [ -n "$have" ] && [ "${FULL:0:${#have}}" = "$have" ]; then echo "in sync at ${have}"; exit 0; fi
# busy: a job of this worker (a push job process on this Mac, or a container of the worker on the laptop) = never install under it
JP="${TMPDIR:-/tmp}/fp-job-w$WID.pid"; if [ -f "$JP" ] && kill -0 "$(cat "$JP")" 2>/dev/null; then echo "BUSY: a job of worker $WID runs"; exit 4; fi
[ -z "$(fp "docker ps --format '{{.Names}}' | grep -E -- '-w$WID\$'")" ] || { echo "BUSY: a container of worker $WID runs"; exit 4; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
if git cat-file -e "$FULL:runtime.sh" 2>/dev/null; then      # a commit with folders: the set is the top level of its flat run folder (runtime.sh), as on every host
  RA=$(mktemp -d); RFD=$(mktemp -d); git archive "$FULL" | tar -x -C "$RA" || { echo "git archive failed"; exit 1; }
  bash "$RA/runtime.sh" "$RFD/flat" "$RA" >/dev/null || { echo "the flat run folder cannot be built"; exit 1; }
  (cd "$RFD/flat" && tar cf - $(ls -p | grep -v / | grep -E '\.(py|sh|json)$') gates) | tar -x -C "$T" || { echo "flat run folder copy failed"; exit 1; }
  rm -rf "$RA" "$RFD"
else
FILES=$(git ls-tree --name-only "$FULL" | grep -E '\.(py|sh|json)$|^gates$')
git archive "$FULL" $FILES | tar -x -C "$T" || { echo "git archive failed"; exit 1; }
fi
# a few scripts live in tools/batch59/ in the repository and sit beside the others in work-mapport/ on a host (the installer's layout); the lent worker runs them too (2026-12-26: its hand-copied
# leg_drift.py was older than the callers and a job died on "unrecognized arguments").  Only these: LAPTOP_TOOLS.  leg_drift.py reads auto/autolib.py.
LAPTOP_TOOLS="leg_drift.py reconvert_map.sh resume_level.sh mat_upgrade2.sh killz_reach.py"
for f in $LAPTOP_TOOLS; do git cat-file -e "$FULL:tools/batch59/$f" 2>/dev/null && git show "$FULL:tools/batch59/$f" > "$T/$f"; done
mkdir -p "$T/auto"; git show "$FULL:tools/batch59/auto/autolib.py" > "$T/auto/autolib.py" 2>/dev/null || rmdir "$T/auto"
RLF=$(git ls-tree --name-only "$FULL" tools/batch59/rootless/ | grep -E '/rootless_[a-z_]+\.sh$')      # the worker's own rootless/ scripts (not the tests)
T2=$(mktemp -d); trap 'rm -rf "$T" "$T2"' EXIT
[ -z "$RLF" ] || git archive "$FULL" $RLF | tar -x -C "$T2" || { echo "git archive (rootless) failed"; exit 1; }
find "$T2" -name '._*' -delete
ST=".sync.$$"
find "$T" -name '._*' -delete      # macOS tar turns file attributes into ._* files; they are no scripts (the first sync, 2026-12-26, stopped a lane on one)
COPYFILE_DISABLE=1 tar cf - --exclude '._*' -C "$T" . | ssh "${SSHO[@]}" "$FP_SSH" "bash -c $(printf %q "set -e; cd '$WB'; rm -rf $ST; mkdir $ST; tar xf - -C $ST")" 2>/dev/null || { echo "copy to the laptop failed"; exit 1; }
if [ -n "$RLF" ]; then COPYFILE_DISABLE=1 tar cf - --exclude '._*' -C "$T2/tools/batch59/rootless" . | ssh "${SSHO[@]}" "$FP_SSH" "bash -c $(printf %q "set -e; cd '$WB'; rm -rf $ST.rl; mkdir $ST.rl; tar xf - -C $ST.rl")" 2>/dev/null || { echo "copy (rootless) to the laptop failed"; fp "cd '$WB' && rm -rf $ST"; exit 1; }; fi
cat "$HERE/fp_import_check.py" | ssh "${SSHO[@]}" "$FP_SSH" "bash -c $(printf %q "cat > '$WB/$ST/../.fp_import_check.py'")" 2>/dev/null
CHK=$(fp "cd '$WB/$ST' && for f in \$(ls *.py gates/*.py 2>/dev/null); do python3 -m py_compile \$f 2>&1 || echo COMPILE-FAIL \$f; done | grep -c COMPILE-FAIL; for f in *.sh; do bash -n \$f 2>&1 || echo SH-FAIL \$f; done | grep -c SH-FAIL; python3 -I '$WB/.fp_import_check.py' '$WB/$ST'; echo IMPORT-RC \$?")
find_bad=$(echo "$CHK" | grep -E "^MISSING-MODULE" )
cleanup() { fp "cd '$WB' && rm -rf $ST $ST.rl .fp_import_check.py pending.$ST; find work-mapport ut4-map-converter -name '*.new.sync' -delete" > /dev/null; }
if [ -n "$find_bad" ]; then echo "REFUSED (nothing installed): $find_bad"; cleanup; exit 3; fi
nc=$(echo "$CHK" | sed -n 1p); ns=$(echo "$CHK" | sed -n 2p)
[ "${nc:-1}" = 0 ] && [ "${ns:-1}" = 0 ] || { echo "REFUSED (nothing installed): $nc python file(s) do not compile, $ns shell file(s) do not parse"; cleanup; exit 1; }
echo "$CHK" | grep -q "^IMPORT-RC 0" || { echo "REFUSED: import check did not run: $(echo "$CHK" | tail -2)"; cleanup; exit 1; }
INS="set -e; cd '$WB'; exec 8> work-mapport/.scripts.lock; flock -w 120 8 || { echo 'LOCK busy'; exit 4; }
 CRL='ready_record.py batch59_worker.sh batch59_worker_remote.sh batch59_remote_lib.sh build_from_mapsrc.sh mapsrc.py stage_handoff.sh map_aliases.json map_name_ok.sh'
 find $ST -name __pycache__ -prune -exec rm -rf {} + ; find $ST -name '._*' -delete
 stamp=\$(date -u +%FT%TZ); PEND=pending.$ST; rm -rf \$PEND; mkdir \$PEND; : > \$PEND/list
 # phase 1: every changed file is copied next to its target under a temporary name (a failure here changes nothing live)
 for f in \$(cd $ST && find . -type f | sed 's#^\./##' | sort); do
   src=$ST/\$f; dst=work-mapport/\$f; mkdir -p \$(dirname \$dst)
   if [ ! -f \$dst ] || ! cmp -s \$src \$dst; then cp \$src \$dst.new.sync; [ -f \$dst ] && chmod --reference=\$dst \$dst.new.sync 2>/dev/null; case \$f in *.sh) chmod +x \$dst.new.sync;; esac; echo \"W \$f\" >> \$PEND/list; fi
   c=ut4-map-converter/\$f; yes=0; case \" \$CRL \" in *\" \$f \"*) yes=1;; esac; [ -f \$c ] && yes=1
   if [ \$yes = 1 ] && { [ ! -f \$c ] || ! cmp -s \$src \$c; }; then cp \$src \$c.new.sync; case \$f in *.sh) chmod +x \$c.new.sync;; esac; echo \"C \$f\" >> \$PEND/list; fi
 done
 # phase 2: renames only
 n=0; while read -r k f; do if [ \$k = W ]; then mv work-mapport/\$f.new.sync work-mapport/\$f; printf '%s\\t%s\\t%s\\t%s\\t%s\\n' \$stamp ${FULL:0:10} \$f \$(sha256sum work-mapport/\$f | cut -c1-16) fp_sync >> work-mapport/install.log; n=\$((n+1)); else mv ut4-map-converter/\$f.new.sync ut4-map-converter/\$f; fi; done < \$PEND/list
 printf '%s\\t%s\\t%s\\t%s\\t%s\\n' \$stamp ${FULL:0:10} \"(sync: \$n file(s) changed)\" - fp_sync >> work-mapport/install.log
 # the worker's rootless/ scripts (preflight, run_map, setup): every file must parse; each is renamed into place (a running job keeps its old inode); never fatal
 nr=0; if [ -d $ST.rl ]; then for f in \$(cd $ST.rl && ls *.sh 2>/dev/null); do bash -n $ST.rl/\$f 2>/dev/null || { echo \"WARN rootless/\$f does not parse: not installed\"; continue; }; if [ ! -f rootless/\$f ] || ! cmp -s $ST.rl/\$f rootless/\$f; then mkdir -p rootless; cp $ST.rl/\$f rootless/.\$f.new.sync && chmod +x rootless/.\$f.new.sync && mv rootless/.\$f.new.sync rootless/\$f && nr=\$((nr+1)) && printf '%s\\t%s\\t%s\\t%s\\t%s\\n' \$stamp ${FULL:0:10} rootless/\$f \$(sha256sum rootless/\$f | cut -c1-16) fp_sync >> work-mapport/install.log; fi; done; fi
 rm -rf $ST $ST.rl .fp_import_check.py \$PEND; echo \"installed ${FULL:0:10}: \$n file(s) changed\$([ \$nr -gt 0 ] && echo \", \$nr rootless\")\""
if [ -n "${FP_SYNC_DEBUG:-}" ]; then out=$(ssh "${SSHO[@]}" -n "$FP_SSH" "bash -xc $(printf %q "$INS")" 2>&1 | grep -av "^[=A-Z ]*$\|authorized\|Activity\|disciplinary\|Unauthorized\|TIBERIUS" | tail -n 25); rc=1; else out=$(fp "$INS"); rc=$?; fi; echo "$out" | tail -n 3
[ $rc = 0 ] || { echo "install failed rc=$rc"; cleanup; exit $([ $rc = 4 ] && echo 4 || echo 1); }
exit 0
