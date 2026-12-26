"""Place a UTSpectatorCamera (loading/pre-game view) for reconstructed maps that
ship none: derive an overview position from StaticMeshActor bounds, aim at the
arena center, mark bLoadingCamera, and mirror into WorldSettings
LoadingCameraLocation/Rotation. Fixes the at-origin under-floor pre-game camera
(and the spectator fall/bounce loop it causes with KillZ)."""
import unreal, os, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/spectcam_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("SPECTCAM: " + str(s))
world = ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
if any(a.get_class().get_name() == "UTSpectatorCamera" for a in actors):
    m("UTSpectatorCamera already present")
else:
    # prefer the NavMeshBoundsVolume (known-sane arena bounds); fall back to a
    # FILTERED union of StaticMeshActor bounds (sky spheres etc. have giant
    # bounds that poison a naive union - that produced a camera at x=-3.5M)
    mins = [float("inf")] * 3; maxs = [float("-inf")] * 3
    nav = [a for a in actors if a.get_class().get_name() == "NavMeshBoundsVolume"]
    if nav:
        o, e = nav[0].get_actor_bounds(only_colliding_components=False)
        for i, k in enumerate(("x", "y", "z")):
            mins[i] = getattr(o, k) - getattr(e, k)
            maxs[i] = getattr(o, k) + getattr(e, k)
    else:
        for a in actors:
            if a.get_class().get_name() != "StaticMeshActor":
                continue
            o, e = a.get_actor_bounds(only_colliding_components=False)
            if max(abs(e.x), abs(e.y), abs(e.z)) > 50000 or max(abs(o.x), abs(o.y), abs(o.z)) > 100000:
                continue    # skybox-scale outlier
            for i, k in enumerate(("x", "y", "z")):
                mins[i] = min(mins[i], getattr(o, k) - getattr(e, k))
                maxs[i] = max(maxs[i], getattr(o, k) + getattr(e, k))
    cx, cy = (mins[0]+maxs[0])/2, (mins[1]+maxs[1])/2
    # interior focus point: arena center a bit above the mid height
    cz = mins[2] + (maxs[2]-mins[2]) * 0.35
    # camera: pulled toward -X side at 70% height, looking at center
    cam = unreal.Vector(cx - (maxs[0]-mins[0])*0.30, cy, mins[2] + (maxs[2]-mins[2])*0.72)
    look = unreal.Vector(cx, cy, cz)
    d = unreal.Vector(look.x-cam.x, look.y-cam.y, look.z-cam.z)
    yaw = math.degrees(math.atan2(d.y, d.x))
    pitch = math.degrees(math.atan2(d.z, math.hypot(d.x, d.y)))
    rot = unreal.Rotator(roll=0.0, pitch=pitch, yaw=yaw)
    c = eas.spawn_actor_from_class(unreal.UTSpectatorCamera, cam, rot)
    c.set_actor_label("SpectatorCam_Overview")
    try:
        c.set_editor_property("b_loading_camera", True)
    except Exception as ex:
        m("bLoadingCamera set failed %r" % ex)
    m("camera at %s rot(p=%.1f y=%.1f)" % (cam, pitch, yaw))
    try:
        ws = ue.editor_world().get_world_settings()
        ws.set_editor_property("loading_camera_location", cam)
        ws.set_editor_property("loading_camera_rotation", rot)
        m("WorldSettings loading camera mirrored")
    except Exception as ex:
        m("worldsettings mirror failed %r" % ex)
m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
