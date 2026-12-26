"""repair_sky_material.py -- put back the material override the SOURCE level has on a sky mesh, in a level that is already built (editor leg).

FR-8-Ball-v02: the saved level carried no override on Skybox_5 (the material did not exist at that import), so the sky mesh showed its own
engine material (SkySphereMaterial: a checker).  For every sky actor of the source (bp_templates.sky_sources, non-Blueprint) the override
list of its StaticMeshComponent is read from the actor dump, and every slot whose material is in the tree and is not what the live component
carries is set.  A sky material is unlit and the sky mesh is Movable/unshadowed: no light is built from it, the BuiltData is not written.
The level is saved only when something changed (a second run changes nothing).
MAPPORT_SKYMAT_MODE=repair (default) | check.
env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS, MAPPORT_BPCLASS_DIRS.
Status: SKYMAT <actor>[slot]: set <material> | already | no material in the tree, SKYMAT-CHECK OK|FAIL n of m, done."""
import os, json, sys
import unreal
_f = globals().get("__file__") or ""
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue
import bp_templates as bt
PKG = os.environ["MAPPORT_OUTPKG"]
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/repair_sky_material.txt")
DIRS = [d for d in os.environ.get("MAPPORT_BPCLASS_DIRS", "").split(":") if d and os.path.isdir(d)]
CHECK = os.environ.get("MAPPORT_SKYMAT_MODE", "repair") == "check"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("SKYMAT: " + str(s))

def source_slots(exports, actor_name):
    """[(component name, slot, material package)] the source sets on the StaticMeshComponents of a level actor"""
    lvl = next((i for i, e in enumerate(exports) if e.get("Type") == "Level" and e.get("Name") == "PersistentLevel"), None)
    out = []
    for ai, e in enumerate(exports):
        if e.get("OuterIdx") != lvl or e.get("Name") != actor_name:
            continue
        for c in exports:
            if c.get("OuterIdx") == ai and (c.get("ClassPath") or c.get("Type") or "").endswith("StaticMeshComponent"):
                for i, mref in enumerate((c.get("Properties") or {}).get("OverrideMaterials") or []):
                    p = bt.asset_of(mref)
                    if p: out.append((c.get("Name"), i, p.split(".")[0]))
    return out

def main():
    exports = json.load(open(JSON_IN, encoding="utf-8"))
    cd = bt.ClassDumps(DIRS)
    world = ue.load_map(PKG)
    if not world:
        m("FATAL: cannot load " + PKG); return
    live = {}
    for a in ue.actors().get_all_level_actors():
        try: live.setdefault(a.get_actor_label(), a)
        except Exception: pass
    want = got = 0; changed = False
    for sk in bt.sky_sources(exports, cd):
        if sk["bp"]:
            continue
        la = live.get(sk["actor"])
        if la is None:
            continue
        comps = dict((c.get_name(), c) for c in la.get_components_by_class(unreal.StaticMeshComponent))
        for cname, slot, pkg in source_slots(exports, sk["actor"]):
            want += 1
            c = comps.get(cname) or (list(comps.values())[0] if len(comps) == 1 else None)
            if c is None:
                m("SKYMAT %s[%d]: component %s not found" % (sk["actor"], slot, cname)); continue
            cur = c.get_material(slot) if slot < c.get_num_materials() else None
            if cur is not None and cur.get_path_name().split(".")[0].lower() == pkg.lower():
                m("SKYMAT %s[%d]: already %s" % (sk["actor"], slot, pkg)); got += 1; continue
            if not ue.asset_exists(pkg):
                m("SKYMAT %s[%d]: %s is not in the tree (shows %s)" % (sk["actor"], slot, pkg, cur.get_name() if cur else None)); continue
            if CHECK:
                m("SKYMAT %s[%d]: would set %s (shows %s)" % (sk["actor"], slot, pkg, cur.get_name() if cur else None)); continue
            c.set_material(slot, unreal.load_asset(pkg))
            changed = True; got += 1
            m("SKYMAT %s[%d]: set %s (was %s)" % (sk["actor"], slot, pkg, cur.get_name() if cur else None))
    if changed:
        ok = ue.save_map(world, PKG)
        m("level saved ok=%s" % ok)
        if not ok:
            m("SKYMAT-CHECK FAIL level not saved"); m("done"); return
    m("SKYMAT-CHECK %s %d of %d sky material overrides on the live actors" % ("OK" if got == want else "FAIL", got, want))
    m("done")
try:
    main()
except Exception as ex:
    import traceback
    m("FATAL %r\n%s" % (ex, traceback.format_exc()))
