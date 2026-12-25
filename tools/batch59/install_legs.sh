#!/usr/bin/env bash
# install_legs.sh <node3|node2|nixtop> <commit> <file> [file...]
# THE ONLY WAY a leg reaches a live work dir (coordinator's rule, 2026-12-25): from a commit that is pushed to
# origin/fidelity-v4, never from a working tree.  For each file it takes the file's content AT THAT COMMIT on the host's
# clone, compiles it, import-tests it when it is pure Python (no `import unreal`), installs it into the host's work dir by
# rename, and appends one line per file to <work dir>/install.log (time, commit, file, sha256, who).
# INSTALL_DEST=<dir> installs into another live dir of that host instead of the work dir (the checker's dir on node2).
# A dependency goes BEFORE its importer on the command line (files are installed in the order given); if any file fails
# its checks NOTHING is installed.  Run it from the Mac; it does everything on the host over ssh.
set -euo pipefail
H="${1:?node3|node2|nixtop}"; C="${2:?commit}"; shift 2; [ $# -ge 1 ] || { echo "no files"; exit 2; }
case "$H" in
  node3) SSH=pick@192.168.69.3; CLONE=/mnt/nvme/ut4/mapport/ut4-map-converter; W=/mnt/nvme/ut4/mapport/work-mapport;;
  node2) SSH=pick@192.168.69.2; CLONE=/mnt/nvme/ut4/mapport-w/ut4-map-converter; W=/mnt/nvme/ut4/mapport-w/work-mapport;;
  nixtop) SSH=nixtop; CLONE=/mnt/vms/ut4-edworker/state/legs-git; W=/mnt/vms/ut4-edworker/work-mapport;;   # rootless worker 77
  *) echo "host must be node3, node2 or nixtop"; exit 2;; esac
[ -n "${INSTALL_DEST:-}" ] && W="$INSTALL_DEST"   # another live dir on that host (e.g. node2 /mnt/nvme/ut4/mapport/batch59check)
# the commit is resolved HERE, to a full hash: a name like HEAD would otherwise be resolved by the host's clone, whose
# HEAD is some old commit (2026-12-25: "HEAD" installed a stale rebake.sh for 14 s)
C=$(git rev-parse --verify "$C^{commit}") || { echo "REFUSED: cannot resolve the commit locally"; exit 2; }
WHO="${INSTALL_WHO:-$(whoami)}"
# nixtop has no clone with access to the repository: the pushed branch travels as a git bundle into a private repository
# there (its "origin"), so that the checks below run on the same history as on the other hosts
if [ "$H" = nixtop ]; then
  git fetch -q origin; BT=$(mktemp -d); git bundle create -q "$BT/b" refs/remotes/origin/fidelity-v4
  ssh "$SSH" "bash -c 'set -e; mkdir -p $CLONE; cd $CLONE; [ -d .git ] || { git init -q; git remote add origin $CLONE/origin.bundle; git config remote.origin.fetch +refs/remotes/origin/fidelity-v4:refs/remotes/origin/fidelity-v4; }; cat > origin.bundle.new; mv origin.bundle.new origin.bundle'" < "$BT/b"; rm -rf "$BT"
fi
ssh "$SSH" bash -s -- "$CLONE" "$W" "$C" "$WHO" "${INSTALL_ACK:-none}" "$@" <<'REMOTE'
set -euo pipefail
CLONE=$1; W=$2; C=$3; WHO=$4; ACK=$5; shift 5
cd "$CLONE"; git fetch -q origin
git merge-base --is-ancestor "$C" origin/fidelity-v4 || { echo "REFUSED: $C is not on origin/fidelity-v4 (commit and push first)"; exit 3; }
FULL=$(git rev-parse "$C"); T=$(mktemp -d "$W/.install.XXXXXX"); trap 'rm -rf "$T"' EXIT
# where a file lives in the work dir: flat, except the gate suite, which keeps its gates/ subdirectory
live_name() { case "$1" in gates/*) echo "$1";; *) basename "$1";; esac; }
for f in "$@"; do
  mkdir -p "$T/$(dirname "$f")"; git show "$FULL:$f" > "$T/$f" || { echo "REFUSED: $f not in $C"; exit 4; }
  case "$f" in
    *.py) python3 -m py_compile "$T/$f" || { echo "REFUSED: $f does not compile"; exit 5; };;
    *.sh) bash -n "$T/$f" || { echo "REFUSED: $f has a shell syntax error"; exit 5; };;
  esac
done
# import smoke test for pure-Python modules, against the staged set first and the live work dir second
for f in "$@"; do
  case "$f" in *.py) if ! grep -qE '^\s*(import|from) unreal' "$T/$f"; then
      (cd "$T" && PYTHONPATH="$T:$W" python3 -I -c "import importlib.util,sys; sys.path[:0]=['$T','$W']; s=importlib.util.spec_from_file_location('m','$T/$f'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)" >/dev/null 2>"$T/err") \
        || { if grep -q "SystemExit\|usage\|argv" "$T/err"; then :; else echo "REFUSED: $f fails to import: $(tail -1 "$T/err")"; exit 6; fi; }
    else   # editor leg: every non-unreal module it imports at top level must exist in the staged set or the work dir
      for m in $(grep -E '^(import [A-Za-z_][A-Za-z0-9_.]*( as [A-Za-z_][A-Za-z0-9_]*)?(, *[A-Za-z_][A-Za-z0-9_.]*)* *(#.*)?$|from [A-Za-z_][A-Za-z0-9_.]* import )' "$T/$f" | awk '{print $2}' | cut -d. -f1 | tr -d ',' | sort -u); do   # real import statements only (a docstring line starting with "from the ..." is not one)
        [ "$m" = unreal ] && continue
        python3 -c "import $m" 2>/dev/null || [ -f "$T/$m.py" ] || [ -f "$W/$m.py" ] || { echo "REFUSED: $f imports $m, which is neither staged nor in $W"; exit 6; }
      done
    fi;; esac
done
# what else rides along: every commit that touched the file between the version that is live and the one being installed
# (an unproven hunk of another agent in the same file would go live with it: read this list BEFORE relying on the install)
for f in "$@"; do
  b=$(live_name "$f"); [ -f "$W/$b" ] || continue; live=$(sha1sum "$W/$b" | cut -d' ' -f1); base=""
  for c in $(git log --format=%H -40 "$FULL" -- "$f"); do [ "$(git show "$c:$f" | sha1sum | cut -d' ' -f1)" = "$live" ] && { base=$c; break; }; done
  if [ -z "$base" ]; then echo "NOTE $b: the live copy matches none of the last 40 commits of this file (hand-edited or older)";
  elif [ "$base" != "$(git log --format=%H -1 "$FULL" -- "$f")" ]; then echo "RIDES ALONG in $b since the live version ${base:0:8}:"; git log --format='   %h %s' "$base..$FULL" -- "$f" | cut -c1-150
    # more than one commit = somebody else's change may be in the file: the caller must name every one of them in
    # INSTALL_ACK (comma/space separated short hashes) to show the list was read; a single commit needs no ack
    n=0; miss=""; for h in $(git log --format=%h "$base..$FULL" -- "$f"); do n=$((n+1)); case " $(printf '%s' "$ACK" | tr ',' ' ') " in *" $h "*) ;; *) miss="$miss $h";; esac; done
    [ $n -le 1 ] || [ -z "$miss" ] || { echo "REFUSED: $b carries $n commits since its live version; acknowledge each with INSTALL_ACK (missing:$miss)"; exit 7; }
  fi
done
for f in "$@"; do
  b=$(live_name "$f"); dst="$W/$b"; [ -f "$dst" ] && chmod --reference="$dst" "$T/$f" 2>/dev/null || true
  cp "$T/$f" "$dst.new.$$"; mv "$dst.new.$$" "$dst"
  printf '%s\t%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "${FULL:0:10}" "$b" "$(sha256sum "$dst" | cut -c1-16)" "$WHO" >> "$W/install.log"
  echo "installed $b @ ${FULL:0:10}"
done
REMOTE
