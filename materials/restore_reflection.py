"""Reflection-capture reconstruction leg (generic, all maps).

The original maps ship Sphere/BoxReflectionCapture probes (77-map dump census:
492 sphere + 38 box components) that control specular/metal ambient; the
reconstruction dropped ALL of them -> metals and glossy surfaces read wrong
(specular falls back to the SkyLight alone).  This leg respawns every capture
actor from the dump with its authored transform, influence volume and
brightness.

HONESTY NOTE: the pipeline's editor runs under -nullrhi, so the probes' HDR
capture DATA cannot be rendered here; unbuilt captures contribute nothing on a
desktop client until a real-RHI editor pass (e.g. the GPU-Lightmass rebake leg,
whose BuildReflectionCaptures step now has actors to build) captures them.
Placing them is still the prerequisite + costs nothing, and keeps the umap
faithful for any editor/bake workflow.

env: MAPPORT_OUTPKG=/Game/RecoveredMaps/<Map>  MAPPORT_JSON=<actors dump json>
     MAPPORT_STATUS=<status file>
"""
import unreal, os, json, re, sys
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ.get("MAPPORT_JSON", "")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/restore_reflection_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("REFL: " + str(s))

def sset(o, p, v):
    try:
        o.set_editor_property(p, v); return True
    except Exception as ex:
        m("  set %s failed: %r" % (p, ex)); return False

caps = []   # (kind, actor_name, props)
if JSON_IN and os.path.exists(JSON_IN):
    for c in json.load(open(JSON_IN, encoding="utf-8")):
        t = c.get("Type", "")
        if t not in ("SphereReflectionCaptureComponent", "BoxReflectionCaptureComponent"):
            continue
        p = c.get("Properties", {}) or {}
        if p.get("AttachParent"):
            continue   # BP-internal capture; the BP class recreates its own
        outer = c.get("Outer")
        oname = outer.get("ObjectName", "") if isinstance(outer, dict) else str(outer or "")
        mm = re.search(r"PersistentLevel\.([^.']+)", oname)
        name = mm.group(1) if mm else (oname or "Cap%d" % len(caps))
        caps.append(("box" if t.startswith("Box") else "sphere", name, p))
m("dump reflection captures: %d" % len(caps))
if not caps:
    m("no reflection captures in dump; nothing to do")
    m("done")
    sys.exit(0)

world = ue.load_map(PKG)
eas = ue.actors()

# idempotent: remove captures we previously restored
for a in list(eas.get_all_level_actors()):
    if a.get_actor_label().startswith("RESTORED_REFL_"):
        eas.destroy_actor(a)

def vf(d, k, dv=0.0):
    try: return float((d or {}).get(k, dv))
    except Exception: return dv

spawned = 0
for kind, name, p in caps:
    loc = p.get("RelativeLocation") or {}
    rot = p.get("RelativeRotation") or {}
    cls = unreal.BoxReflectionCapture if kind == "box" else unreal.SphereReflectionCapture
    a = eas.spawn_actor_from_class(
        cls,
        unreal.Vector(vf(loc, "X"), vf(loc, "Y"), vf(loc, "Z")),
        unreal.Rotator(roll=vf(rot, "Roll"), pitch=vf(rot, "Pitch"), yaw=vf(rot, "Yaw")))
    if a is None:
        m("spawn FAILED for %s (%s)" % (name, kind))
        continue
    a.set_actor_label("RESTORED_REFL_" + name)
    sc = p.get("RelativeScale3D")
    if sc:
        a.set_actor_scale3d(unreal.Vector(vf(sc, "X", 1.0), vf(sc, "Y", 1.0), vf(sc, "Z", 1.0)))
    cc = a.get_editor_property("capture_component")
    sset(cc, "brightness", vf(p, "Brightness", 1.0))
    if kind == "sphere":
        sset(cc, "influence_radius", vf(p, "InfluenceRadius", 3000.0))
    else:
        sset(cc, "box_transition_distance", vf(p, "BoxTransitionDistance", 100.0))
    spawned += 1
    m("spawned %s capture %s brightness=%.2f" % (kind, name, vf(p, "Brightness", 1.0)))

m("reflection captures restored=%d/%d (capture DATA needs a real-RHI build pass)"
  % (spawned, len(caps)))
ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
