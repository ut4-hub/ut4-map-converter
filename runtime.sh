#!/usr/bin/env bash
# runtime.sh <dir> [<repo dir>]   build the FLAT runtime folder: the layout every host, the Mac queue, the tests and contributors RUN from.
# The repository keeps the scripts in folders by purpose (FOLDERS below); the scripts call each other by name from their own folder ($HERE/x.py,
# `import x`), so a run folder has every file of those folders side by side at its top level, exactly as before.  Everything else (tools/, gates/,
# dumper/, data files, README) is copied to the same relative place.  Two files with the same name in different folders: REFUSED, nothing built.
# <dir> must not exist or be empty.  Source = the tracked files of the repository (git ls-files), or every file below it when it is no git checkout
# (git archive).  Not copied: .git (runtime.sh itself is copied: the tests of the run folder use it).  Kept modes and times (cp -p).
set -euo pipefail
FOLDERS="batch checks collision convert cook docs lib materials nav probes restore tests"
SRC="$(cd "${2:-$(dirname "${BASH_SOURCE[0]:-$0}")}" && pwd)"
D="${1:?usage: runtime.sh <dir> [<repo dir>]}"
case "$D" in /*) ;; *) D="$PWD/$D";; esac
if [ -d "$D" ] && [ -n "$(ls -A "$D")" ]; then echo "REFUSED: $D is not empty"; exit 2; fi
case "$D/" in "$SRC"/*) echo "REFUSED: $D lies inside the repository"; exit 2;; esac
L=$(mktemp); trap 'rm -f "$L" "$L.names"' EXIT
if git -C "$SRC" rev-parse --git-dir >/dev/null 2>&1 && [ "$(git -C "$SRC" rev-parse --show-toplevel)" = "$SRC" ]; then git -C "$SRC" ls-files -z > "$L"
else (cd "$SRC" && find . -type f ! -path './.git/*' | sed 's#^\./##' | tr '\n' '\0') > "$L"; fi
# the flat name of every file; the same name twice is refused
tr '\0' '\n' < "$L" | while IFS= read -r p; do
  top="${p%%/*}"; flat="$p"
  case " $FOLDERS " in *" $top "*) [ "$top" != "$p" ] && flat="${p#*/}"; case "$flat" in */*) echo "REFUSED: $p is nested below $top/" >&2; echo "NESTED";; esac;; esac
  echo "$flat"
done > "$L.names"
if grep -qx NESTED "$L.names"; then exit 2; fi
dup=$(sort "$L.names" | uniq -d | head -20)
[ -z "$dup" ] || { echo "REFUSED: these names would be the same file in the run folder:"; echo "$dup"; exit 3; }
mkdir -p "$D"
tr '\0' '\n' < "$L" | while IFS= read -r p; do
  top="${p%%/*}"; flat="$p"; case " $FOLDERS " in *" $top "*) [ "$top" != "$p" ] && flat="${p#*/}";; esac
  mkdir -p "$D/$(dirname "$flat")"; cp -p "$SRC/$p" "$D/$flat"
done
echo "run folder $D: $(find "$D" -type f | wc -l | tr -d ' ') files"
