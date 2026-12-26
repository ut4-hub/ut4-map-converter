#!/usr/bin/env bash
# pak_verify.sh <platform pak> <win|mac> <basepak list of that system> [<linux pak of the same map>]
# The pre-publish check of a Windows or Mac pak, run where the pak is (the Mac), on the pak's OWN data:
#   1. every /Game and /Engine package that its cooked packages import must be in the pak or in the client's base list (pak_imports.py), else  REFUSE ... (exit 1)
#   2. with the Linux pak: the pak's level against the Linux pak's level: fewer imported packages = an OLDER level than the Linux pak: no refusal, one line "OLDER-LEVEL <map> ..." (exit 0, the caller puts the
#      map at the front of the cook queue).  Anything else: "OK ...".
# Needs UnrealPak for Mac (UE59MAC engine volume); extracts only into $PAK_VERIFY_WORK (default ~/ut4-publish/work) with ABSOLUTE paths (a relative one lands in the engine tree), removes it afterwards.
P="${1:?pak}"; PL="${2:?win|mac}"; BASE="${3:?base list}"; LP="${4:--}"
U="${UE59MAC:-/Volumes/UE59Mac/UnrealEngine}/Engine/Binaries/Mac/UnrealPak"; HERE="$(cd "$(dirname "$0")" && pwd)"
[ -x "$U" ] || { echo "REFUSE $(basename "$P"): no UnrealPak at $U, cannot check the pak"; exit 1; }
W=$(mktemp -d "${PAK_VERIFY_WORK:-$HOME/ut4-publish/work}/verify.XXXXXX") || { echo "REFUSE $(basename "$P"): no work folder"; exit 1; }
trap 'rm -rf "$W"' EXIT; N=$(basename "$P"); M=${N%%-Recovered-*}; M=${M%%-WindowsNoEditor.pak}; M=${M%%-MacNoEditor.pak}
mkdir -p "$W/p"; case "$P" in /*) PA="$P";; *) PA="$PWD/$P";; esac
"$U" "$PA" -Extract "$W/p" >/dev/null 2>&1; [ "$(find "$W/p" -type f | wc -l)" -gt 0 ] || { echo "REFUSE $N: nothing could be extracted"; exit 1; }
o=$(python3 "$HERE/pak_imports.py" "$W/p" --base "$BASE" --max 8 2>&1); rc=$?
if [ $rc = 1 ]; then echo "REFUSE $N: $(echo "$o" | grep -c '^MISSING') of the pak's own imports are in neither the pak nor the client's base list: $(echo "$o" | grep '^MISSING' | head -n 3 | sed 's/^MISSING //; s/   (imported.*//' | tr '\n' ' ')"; exit 1; fi
[ $rc = 3 ] && { echo "UNSURE $N: the check misreads this pak's folder layout, not judged (held, not called missing)"; exit 1; }
[ $rc = 0 ] || { echo "REFUSE $N: the imports could not be read ($(echo "$o" | tail -n 1))"; exit 1; }
if [ "$LP" != - ] && [ -e "$LP" ]; then
  mkdir -p "$W/l"; case "$LP" in /*) LA="$LP";; *) LA="$PWD/$LP";; esac; "$U" "$LA" -Extract "$W/l" >/dev/null 2>&1
  r=$(python3 - "$W/p" "$W/l" "$M" "$HERE" <<'PY'
import sys, os, glob
sys.path.insert(0, sys.argv[4]); import cooked_pkg
def lv(root, m):
    f = glob.glob(os.path.join(root, "**", m + ".umap"), recursive=True)
    return {i for i in cooked_pkg.read(f[0])["imports"] if i.startswith("/")} if f else None
try: p, l = lv(sys.argv[1], sys.argv[3]), lv(sys.argv[2], sys.argv[3])
except Exception as e: print("NOLEVEL %s" % e); sys.exit(0)
if p is None or l is None: print("NOLEVEL"); sys.exit(0)
print("%d %d %d" % (len(p), len(l), len(l - p)))
PY
)
  set -- $r; if [ "${1:-}" = NOLEVEL ]; then echo "OK $N: imports complete (level not compared)"; exit 0; fi
  if [ "${3:-0}" -gt 0 ]; then echo "OLDER-LEVEL $M: the $PL pak's level imports $1 packages, the Linux pak's $2 ($3 only in Linux): recook it, front of the queue"; exit 0; fi
fi
echo "OK $N: imports complete, level not older than the Linux pak's"
