"""AUTO-HEAL executor for self_audit heal plans (UE5.8 UT editor, headless).

Consumes <MAP>-heal-plan.json written by self_audit.py and applies the
DETERMINISTIC fixes in-editor.  Non-deterministic findings stay FLAGGED in the
self-audit report - this script never guesses.

Supported actions:
  rebind-mesh-materials  recovered mesh whose slot materials came back empty
                         (renders the generic dark default): rebind every
                         empty/default slot to the visible recovered-PBR
                         substitute (or sandstone fallback) so the mesh can
                         never render invisible/mossy-dark.
  fallback-material      bind an explicit visible material to a component slot
                         (entries: {actor_label, slot, material}).
  add-to-closure         append a package to <MAP>-closure.txt so the pak step
                         ships it (fixes 'not available' at runtime).
  recover-asset          NOT handled here (needs the CUE4Parse dumper) - the
                         entry is re-emitted to <MAP>-heal-remaining.json for
                         the convert_map.sh recover leg to pick up.

env: MAPPORT_OUTPKG, MAPPORT_HEALPLAN, MAPPORT_STATUS, MAPPORT_WORKDIR
"""
import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ["MAPPORT_OUTPKG"]
PLAN = os.environ["MAPPORT_HEALPLAN"]
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/heal_status.txt")
W = os.environ.get("MAPPORT_WORKDIR", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport"))
MAP = PKG.rsplit("/", 1)[1]

open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("HEAL: " + str(s))

plan = json.load(open(PLAN))
m("plan entries=%d" % len(plan))

FALLBACKS = ["/Game/RecoveredMaps/M_RecoveredPBR",
             "/Game/StarterContent/Materials/M_Rock_Sandstone"]
def visible_fallback():
    for p in FALLBACKS:
        if ue.asset_exists(p):
            return ue.assets.load_asset(p)
    return unreal.load_asset("/Engine/BasicShapes/BasicShapeMaterial")

DEFAULT_BAD = {"M_Temple_Asset_Master", "WorldGridMaterial"}

healed, remaining, dirty_pkgs = 0, [], set()
world_dirty = False
world = None

for e in plan:
    act = e.get("action")
    if act == "rebind-mesh-materials":
        tgt = e.get("mesh")
        if not tgt or not ue.asset_exists(tgt):
            remaining.append(e); continue
        mesh = ue.assets.load_asset(tgt)
        if not isinstance(mesh, unreal.StaticMesh):
            remaining.append(e); continue
        fb = visible_fallback()
        nset = 0
        mats = mesh.get_editor_property("static_materials")
        for i, sm in enumerate(mats):
            mi = sm.get_editor_property("material_interface")
            if mi is None or mi.get_name() in DEFAULT_BAD:
                sm.set_editor_property("material_interface", fb)
                nset += 1
        if nset:
            mesh.set_editor_property("static_materials", mats)
            ue.assets.save_asset(tgt)
            healed += 1
            m("rebound %d empty/default slots on %s -> %s" % (nset, tgt, fb.get_name()))
        else:
            m("no empty/default slots on %s (already healthy)" % tgt)
    elif act == "fallback-material":
        if world is None:
            world = ue.load_map(PKG)
        eas = ue.actors()
        label = e.get("actor_label")
        found = False
        for a in eas.get_all_level_actors():
            if a.get_actor_label() != label:
                continue
            for c in a.get_components_by_class(unreal.StaticMeshComponent):
                mat = None
                mp = e.get("material")
                if mp and ue.asset_exists(mp):
                    mat = ue.assets.load_asset(mp)
                c.set_material(int(e.get("slot", 0)), mat or visible_fallback())
                found = True
                world_dirty = True
        m("fallback-material %s slot=%s found=%s" % (label, e.get("slot", 0), found))
        healed += int(found)
        if not found:
            remaining.append(e)
    elif act == "add-to-closure":
        cf = os.path.join(W, "%s-closure.txt" % MAP)
        pkgs = set()
        if os.path.exists(cf):
            pkgs = {l.strip() for l in open(cf) if l.strip()}
        if e["package"] not in pkgs:
            with open(cf, "a") as f:
                f.write(e["package"] + "\n")
            m("closure += %s" % e["package"])
        healed += 1
    else:
        remaining.append(e)

if world_dirty:
    ok = ue.save_map(world, PKG)
    m("save_map ok=%s" % ok)

if remaining:
    rp = os.path.join(W, "%s-heal-remaining.json" % MAP)
    json.dump(remaining, open(rp, "w"), indent=1)
    m("remaining (needs dumper/convert re-run)=%d -> %s" % (len(remaining), rp))
m("healed=%d" % healed)
m("done")
