#!/usr/bin/env python3
"""t3d_lost_census.py [work dir] - which actors did a faithful T3D import lose?  Read-only, no editor.

For every <Map>_faithful.txt / <Map>_faithful_lights.txt in the work dir (the later one = the map's last import):
  shortfall = (t3d actors - replaced) - (actors after - actors before)   from the status lines
  absent    = actors of the T3D (<Map>-faithful[-lights].t3d) that are not in <Map>-faithful.json "restored"
One TSV line per map: map, last leg, t3d actors, shortfall, first actor (class name), first actor absent?,
all absent actors.  A status file that already carries a T3D-IMPORT line (faithful_restore.py with the guard)
is reported with that line.
"""
import sys, os, re, glob, json
W = sys.argv[1] if len(sys.argv) > 1 else "."
rows = []
for st in sorted(glob.glob(os.path.join(W, "*_faithful.txt"))):
    M = os.path.basename(st)[:-len("_faithful.txt")]
    legs = [(st, os.path.join(W, M + "-faithful.t3d"))]
    sl = os.path.join(W, M + "_faithful_lights.txt")
    if os.path.exists(sl):
        legs.append((sl, os.path.join(W, M + "-faithful-lights.t3d")))
    legs = [l for l in legs if os.path.exists(l[0])]
    legs.sort(key=lambda l: os.path.getmtime(l[0]))
    sf, t3d = legs[-1]
    txt = open(sf, errors="replace").read()
    if "\ndone" not in "\n" + txt:
        rows.append((M, os.path.basename(sf), "-", "-", "-", "-", "leg has no done marker")); continue
    n_t3d = re.search(r"^t3d actors=(\d+)", txt, re.M)
    rep = re.search(r"'replaced': (\d+)", txt)
    imp = re.search(r"^imported: actors (\d+) -> (\d+)", txt, re.M)
    guard = re.search(r"^T3D-IMPORT .*", txt, re.M)
    short = "-"
    if n_t3d and imp:
        short = (int(n_t3d.group(1)) - (int(rep.group(1)) if rep else 0)) - (int(imp.group(2)) - int(imp.group(1)))
    acts = []
    if os.path.exists(t3d):
        acts = re.findall(r"^\s*Begin Actor Class=(\S+) Name=(\S+)", open(t3d, errors="replace").read(), re.M)
    restored = None
    jf = os.path.join(W, M + "-faithful.json")
    if os.path.exists(jf) and os.path.getmtime(jf) >= os.path.getmtime(sf) - 5:
        try: restored = json.load(open(jf))["restored"]
        except Exception: pass
    first = "%s %s" % (acts[0][0].split(".")[-1], acts[0][1]) if acts else "-"
    if restored is None:
        absent, first_absent = ["(no current restoration record)"], "?"
    else:
        absent = ["%s %s" % (c.split(".")[-1], n) for c, n in acts if n not in restored]
        first_absent = "yes" if acts and acts[0][1] not in restored else "no"
    rows.append((M, os.path.basename(sf).replace(M + "_", "").replace(".txt", ""), len(acts) if acts else (n_t3d.group(1) if n_t3d else 0),
                 short, first, first_absent, (guard.group(0) + " | " if guard else "") + ", ".join(absent)))
print("map\tlast_leg\tt3d_actors\tshortfall\tfirst_actor\tfirst_absent\tabsent_from_record")
for r in rows:
    print("\t".join(str(x) for x in r))
lost = [r for r in rows if r[5] == "yes"]
print("# maps=%d first actor absent=%d shortfall>0=%d" % (len(rows), len(lost), sum(1 for r in rows if isinstance(r[3], int) and r[3] > 0)))
