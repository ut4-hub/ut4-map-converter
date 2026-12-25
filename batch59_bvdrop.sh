#!/usr/bin/env bash
# batch59_bvdrop.sh <client dir> <Map> <pak> <viewpoints.json> <samples.json> <out dir> [run id]
# Blocking-volume drop test in the cooked client.  samples.json = output of bv_tops.py (flat top faces of the map's
# pawn-blocking BlockingVolumes).  The spawned pawn (God on, gravity on) is teleported 250 uu above each sampled top
# face and its position is logged for 190 frames.  A pawn the volume holds comes to rest just above the top face
# (about top + 110); one that is not held keeps falling, or dies and respawns elsewhere.
# When samples.json has a "gamevol" point (the map has UTGameVolumes) the pawn is then teleported into that volume and
# its capsule's PhysicsVolume and the character's LastGameVolume are read 3 times: the volume must be named by one.
# Prints ONE line:  BV-DROP OK|FAIL|UNKNOWN samples=n held=a fell=b unknown=c [gamevol=set|none|unknown(<name>)][: fell through <names>][; game volume <name> does not register the pawn]
#   FAIL     at least one sampled volume did not hold the pawn, or the game volume did not register it
#            (T3D-imported volumes without a collision body)
#   UNKNOWN  no usable reading (no samples, the map did not load, the pawn was never at a drop point)
# Uses ut4view.sh next to this script (BVDROP_UT4VIEW overrides); one client at a time (the caller's loop is the lock).
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; C="$1"; M="$2"; PAK="$3"; VP="$4"; SMP="$5"; OUT="$6"; R="${7:-bvdrop}"
mkdir -p "$OUT"
PTS=$(python3 -I -c 'import json,sys; print("\n".join("%s %s %s %s" % (s["name"], s["x"], s["y"], s["top"]) for s in json.load(open(sys.argv[1])).get("samples", [])))' "$SMP" 2>/dev/null)
GV=$(python3 -I -c 'import json,sys; g=json.load(open(sys.argv[1])).get("gamevol"); print("%s %s %s" % (g["x"], g["y"], g["z"]) if g else "")' "$SMP" 2>/dev/null)
[ -n "$PTS" ] || [ -n "$GV" ] || { echo "BV-DROP UNKNOWN samples=0 held=0 fell=0 unknown=0"; exit 0; }
# one viewpoint is enough for this run (the shots are not judged here)
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); v=d.get("viewpoints", d) if isinstance(d, dict) else d
if isinstance(d, dict): d["viewpoints"]=v[:1]
else: d=v[:1]
json.dump(d, open(sys.argv[2], "w"))' "$VP" "$OUT/vp1.json" || { echo "BV-DROP UNKNOWN samples=0 held=0 fell=0 unknown=0 (viewpoints unreadable)"; exit 0; }
F0=${BVDROP_START:-1000}; X="$((F0-100)):God"; f=$F0
while read -r _n x y top; do
  X="$X,$f:BugItGo $x $y $(python3 -I -c "print(float('$top') + 250)") 0 0 0"
  for k in 2 10 20 30 40 60 80 110 150 190; do X="$X,$((f+k)):BugIt"; done; f=$((f+200))
done < <(printf '%s' "$PTS" | grep .)
GF=$f
if [ -n "$GV" ]; then
  X="$X,$f:BugItGo $GV 0 0 0"
  for k in 4 30 70; do X="$X,$((f+k)):getall CapsuleComponent PhysicsVolume,$((f+k+1)):getall UTCharacter LastGameVolume"; done; f=$((f+100))
fi
UT4VIEW_WARM=$((f+100)) UT4VIEW_EXTRA_CMDS="$X" UT4VIEW_MAPURL="/Game/RecoveredMaps/$M" bash "${BVDROP_UT4VIEW:-$HERE/ut4view.sh}" -P "$PAK" -o "$OUT/view" -r "$R" "$C" "$M" "$OUT/vp1.json" > "$OUT/bvdrop_$R.log" 2>&1
python3 -I - "$OUT/view/$R/$M/stdout.log" "$GF" "$SMP" <<'PY'
import json, re, sys
end = int(sys.argv[2]); J = json.load(open(sys.argv[3])); smp = J.get("samples") or []; gv = J.get("gamevol")
frame = None; cur = None; got = {}
try:
    lines = open(sys.argv[1], errors="replace")
except Exception:
    print("BV-DROP UNKNOWN samples=%d held=0 fell=0 unknown=%d (no client log)" % (len(smp), len(smp))); sys.exit(0)
gread = []
for line in lines:
    m = re.search(r"CsvExecCommand : (BugItGo [-0-9. ]+|BugIt|getall \w+ \w+)\" \[Frame (\d+)\]", line)
    if m:
        frame = int(m.group(2))
        if m.group(1) != "BugIt" and frame < end:
            cur = tuple(float(v) for v in m.group(1)[8:].split()[:3]); got[cur] = []
        continue
    m = re.search(r"LogCheatManager: BugItGo (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)", line)
    if m and frame is not None and frame < end and cur is not None:
        got[cur].append((float(m.group(1)), float(m.group(2)), float(m.group(3))))
        continue
    # after the game-volume teleport: "0) CapsuleComponent <path>.DefaultCharacter_C_n.CollisionCylinder.PhysicsVolume = <vol>"
    m = re.search(r"\]\d+\) \w+ \S+PersistentLevel\.(\S+)\.(PhysicsVolume|LastGameVolume) = (.*)$", line)
    if m and frame is not None and frame >= end and (m.group(2) == "LastGameVolume" or "Character" in m.group(1)):
        v = m.group(3).strip()
        gread.append("None" if v in ("None", "") else v.split(":")[-1].split(".")[-1].rstrip("\x27"))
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
# game volume: named by a reading = set; readings, none of them a game volume = none; anything else = unknown
gs = ""
if gv:
    # the T3D import renames an actor (dump BoxBrush68_6 -> map BoxBrush68_0): compare without the trailing _<number>
    base = lambda t: re.sub(r"_\d+$", "", t)
    n = gv["name"]; named = [g for g in gread if base(g) == base(n)]
    other = [g for g in gread if g != "None" and not g.startswith("DefaultPhysicsVolume") and g not in named]
    gs = "set" if named else ("unknown" if (other or len(gread) < 2) else "none")
    detail.append("game volume %s at %s %s %s: readings %s" % (n, gv["x"], gv["y"], gv["z"], " ".join(gread) or "-"))
v = "FAIL" if (fell or gs == "none") else ("OK" if (held or gs == "set") else "UNKNOWN")
print("BV-DROP %s samples=%d held=%d fell=%d unknown=%d%s%s%s" % (v, len(smp), len(held), len(fell), len(unknown),
      (" gamevol=%s(%s)" % (gs, gv["name"])) if gv else "",
      (": fell through " + ", ".join(fell)) if fell else "",
      ("; game volume %s does not register the pawn" % gv["name"]) if gs == "none" else ""))
for d in detail:
    print("  " + d, file=sys.stderr)
PY
