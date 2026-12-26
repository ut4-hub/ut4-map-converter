#!/usr/bin/env bash
# fp_sync.sh <worker id> [--commit C] [--force]     bring a lent worker's script set (work-mapport/ and the clone-run files of its clone) to ONE commit of origin/fidelity-v4.
#   Without --commit: the commit the queue host last installed (last line of its work-mapport/install.log).  Same commit as the lane's own install.log = nothing to do (exit 0).
#   The commit's top-level *.py/*.sh/*.json and gates/ are staged inside the worker folder, checked there (python compiles, bash -n, every module-level import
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
have=$(fp "tail -n 1 '$WB/work-mapport/install.log' 2>/dev/null | cut -f2" | tail -n 1)
if [ "$FORCE" = 0 ] && [ -n "$have" ] && [ "${FULL:0:${#have}}" = "$have" ]; then echo "in sync at ${have}"; exit 0; fi
# busy: a job of this worker (a push job process on this Mac, or a container of the worker on the laptop) = never install under it
if pgrep -f "push_job_fp.sh [^-][^ ]* (first|full|repair) $WID\$" > /dev/null; then echo "BUSY: a job of worker $WID runs"; exit 4; fi
[ -z "$(fp "docker ps --format '{{.Names}}' | grep -E -- '-w$WID\$'")" ] || { echo "BUSY: a container of worker $WID runs"; exit 4; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
FILES=$(git ls-tree --name-only "$FULL" | grep -E '\.(py|sh|json)$|^gates$')
git archive "$FULL" $FILES | tar -x -C "$T" || { echo "git archive failed"; exit 1; }
ST=".sync.$$"
find "$T" -name '._*' -delete      # macOS tar turns file attributes into ._* files; they are no scripts (the first sync, 2026-12-26, stopped a lane on one)
COPYFILE_DISABLE=1 tar cf - --exclude '._*' -C "$T" . | ssh "${SSHO[@]}" "$FP_SSH" "bash -c $(printf %q "set -e; cd '$WB'; rm -rf $ST; mkdir $ST; tar xf - -C $ST")" 2>/dev/null || { echo "copy to the laptop failed"; exit 1; }
cat "$HERE/fp_import_check.py" | ssh "${SSHO[@]}" "$FP_SSH" "bash -c $(printf %q "cat > '$WB/$ST/../.fp_import_check.py'")" 2>/dev/null
CHK=$(fp "cd '$WB/$ST' && for f in \$(ls *.py gates/*.py 2>/dev/null); do python3 -m py_compile \$f 2>&1 || echo COMPILE-FAIL \$f; done | grep -c COMPILE-FAIL; for f in *.sh; do bash -n \$f 2>&1 || echo SH-FAIL \$f; done | grep -c SH-FAIL; python3 -I '$WB/.fp_import_check.py' '$WB/$ST'; echo IMPORT-RC \$?")
find_bad=$(echo "$CHK" | grep -E "^MISSING-MODULE" )
cleanup() { fp "cd '$WB' && rm -rf $ST .fp_import_check.py" > /dev/null; }
if [ -n "$find_bad" ]; then echo "REFUSED (nothing installed): $find_bad"; cleanup; exit 3; fi
nc=$(echo "$CHK" | sed -n 1p); ns=$(echo "$CHK" | sed -n 2p)
[ "${nc:-1}" = 0 ] && [ "${ns:-1}" = 0 ] || { echo "REFUSED (nothing installed): $nc python file(s) do not compile, $ns shell file(s) do not parse"; cleanup; exit 1; }
echo "$CHK" | grep -q "^IMPORT-RC 0" || { echo "REFUSED: import check did not run: $(echo "$CHK" | tail -2)"; cleanup; exit 1; }
INS="set -e; cd '$WB'; exec 8> work-mapport/.scripts.lock; flock -w 120 8 || { echo 'LOCK busy'; exit 4; }
 CRL='ready_record.py batch59_worker.sh batch59_worker_remote.sh batch59_remote_lib.sh build_from_mapsrc.sh mapsrc.py stage_handoff.sh map_aliases.json map_name_ok.sh'
 n=0; stamp=\$(date -u +%FT%TZ)
 for f in \$(cd $ST && ls *.py *.sh *.json gates/* 2>/dev/null); do
   src=$ST/\$f; dst=work-mapport/\$f; mkdir -p \$(dirname \$dst)
   if [ ! -f \$dst ] || ! cmp -s \$src \$dst; then cp \$src \$dst.new.\$\$; [ -f \$dst ] && chmod --reference=\$dst \$dst.new.\$\$ 2>/dev/null; case \$f in *.sh) chmod +x \$dst.new.\$\$;; esac; mv \$dst.new.\$\$ \$dst
     printf '%s\\t%s\\t%s\\t%s\\t%s\\n' \$stamp ${FULL:0:10} \$f \$(sha256sum \$dst | cut -c1-16) fp_sync >> work-mapport/install.log; n=\$((n+1)); fi
   c=ut4-map-converter/\$f; yes=0; case \" \$CRL \" in *\" \$f \"*) yes=1;; esac; [ -f \$c ] && yes=1
   if [ \$yes = 1 ] && { [ ! -f \$c ] || ! cmp -s \$src \$c; }; then cp \$src \$c.new.\$\$; case \$f in *.sh) chmod +x \$c.new.\$\$;; esac; mv \$c.new.\$\$ \$c; fi
 done
 printf '%s\\t%s\\t%s\\t%s\\t%s\\n' \$stamp ${FULL:0:10} '(sync: '\$n' file(s) changed)' - fp_sync >> work-mapport/install.log
 rm -rf $ST .fp_import_check.py; echo \"installed ${FULL:0:10}: \$n file(s) changed\""
out=$(fp "$INS"); rc=$?; echo "$out" | tail -n 3
[ $rc = 0 ] || { echo "install failed rc=$rc"; cleanup; exit $([ $rc = 4 ] && echo 4 || echo 1); }
exit 0
