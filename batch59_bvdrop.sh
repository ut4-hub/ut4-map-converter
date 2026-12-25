#!/usr/bin/env bash
# batch59_bvdrop.sh <client dir> <Map> <pak> <viewpoints.json> <samples.json> <out dir> [run id]
# Blocking-volume drop test in the cooked client.  samples.json = output of bv_tops.py (flat top faces of the map's
# pawn-blocking BlockingVolumes).  The spawned pawn (God on, gravity on) is teleported 250 uu above each sampled top
# face and its position is logged for 190 frames.  A pawn the volume holds comes to rest just above the top face
# (about top + 110); one that is not held keeps falling, or dies and respawns elsewhere.
# Prints ONE line:  BV-DROP OK|FAIL|UNKNOWN samples=n held=a fell=b unknown=c[: fell through <names>]
#   FAIL     at least one sampled volume did not hold the pawn (T3D-imported volumes without a collision body)
#   UNKNOWN  no usable reading (no samples, the map did not load, the pawn was never at a drop point)
# Uses ut4view.sh next to this script (BVDROP_UT4VIEW overrides); one client at a time (the caller's loop is the lock).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; C="$1"; M="$2"; PAK="$3"; VP="$4"; SMP="$5"; OUT="$6"; R="${7:-bvdrop}"
mkdir -p "$OUT"
PTS=$(python3 -I -c 'import json,sys; print("\n".join("%s %s %s %s" % (s["name"], s["x"], s["y"], s["top"]) for s in json.load(open(sys.argv[1])).get("samples", [])))' "$SMP" 2>/dev/null)
[ -n "$PTS" ] || { echo "BV-DROP UNKNOWN samples=0 held=0 fell=0 unknown=0"; exit 0; }
# one viewpoint is enough for this run (the shots are not judged here)
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); v=d.get("viewpoints", d) if isinstance(d, dict) else d
if isinstance(d, dict): d["viewpoints"]=v[:1]
else: d=v[:1]
json.dump(d, open(sys.argv[2], "w"))' "$VP" "$OUT/vp1.json" || { echo "BV-DROP UNKNOWN samples=0 held=0 fell=0 unknown=0 (viewpoints unreadable)"; exit 0; }
F0=${BVDROP_START:-1000}; X="$((F0-100)):God"; f=$F0
while read -r _n x y top; do
  X="$X,$f:BugItGo $x $y $(python3 -I -c "print(float('$top') + 250)") 0 0 0"
  for k in 2 10 20 30 40 60 80 110 150 190; do X="$X,$((f+k)):BugIt"; done; f=$((f+200))
done <<<"$PTS"
UT4VIEW_WARM=$((f+100)) UT4VIEW_EXTRA_CMDS="$X" UT4VIEW_MAPURL="/Game/RecoveredMaps/$M" bash "${BVDROP_UT4VIEW:-$HERE/ut4view.sh}" -P "$PAK" -o "$OUT/view" -r "$R" "$C" "$M" "$OUT/vp1.json" > "$OUT/bvdrop_$R.log" 2>&1
python3 -I - "$OUT/view/$R/$M/stdout.log" "$f" "$SMP" <<'PY'
import json, re, sys
end = int(sys.argv[2]); smp = json.load(open(sys.argv[3]))["samples"]
frame = None; cur = None; got = {}
try:
    lines = open(sys.argv[1], errors="replace")
except Exception:
    print("BV-DROP UNKNOWN samples=%d held=0 fell=0 unknown=%d (no client log)" % (len(smp), len(smp))); sys.exit(0)
for line in lines:
    m = re.search(r"CsvExecCommand : (BugItGo [-0-9. ]+|BugIt)\" \[Frame (\d+)\]", line)
    if m:
        frame = int(m.group(2))
        if m.group(1) != "BugIt" and frame < end:
            cur = tuple(float(v) for v in m.group(1)[8:].split()[:3]); got[cur] = []
        continue
    m = re.search(r"LogCheatManager: BugItGo (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)", line)
    if m and frame is not None and frame < end and cur is not None:
        got[cur].append((float(m.group(1)), float(m.group(2)), float(m.group(3))))
held, fell, unknown, detail = [], [], [], []
for s in smp:
    key = next((k for k in got if abs(k[0] - s["x"]) < 1 and abs(k[1] - s["y"]) < 1 and abs(k[2] - s["top"] - 250) < 1), None)
    rd = got.get(key) or []
    here = [(x, y, z) for x, y, z in rd if abs(x - s["x"]) < 400 and abs(y - s["y"]) < 400]
    if len(rd) < 4 or not here:
        unknown.append(s["name"]); detail.append("%s: no reading at the drop point (%d readings)" % (s["name"], len(rd))); continue
    last_here = rd[-1] in here
    zend = here[-1][2]
    # held: the last readings are at the drop point, at or above the top face, and the pawn has stopped
    if last_here and zend >= s["top"] - 5 and len(here) >= 3 and abs(here[-1][2] - here[-2][2]) < 2:
        held.append(s["name"])
    elif (not last_here) or zend < s["top"] - 50:
        fell.append(s["name"])
    else:
        unknown.append(s["name"])
    detail.append("%s top=%.0f z: %s%s" % (s["name"], s["top"], " ".join("%.0f" % z for _x, _y, z in here), "" if last_here else " (then elsewhere)"))
v = "FAIL" if fell else ("OK" if held and not unknown else ("OK" if held else "UNKNOWN"))
print("BV-DROP %s samples=%d held=%d fell=%d unknown=%d%s" % (v, len(smp), len(held), len(fell), len(unknown),
      (": fell through " + ", ".join(fell)) if fell else ""))
for d in detail:
    print("  " + d, file=sys.stderr)
PY
