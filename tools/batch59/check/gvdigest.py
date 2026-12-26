# gvdigest.py <stdout.log> [label:x y z ...] : one line per sample from a gv.sh run
import re, sys
labels = {}
for a in sys.argv[2:]:
    l, p = a.split(":", 1); labels["BugItGo %s 0 0 0" % p] = l
cur = None; frame = None; test = "control(spawn)"; rows = []; row = None
def short(v): return v.strip().split(".")[-1].rstrip("\x27") if v.strip() not in ("None", "") else v.strip()
for line in open(sys.argv[1], errors="replace"):
    m = re.search(r"CsvExecCommand : (.*)\" \[Frame (\d+)\]", line)
    if m:
        cur, frame = m.group(1), int(m.group(2))
        if cur.startswith("BugItGo"):
            test = labels.get(cur, cur); print("== frame %d teleport %s -> %s" % (frame, test, cur[8:]))
        elif cur == "BugIt":
            row = {"f": frame, "pose": "?", "hp": [], "mm": [], "pv": [], "gv": []}; rows.append((test, row))
        elif not cur.startswith("getall UTCharacter") and not cur.startswith("getall CapsuleComponent"):
            row = None
        continue
    if cur is None: continue
    if row is not None:
        m = re.search(r"LogCheatManager: BugItGo (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)", line)
        if m and cur == "BugIt": row["pose"] = "%.0f %.0f %.0f" % tuple(float(g) for g in m.groups()); continue
        m = re.search(r"\]\d+\) (\w+) \S+PersistentLevel\.(\S+?)\.(\w+) = (.*)$", line)
        if m:
            cls, obj, prop, val = m.groups()
            if prop == "Health": row["hp"].append("%s=%s" % (obj, val.strip()))
            elif prop == "MovementMode": row["mm"].append(val.strip())
            elif prop == "LastGameVolume": row["gv"].append(short(val))
            elif prop == "PhysicsVolume" and ("Character" in obj): row["pv"].append(short(val.split(":")[-1]))
            continue
last = None
for test, r in rows:
    if test != last: print("-- %s" % test); last = test
    print("   f%-5d pose=(%s) health=%s move=%s capsulePhysVol=%s lastGameVol=%s" % (r["f"], r["pose"], ",".join(r["hp"]) or "NO-UTCharacter", ",".join(r["mm"]) or "-", ",".join(r["pv"]) or "-", ",".join(r["gv"]) or "-"))
