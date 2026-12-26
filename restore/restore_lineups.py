"""Faithful LineUpZone + pre-game (loading) camera restore.

Two distinct cameras drive the pre-match experience and BOTH must be restored:

1. The PRE-GAME / waiting screen ("Pre-Game 00:00", before the player readies
   up): the spectator pawn is placed via UTWorldSettings::GetLoadingCameraPosition
   (UTPlayerController::SetInitialLocationAndRotation, UTLocalPlayer::CalcSceneView).
   If the map has no UTSpectatorCamera actor and LoadingCameraLocation is zero the
   spectator sits at the WORLD ORIGIN inside geometry -> the "wrong pre-game
   camera".  Fix: restore the dump's authentic LoadingCameraLocation /
   UTSpectatorCamera actors when present; otherwise derive the loading pose from
   the Intro LineUpZone's composed camera transform (the author's own intro
   framing).  NEVER zero it.

2. The INTRO LINE-UP cinematic camera: AUTLineUpZone::BeginPlay ->
   CallAppropriateCreate REGENERATES CameraLocation and SpawnLocations from the
   5.8 LineUpZone_C CDO defaults unless bUseCustomCameraTransform /
   bUseCustomSpawnList are true, and SnapToFloor() PHYSICALLY MOVES the zone at
   runtime when bSnapToFloor (BP CDO default TRUE) against OUR approximate
   collision.  The dump's baked instance values ARE the authentic 4.15 runtime
   result, so pin them: set both bUseCustom* flags TRUE, apply the dump
   CameraLocation/SpawnLocations, and force bSnapToFloor=false (the dump root
   transform already carries the author-time snap).

Status line "loading_cam=..." reports the source of the pre-game pose
(worldsettings | spectator_cam[N] | intro_zone | kept_existing | NONE).

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
"""
import unreal, os, json, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/restore_lineups_status.txt")
ZONE_CLASS = os.environ.get("MAPPORT_LINEUP_CLASS", "/Game/RestrictedAssets/Blueprints/LineUpZone")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("LINEUP2: " + str(s))

exports = json.load(open(JSON_IN, encoding="utf-8"))

def export_by_path(op):
    mm = re.search(r"\.(\d+)$", op or "")
    if mm:
        i = int(mm.group(1))
        if 0 <= i < len(exports):
            return exports[i]
    return None

def vec(d, dflt=(0, 0, 0)):
    if not isinstance(d, dict):
        return unreal.Vector(*dflt)
    return unreal.Vector(float(d.get("X", 0)), float(d.get("Y", 0)), float(d.get("Z", 0)))

def quat_rot(q):
    if not isinstance(q, dict):
        return unreal.Rotator(0, 0, 0)
    qq = unreal.Quat(float(q.get("X", 0)), float(q.get("Y", 0)), float(q.get("Z", 0)), float(q.get("W", 1)))
    return qq.rotator()

def rotd(d):
    if not isinstance(d, dict):
        return unreal.Rotator(0, 0, 0)
    return unreal.Rotator(roll=float(d.get("Roll", 0)), pitch=float(d.get("Pitch", 0)),
                          yaw=float(d.get("Yaw", 0)))

def transform(t):
    tr = unreal.Transform()
    if isinstance(t, dict):
        if t.get("Translation"):
            tr.translation = vec(t["Translation"])
        if t.get("Rotation"):
            tr.rotation = quat_rot(t["Rotation"]).quaternion()
        if t.get("Scale3D"):
            tr.scale3d = vec(t["Scale3D"], (1, 1, 1))
    return tr

def setp(obj, names, value):
    """set_editor_property under the first accepted name (python name mangling of
    bXxx bools varies); returns the name used or None."""
    for n in names:
        try:
            obj.set_editor_property(n, value)
            return n
        except Exception:
            continue
    return None

world = ue.load_map(PKG)
eas = ue.actors()

# ---- gather dump-side sources ------------------------------------------------
ws_export = None
dump_spec_cams = []
for e in exports:
    if e.get("Outer") != "PersistentLevel":
        continue
    if e.get("Type") == "UTWorldSettings" or e.get("Name") == "UTWorldSettings":
        ws_export = e
    if e.get("Type") == "UTSpectatorCamera" or (e.get("Type") or "").startswith("UTSpectatorCamera"):
        dump_spec_cams.append(e)

# ---- remove previous zone attempts (spectator cam decided later) -------------
for a in list(eas.get_all_level_actors()):
    n = a.get_class().get_name()
    if n.startswith("LineUpZone"):
        m("removing %s (%s)" % (a.get_actor_label(), n))
        eas.destroy_actor(a)

cls = ue.assets.load_blueprint_class(ZONE_CLASS)
m("zone class loaded=%s" % (cls is not None))

restored = 0
intro_pose = None   # (Vector, Rotator) composed world pose of the Intro zone camera
zone_actors = []
for e in exports:
    if not (e.get("Name", "").startswith("LineUpZone") and e.get("Outer") == "PersistentLevel"):
        continue
    p = e.get("Properties", {}) or {}
    root = export_by_path((p.get("RootComponent") or {}).get("ObjectPath"))
    rp = (root or {}).get("Properties", {}) or {}
    loc = vec(rp.get("RelativeLocation"))
    rot = rotd(rp.get("RelativeRotation"))
    scale = vec(rp.get("RelativeScale3D"), (1, 1, 1))
    a = eas.spawn_actor_from_class(cls, loc, rot)
    a.set_actor_label("RESTORED_" + e["Name"])
    if (scale.x, scale.y, scale.z) != (1, 1, 1):
        a.set_actor_scale3d(scale)
    applied = []

    # --- pin authentic values BEFORE applying them: with these flags false the
    # game (and the editor's own PostEditChange hooks) REGENERATE CameraLocation
    # / SpawnLocations from the 5.8 CDO defaults at BeginPlay.  The dump's baked
    # values are the authentic 4.15 runtime result, so mark them custom.
    if p.get("CameraLocation") is not None:
        n = setp(a, ("use_custom_camera_transform", "b_use_custom_camera_transform", "bUseCustomCameraTransform"), True)
        applied.append("custom_cam_flag=%s" % n)
    if isinstance(p.get("SpawnLocations"), list) and p["SpawnLocations"]:
        n = setp(a, ("use_custom_spawn_list", "b_use_custom_spawn_list", "bUseCustomSpawnList"), True)
        applied.append("custom_spawn_flag=%s" % n)

    # bIsTeamSpawnList BEFORE values: its PostEditChange toggles the custom flags
    # off/on and would regenerate (=discard) already-applied custom values.
    if "bIsTeamSpawnList" in p:
        n = setp(a, ("is_team_spawn_list", "b_is_team_spawn_list", "bIsTeamSpawnList"), bool(p["bIsTeamSpawnList"]))
        applied.append("team_list(%s)=%s" % (p["bIsTeamSpawnList"], n))

    # ZoneType (unserialized = class default INTRO, leave alone)
    zt = p.get("ZoneType")
    zone_type_val = None
    if isinstance(zt, str):
        raw = zt.split("::")[-1]
        cands = [raw.upper(), re.sub(r"(?<!^)(?=[A-Z])", "_", raw).upper()]
        for name in cands:
            if hasattr(unreal.LineUpTypes, name):
                a.set_editor_property("zone_type", getattr(unreal.LineUpTypes, name))
                applied.append("zone_type=" + name)
                zone_type_val = name
                break
        if zone_type_val is None:
            m("  zone_type %s unresolved (tried %s)" % (raw, cands))
    else:
        zone_type_val = "INTRO"  # BP CDO default

    # CameraLocation transform (THE authentic intro camera, baked by the 4.15 editor)
    cam_tf = None
    if p.get("CameraLocation") is not None:
        try:
            cam_tf = transform(p["CameraLocation"])
            a.set_editor_property("camera_location", cam_tf)
            applied.append("camera_location")
        except Exception as ex:
            m("  camera_location failed %r" % ex)

    # SpawnLocations array
    if isinstance(p.get("SpawnLocations"), list):
        try:
            arr = []
            for s in p["SpawnLocations"]:
                entry = unreal.LineUpSpawn()
                raw_st = (s.get("SpawnType") or "").split("::")[-1]
                for st in (raw_st.upper(), re.sub(r"(?<!^)(?=[A-Z])", "_", raw_st).upper()):
                    if hasattr(unreal.LineUpSpawnTypes, st):
                        entry.set_editor_property("spawn_type", getattr(unreal.LineUpSpawnTypes, st))
                        break
                entry.set_editor_property("location", transform(s.get("Location")))
                arr.append(entry)
            a.set_editor_property("spawn_locations", arr)
            applied.append("spawn_locations[%d]" % len(arr))
        except Exception as ex:
            m("  spawn_locations failed %r" % ex)

    # bSnapToFloor: LAST (PostEditChange runs SnapToFloor when set true).  The BP
    # CDO default is TRUE; the dump root transform already reflects the author-
    # time snap, and a live re-snap against our APPROXIMATE reconstruction
    # collision can move the zone (camera + all slots) at BeginPlay.  Pin false.
    n = setp(a, ("snap_to_floor", "b_snap_to_floor", "bSnapToFloor"), False)
    applied.append("snap=false(%s)" % n)

    # GameObjectiveReference (zone selection in CTF/FlagRun): best-effort re-link
    gor = p.get("GameObjectiveReference")
    if isinstance(gor, dict) and gor.get("ObjectName"):
        want = gor["ObjectName"].split(".")[-1].rstrip("'")
        target = None
        for cand in eas.get_all_level_actors():
            if want in cand.get_actor_label() or cand.get_name() == want:
                target = cand
                break
        if target is not None:
            n = setp(a, ("game_objective_reference", "GameObjectiveReference"), target)
            applied.append("objective=%s(%s)" % (want, n))
        else:
            m("  GameObjectiveReference %s NOT resolved" % want)

    # compose the zone camera's world pose (root o CameraLocation) for the
    # pre-game loading camera derivation
    if zone_type_val == "INTRO" and cam_tf is not None:
        root_tf = unreal.Transform(loc, rot, unreal.Vector(1, 1, 1))
        world_tf = unreal.MathLibrary.compose_transforms(cam_tf, root_tf)
        intro_pose = (world_tf.translation, world_tf.rotation.rotator())

    m("restored %s at %s: %s" % (e["Name"], loc, applied))
    zone_actors.append(a)
    restored += 1

m("zones restored=%d" % restored)

# ---- pre-game / loading camera ----------------------------------------------
# Priority: dump WorldSettings LoadingCameraLocation > dump UTSpectatorCamera
# actors > Intro zone camera pose > keep whatever the map already has (e.g. the
# synthetic overview camera).  NOTE: any UTSpectatorCamera actor OVERRIDES
# LoadingCameraLocation in UTWorldSettings::GetLoadingCameraPosition, so the
# synthetic one is deleted whenever an authentic/derived pose exists.
loading_src = "NONE"
wsp = (ws_export or {}).get("Properties", {}) or {}
existing_spec = [a for a in eas.get_all_level_actors() if a.get_class().get_name() == "UTSpectatorCamera"]

def set_loading(loc_v, rot_v, src):
    global loading_src
    try:
        ws = world.get_world_settings() if hasattr(world, "get_world_settings") else None
        if ws is None:
            ws = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world().get_world_settings()
        ws.set_editor_property("loading_camera_location", loc_v)
        ws.set_editor_property("loading_camera_rotation", rot_v)
        loading_src = src
        m("loading camera <- %s: loc=(%.0f,%.0f,%.0f) yaw=%.1f pitch=%.1f" %
          (src, loc_v.x, loc_v.y, loc_v.z, rot_v.yaw, rot_v.pitch))
        return True
    except Exception as ex:
        m("loading camera set failed %r" % ex)
        return False

if wsp.get("LoadingCameraLocation"):
    lv = vec(wsp["LoadingCameraLocation"])
    if not (lv.x == 0 and lv.y == 0 and lv.z == 0):
        set_loading(lv, rotd(wsp.get("LoadingCameraRotation")), "worldsettings")

if loading_src == "NONE" and dump_spec_cams:
    # authentic spectator cameras: restore them (they also feed the spectator
    # slide-out camera list); GetLoadingCameraPosition will pick them up itself.
    for a in existing_spec:
        m("removing synthetic %s" % a.get_actor_label())
        eas.destroy_actor(a)
    n_ok = 0
    for e in dump_spec_cams:
        p = e.get("Properties", {}) or {}
        root = export_by_path((p.get("RootComponent") or {}).get("ObjectPath"))
        rp = (root or {}).get("Properties", {}) or {}
        c = eas.spawn_actor_from_class(unreal.UTSpectatorCamera, vec(rp.get("RelativeLocation")), rotd(rp.get("RelativeRotation")))
        c.set_actor_label("RESTORED_" + e.get("Name", "UTSpectatorCamera"))
        if "bLoadingCamera" in p:
            setp(c, ("loading_camera", "b_loading_camera", "bLoadingCamera"), bool(p["bLoadingCamera"]))
        if p.get("CamLocationName"):
            setp(c, ("cam_location_name", "CamLocationName"), str(p["CamLocationName"]))
        n_ok += 1
    loading_src = "spectator_cam[%d]" % n_ok
    m("restored %d authentic UTSpectatorCamera actors" % n_ok)

if loading_src == "NONE" and intro_pose is not None:
    if set_loading(intro_pose[0], intro_pose[1], "intro_zone"):
        for a in existing_spec:
            m("removing synthetic %s (intro-zone pose wins)" % a.get_actor_label())
            eas.destroy_actor(a)

if loading_src == "NONE":
    if existing_spec:
        loading_src = "kept_existing"
        m("no authentic pre-game pose in dump; KEEPING existing spectator camera(s)")
    else:
        m("WARNING: no pre-game camera source at all (origin fallback in client)")

m("loading_cam=%s" % loading_src)
ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
