"""reconstruct_bp_gadgets.py -- replace dropped gameplay Blueprints with their
native UT equivalents.

import_map2 cannot recreate BlueprintCreatedComponents (the source BP class is
never recovered), so gameplay gadgets built as Blueprints -- elevators, etc. --
vanish from the reconstructed map.  This leg detects them in the source dump and
spawns the matching NATIVE UT class configured from the dump's parameters.

Extensible: GADGETS is a registry of (name, class-name/label patterns, handler).
First gadget = LIFT -> AUTLiftAuto.

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
"""
import unreal, os, json, re

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/reconstruct_bp_gadgets.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("GADGET: " + str(s))

exports = json.load(open(JSON_IN, encoding="utf-8"))

def resolve(ref, want_type=None):
    if not isinstance(ref, dict):
        return None
    p = ref.get("ObjectPath", "") or ""
    if "." in p:
        try:
            i = int(p.rsplit(".", 1)[1])
        except ValueError:
            i = -1
        if 0 <= i < len(exports):
            e = exports[i]
            if want_type is None or e.get("Type") == want_type:
                return e
    return None

def vec(dct, dflt=(0.0, 0.0, 0.0)):
    if not isinstance(dct, dict):
        return unreal.Vector(*dflt)
    return unreal.Vector(dct.get("X", dflt[0]), dct.get("Y", dflt[1]), dct.get("Z", dflt[2]))

def rot(dct):
    if not isinstance(dct, dict):
        return unreal.Rotator()
    return unreal.Rotator(roll=dct.get("Roll", 0.0), pitch=dct.get("Pitch", 0.0), yaw=dct.get("Yaw", 0.0))

def mesh_path(ref):
    """Resolve a StaticMesh ObjectPath -> /Game path (or None)."""
    if not isinstance(ref, dict):
        return None
    op = ref.get("ObjectPath") or ""
    op = op.split(".")[0]
    if op.startswith("UnrealTournament/Content/"):
        op = "/Game/" + op[len("UnrealTournament/Content/"):]
    return op if op.startswith("/Game/") or op.startswith("/Engine/") else None

def children(actor_name):
    return [e for e in exports if e.get("Outer") == actor_name]

world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

# idempotency: drop any gadget this leg spawned on a prior run
for a in list(eas.get_all_level_actors()):
    try:
        if a.get_actor_label().startswith("Recon_Gadget_"):
            eas.destroy_actor(a)
    except Exception:
        pass

def remove_placed(base_name):
    """Destroy the dead import stub for a BP actor (label carries its dump name)."""
    n = 0
    for a in list(eas.get_all_level_actors()):
        try:
            if base_name in a.get_actor_label() and not a.get_actor_label().startswith("Recon_Gadget_"):
                eas.destroy_actor(a); n += 1
        except Exception:
            pass
    return n

# ============================ LIFT ========================================
def handle_lift(e):
    name = str(e.get("Name"))
    P = e.get("Properties", {}) or {}
    rc = resolve(P.get("RootComponent"))
    rcp = (rc.get("Properties", {}) if rc else {}) or {}
    home_loc = vec(rcp.get("RelativeLocation"))
    home_rot = rot(rcp.get("RelativeRotation"))

    # --- platform mesh: 'Lift Mesh' prop, else a child StaticMeshComponent's mesh
    mp = mesh_path(P.get("Lift Mesh"))
    if mp is None:
        for c in children(name):
            if c.get("Type") == "StaticMeshComponent":
                mp = mesh_path((c.get("Properties", {}) or {}).get("StaticMesh"))
                if mp:
                    break
    platform = unreal.load_asset(mp) if mp else None

    # --- LiftEndOffset (world-space travel to TOP), best source first ---------
    offset = None; src = None
    #  (a) explicit 'Lift Destination' FVector property (the BP author's setting)
    ld = P.get("Lift Destination")
    if isinstance(ld, dict) and any(abs(ld.get(k, 0.0)) > 1.0 for k in ("X", "Y", "Z")):
        offset = vec(ld); src = "Lift Destination prop"
    #  (b) a child component named Destination/Top/End with a nonzero rel-loc
    if offset is None:
        for c in children(name):
            cn = str(c.get("Name", "")).lower()
            if any(k in cn for k in ("destination", "top", "end", "preview")):
                L = (c.get("Properties", {}) or {}).get("RelativeLocation")
                if isinstance(L, dict) and any(abs(L.get(k, 0.0)) > 1.0 for k in ("X", "Y", "Z")):
                    offset = vec(L); src = "component '%s' rel-loc" % c.get("Name"); break
    #  (c) UTReachSpec_Lift endpoints: top nav Z - bottom nav Z along the shaft
    if offset is None:
        zs = []
        for rs in exports:
            if rs.get("Type") == "UTReachSpec_Lift":
                rp = rs.get("Properties", {}) or {}
                for key in ("LiftCenter", "LiftExitLoc"):
                    v = rp.get(key)
                    if isinstance(v, dict):
                        zs.append(v.get("Z", 0.0))
        if len(zs) >= 2:
            offset = unreal.Vector(0.0, 0.0, max(zs) - min(zs)); src = "reachspec Z span"
    #  (d) fallback: a sane vertical guess
    if offset is None:
        offset = unreal.Vector(0.0, 0.0, 256.0); src = "fallback default"

    # --- spawn the native lift --------------------------------------------
    cls = getattr(unreal, "UTLiftAuto", None)
    if cls is None:
        m("FATAL: UTLiftAuto class not in this editor build -- rebuild editor off fix/content-recook first")
        return False
    lift = eas.spawn_actor_from_class(cls, home_loc, home_rot)
    if lift is None:
        m("FAIL spawn UTLiftAuto for %s" % name); return False
    lift.set_actor_label("Recon_Gadget_" + name)
    # PlatformMesh: the root UStaticMeshComponent named "PlatformMesh"
    if platform is not None:
        pmc = None
        for getter in (lambda: lift.get_editor_property("platform_mesh"),
                       lambda: lift.get_editor_property("root_component"),
                       lambda: lift.root_component):
            try:
                pmc = getter()
                if pmc is not None:
                    break
            except Exception:
                pmc = None
        if pmc is not None:
            try:
                pmc.set_editor_property("static_mesh", platform)
            except Exception as ex:
                m("  set PlatformMesh.static_mesh err %r" % ex)
        else:
            m("  WARN could not resolve PlatformMesh component")
    try:
        lift.set_editor_property("lift_end_offset", offset)
    except Exception as ex:
        m("  set lift_end_offset err %r" % ex)
    removed = remove_placed(name)
    m("LIFT %s -> UTLiftAuto home=(%.0f,%.0f,%.0f) offset=(%.0f,%.0f,%.0f) [%s] mesh=%s stub_removed=%d"
      % (name, home_loc.x, home_loc.y, home_loc.z, offset.x, offset.y, offset.z, src, mp, removed))
    return True

# ========================= gadget registry ================================
# each: (label, class/name regex, handler).  Extend with new native gadgets.
GADGETS = [
    ("lift", re.compile(r"(generic_?lift|lift|elevator)", re.I), handle_lift),
]

def classname(e):
    # the dumper records BP actors as Type=UObject with the class carried in Name
    return "%s %s" % (e.get("Type", ""), e.get("Name", ""))

seen = set()
counts = {}
for e in exports:
    key = str(e.get("Name"))
    if key in seen:
        continue
    for label, rx, handler in GADGETS:
        # only ACTORS (have a RootComponent); skip reach-specs/components/timelines
        if not isinstance(e.get("Properties"), dict) or "RootComponent" not in e["Properties"]:
            continue
        if rx.search(classname(e)):
            seen.add(key)
            ok = handler(e)
            counts[label] = counts.get(label, 0) + (1 if ok else 0)
            break

if counts:
    unreal.EditorLoadingAndSavingUtils.save_map(world, PKG)
m("reconstructed gadgets: %s  (no-op if empty)" % (counts or "none"))
m("done")
