"""bp_props_probe.py: do a built map's Blueprint actors carry the AUTHOR's instance properties?  Read-only (never saves).

For every source actor (dump MAPPORT_JSON, Outer PersistentLevel) whose class name contains MAPPORT_PROBE_CLASS (default
"Generic_Lift"): the live actor of that class nearest to the source position (<= 5 uu), and for each scalar instance
property of the dump (numbers, bools, vectors, asset references; component references are skipped) the source value next
to the live one.  Written for the lifts (CTF-Face2-UT99_metal-4, FR-Cliffhanger): import_gameplay.py logged SPAWN-FAIL for
them, the actors exist all the same - with which travel?  Status (MAPPORT_STATUS):
  ACTOR <source name> -> <live label> (<live name>) | ACTOR <source name> -> MISSING
    PROP <name> src=<v> live=<v> SAME|DIFF|UNREAD
  BPPROPS-CHECK OK class=<c> source=N matched=N props=P diff=0  |  BPPROPS-CHECK FAIL ... missing=M diff=D unread=U
"""
import unreal, os, json, re
import sys as _sys
_sys.path.insert(0, os.environ.get("MAPPORT_WORK", ""))
import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; open(SF, "w").close()
SUB = os.environ.get("MAPPORT_PROBE_CLASS", "Generic_Lift")
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
ex = json.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
def cls_of(e):
    return (e.get("ClassPath") or e.get("Type") or "").rsplit(".", 1)[-1]
def by_ref(ref):
    mm = re.search(r"\.(\d+)$", (ref or {}).get("ObjectPath", "") or "")
    return ex[int(mm.group(1))] if mm and int(mm.group(1)) < len(ex) else None
def snake(k):
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", k).replace(" ", "_").lower()
def norm_src(v):
    if v is None: return "None"
    if isinstance(v, bool): return str(v)
    if isinstance(v, (int, float)): return "%.3f" % float(v)
    if isinstance(v, dict):
        if set(v) >= {"X", "Y", "Z"}: return "(%.1f,%.1f,%.1f)" % (v["X"], v["Y"], v["Z"])
        if "ObjectPath" in v:
            if "PersistentLevel." in str(v.get("ObjectName", "")): return None      # component / level reference
            return re.sub(r"\.\d+$", "", v["ObjectPath"]).rsplit("/", 1)[-1].split(".")[-1]
        return None
    if isinstance(v, str):
        mm = re.match(r"^\w+::NewEnumerator(\d+)$", v)
        return mm.group(1) if mm else v.split("::")[-1]
    return None
def norm_live(v):
    if v is None: return "None"
    if isinstance(v, bool): return str(v)
    if isinstance(v, (int, float)): return "%.3f" % float(v)
    if isinstance(v, unreal.Vector): return "(%.1f,%.1f,%.1f)" % (v.x, v.y, v.z)
    if isinstance(v, unreal.Object): return v.get_name()
    if isinstance(v, unreal.EnumBase): return str(int(v.value))
    return str(v)
world = ue.load_map(os.environ["MAPPORT_OUTPKG"])
live = [a for a in ue.actors().get_all_level_actors() if SUB in a.get_class().get_name()]
m("map %s class~%s live=%d: %s" % (os.environ["MAPPORT_OUTPKG"], SUB, len(live), " ".join("%s[%s]" % (a.get_actor_label(), a.get_name()) for a in live)))
used = set(); nsrc = miss = nprop = diff = unread = 0
for e in ex:
    if not isinstance(e, dict) or e.get("Outer") != "PersistentLevel" or SUB not in cls_of(e): continue
    nsrc += 1; p = e.get("Properties") or {}
    rp = ((by_ref(p.get("RootComponent")) or {}).get("Properties")) or {}
    L = rp.get("RelativeLocation") or {}; sl = (float(L.get("X", 0)), float(L.get("Y", 0)), float(L.get("Z", 0)))
    best = None
    for a in live:
        if a.get_path_name() in used: continue
        l = a.get_actor_location(); d = abs(l.x - sl[0]) + abs(l.y - sl[1]) + abs(l.z - sl[2])
        if d <= 5.0 and (best is None or d < best[0]): best = (d, a)
    if best is None:
        miss += 1; m("ACTOR %s at (%.1f,%.1f,%.1f) -> MISSING" % (e.get("Name"), sl[0], sl[1], sl[2])); continue
    a = best[1]; used.add(a.get_path_name())
    sc = a.get_actor_scale3d(); S = rp.get("RelativeScale3D") or {"X": 1.0, "Y": 1.0, "Z": 1.0}
    m("ACTOR %s at (%.1f,%.1f,%.1f) -> %s (%s) scale src=(%.2f,%.2f,%.2f) live=(%.2f,%.2f,%.2f)" % (
        e.get("Name"), sl[0], sl[1], sl[2], a.get_actor_label(), a.get_name(), S["X"], S["Y"], S["Z"], sc.x, sc.y, sc.z))
    for k in sorted(p):
        if k in ("RootComponent", "BlueprintCreatedComponents", "InstanceComponents"): continue
        s = norm_src(p[k])
        if s is None: continue
        nprop += 1; lv = None; got = False
        for pn in (k, snake(k), snake(k[1:]) if re.match(r"^b[A-Z]", k) else k):
            try:
                lv = a.get_editor_property(pn); got = True; break
            except Exception:
                pass
        if not got:
            unread += 1; m("  PROP %s src=%s live=? UNREAD" % (k, s)); continue
        l = norm_live(lv); same = (l == s)
        if not same: diff += 1
        m("  PROP %s src=%s live=%s %s" % (k, s, l, "SAME" if same else "DIFF"))
    # component variables of the Blueprint (None = the construction script cannot have used them) and the meshes shown
    for k in sorted(p):
        v = p[k]
        if isinstance(v, dict) and "PersistentLevel." in str(v.get("ObjectName", "")):
            try: cv = a.get_editor_property(k); m("  VAR %s = %s" % (k, cv.get_name() if cv else None))
            except Exception: m("  VAR %s UNREAD" % k)
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh"); r = c.get_editor_property("relative_location")
        m("  COMP %s mesh=%s rel=(%.1f,%.1f,%.1f)" % (c.get_name(), sm.get_name() if sm else None, r.x, r.y, r.z))
info = "class=%s source=%d matched=%d props=%d diff=%d missing=%d unread=%d extra_live=%d" % (SUB, nsrc, nsrc - miss, nprop, diff, miss, unread, len(live) - len(used))
m(("BPPROPS-CHECK OK " if nsrc and not (miss or diff or unread or len(live) != len(used)) else "BPPROPS-CHECK FAIL ") + info)
m("done")
