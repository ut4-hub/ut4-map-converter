"""volume_credit.py -- the census credit for volumes the volume reconstruction built: pure Python (audit_census.py feeds it).

A volume counts as handled only when the SAVED level holds it: <Map>-volumes.json (volume_record.py, read-only editor step after the last saving step) lists every volume actor
of the level with class, label, bounds centre and the gameplay properties of volume_props.PROPS.  Per author volume of CREDIT_CLASSES:
  - the level must hold a volume of the same class whose label is the author's name (also Recon_Vol_<name> / RESTORED_<name>) and whose centre lies within TOL uu of the
    author's (bounding-box centre of the author's hull parts, brush transform applied);  count against count: as many in the level as the author placed, none twice;
  - every property the dump holds (volume_props.wanted) must be read from the level volume and equal (volume_props.compare): gravity, fluid, priority ...
A volume that is missing, standing elsewhere, taken twice, or whose property differs = a problem line naming the volume (the census makes it a hard finding).
A property that could not be read gives no credit (no problem line: the volume stays unhandled).  -> (credited {name: class}, problems [text])"""
import math
import volume_parts as VP
import volume_props as vp

CREDIT_CLASSES = ("UTCustomPhysicsVolume", "PhysicsVolume")
TOL = 60.0

def _label_name(lab):
    for p in ("Recon_Vol_", "RESTORED_"):
        if lab.startswith(p): return lab[len(p):]
    return lab

def author_centre(dump, name):
    """bounding-box centre of the author's hull parts in the world (loc + yaw/pitch/roll of the brush), None without hull"""
    a = VP.author_volume(dump, name)
    if not a: return None
    pts = [VP._rot_fwd(p, a["rot"], a["loc"]) for part in a["parts"] for p in part]
    if not pts: return None
    return [(min(p[i] for p in pts) + max(p[i] for p in pts)) / 2.0 for i in range(3)]

def credit(dump, record):
    authors = [e for e in dump if e.get("Type") in CREDIT_CLASSES and e.get("Name")]
    vols = list((record or {}).get("volumes") or [])
    credited, problems, taken = {}, [], set()
    for e in authors:
        name, cls = str(e["Name"]), e["Type"]
        cand = [i for i, v in enumerate(vols) if i not in taken and v.get("class") == cls and _label_name(str(v.get("label", ""))) == name]
        if not cand:
            problems.append("%s %s: not in the saved level" % (cls, name)); continue
        c = author_centre(dump, name); v = vols[cand[0]]
        if c is not None and v.get("centre"):
            d = math.dist(c, v["centre"])
            if d > TOL:
                problems.append("%s %s: stands %.0f uu from the author's place (author %s, level %s)" % (cls, name, d, [round(x) for x in c], [round(x) for x in v["centre"]])); continue
        taken.add(cand[0])
        diff, unread = vp.compare(vp.wanted(e), v.get("props") or {})
        if diff:
            problems.append("%s %s: property differs: %s" % (cls, name, "; ".join("%s author %s level %s" % (k, w, g) for k, w, g in diff))); continue
        if unread: continue            # not provable: no credit, no finding
        credited[name] = cls
    for cls in CREDIT_CLASSES:       # count against count: nothing extra of the class in the level
        n_a = sum(1 for e in authors if e["Type"] == cls); n_l = sum(1 for v in vols if v.get("class") == cls)
        if n_l > n_a: problems.append("%s: %d in the level, %d in the author's data" % (cls, n_l, n_a))
    return credited, problems
