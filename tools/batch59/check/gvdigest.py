# gvdigest.py <stdout.log> [label:x y z ...] : one line per sample from a gv.sh run
import os, re, sys
labels = {}
for a in sys.argv[2:]:
    l, p = a.split(":", 1); labels["BugItGo %s 0 0 0" % p] = l
# looks, drops AND walks in one client start: GVD_CUT=<frame of the "echo P3WALK" marker> with GVD_SIDE=before keeps the drop part, GVD_SIDE=after the walk part (headers and rows by their frame)
CUT = int(os.environ["GVD_CUT"]) if os.environ.get("GVD_CUT") else None; SIDE = os.environ.get("GVD_SIDE", "")
def keep(f): return CUT is None or (f < CUT if SIDE == "before" else f >= CUT)
cur = None; frame = None; test = "control(spawn)"; rows = []; row = None
def short(v): return v.strip().split(".")[-1].rstrip("\x27") if v.strip() not in ("None", "") else v.strip()
# The client's log lines are sometimes cut by another thread's output (a "[Frame N]" line that lost its start, or a whole executed-command line that is missing).  The commands that were PLANNED are
# listed once at the start ("Added CsvExecCommand - frame N : <cmd>", one thread): a teleport whose own executed line is missing is taken from there when a later command shows its frame has passed.
planned = sorted((int(m.group(1)), m.group(2).strip()) for m in (re.search(r"Added CsvExecCommand - frame (\d+) : (BugItGo .*)$", l) for l in open(sys.argv[1], errors="replace") if "Added CsvExecCommand" in l) if m)
for line in open(sys.argv[1], errors="replace"):
    m = re.search(r"Command : (.*)\" \[Frame (\d+)\]", line)
    if m:
        cur, frame = m.group(1), int(m.group(2))
        while planned and planned[0][0] < frame:                     # a planned teleport that was never seen executed
            pf, pc = planned.pop(0); test = labels.get(pc, pc); keep(pf) and print("== frame %d teleport %s -> %s" % (pf, test, pc[8:]))
        if cur.startswith("BugItGo"):
            planned = [t for t in planned if t[0] != frame]
            test = labels.get(cur, cur); keep(frame) and print("== frame %d teleport %s -> %s" % (frame, test, cur[8:]))
        elif cur == "echo P3TAIL":                                   # looks AND drops in one client start: the drop part begins here, the looks' own BugIt rows are left out
            test = "control(spawn)"; rows = [] if os.environ.get("GVD_TAIL") else rows; row = None
        elif cur == "BugIt":
            row = {"f": frame, "pose": "?", "hp": [], "mm": [], "pv": [], "gv": []}; rows.append((test, row))
        elif not cur.startswith("getall UTCharacter") and not cur.startswith("getall CapsuleComponent"):
            row = None
        continue
    if cur is None: continue
    if row is not None:
        m = re.search(r"LogCheatManager: BugItGo (-?[\d.]+) (-?[\d.]+) (-?[\d.]+)", line)
        if m and cur == "BugIt": row["pose"] = "%.0f %.0f %.0f" % tuple(float(g) for g in m.groups()); continue
        # the same position is logged a second time in the next line ("?BugLoc=X=-495.000 Y=2475.000 Z=-1065.517"): when another thread's output cut the first one (host-b, 2026-12-26: "BugItGUE_PROFILER!...\no -495.000000 ...") the second one gives it
        m = re.search(r"LogCheatManager: \?BugLoc=X=(-?[\d.]+) Y=(-?[\d.]+) Z=(-?[\d.]+)", line)
        if m and cur == "BugIt" and row["pose"] == "?": row["pose"] = "%.0f %.0f %.0f" % tuple(float(g) for g in m.groups()); continue
        m = re.search(r"\]\d+\) (\w+) \S+PersistentLevel\.(\S+?)\.(\w+) = (.*)$", line)
        if m:
            cls, obj, prop, val = m.groups()
            if prop == "Health": row["hp"].append("%s=%s" % (obj, val.strip()))
            elif prop == "MovementMode": row["mm"].append(val.strip())
            elif prop == "LastGameVolume": row["gv"].append(short(val))
            elif prop == "PhysicsVolume" and ("Character" in obj): row["pv"].append(short(val.split(":")[-1]))
            continue
last = None
for test, r in [(t, r) for t, r in rows if keep(r["f"])]:
    if test != last: print("-- %s" % test); last = test
    print("   f%-5d pose=(%s) health=%s move=%s capsulePhysVol=%s lastGameVol=%s" % (r["f"], r["pose"], ",".join(r["hp"]) or "NO-UTCharacter", ",".join(r["mm"]) or "-", ",".join(r["pv"]) or "-", ",".join(r["gv"]) or "-"))
