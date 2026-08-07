"""Faithful LineUpZone restore (the ORIGINAL map's intro/intermission cameras).

The dump serializes everything needed per zone: root transform, ZoneType,
CameraLocation (FTransform) and the SpawnLocations array. Restoring these gives
the map its authentic pre-game/intermission camera + lineup staging and removes
the need for any synthetic spectator camera (which this pass also deletes).

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
"""
import unreal, os, json, re

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/restore_lineups_status.txt")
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

world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

# remove synthetic camera + any previous zone attempt
for a in list(eas.get_all_level_actors()):
    n = a.get_class().get_name()
    if n == "UTSpectatorCamera" or n.startswith("LineUpZone"):
        m("removing %s (%s)" % (a.get_actor_label(), n))
        eas.destroy_actor(a)
try:
    ws = unreal.EditorLevelLibrary.get_editor_world().get_world_settings()
    ws.set_editor_property("loading_camera_location", unreal.Vector(0, 0, 0))
except Exception:
    pass

cls = unreal.EditorAssetLibrary.load_blueprint_class(ZONE_CLASS)
m("zone class loaded=%s" % (cls is not None))

restored = 0
for e in exports:
    if not (e.get("Name", "").startswith("LineUpZone") and e.get("Outer") == "PersistentLevel"):
        continue
    p = e.get("Properties", {}) or {}
    root = export_by_path((p.get("RootComponent") or {}).get("ObjectPath"))
    rp = (root or {}).get("Properties", {}) or {}
    loc = vec(rp.get("RelativeLocation"))
    rotd = rp.get("RelativeRotation") or {}
    rot = unreal.Rotator(roll=float(rotd.get("Roll", 0)), pitch=float(rotd.get("Pitch", 0)),
                         yaw=float(rotd.get("Yaw", 0)))
    a = eas.spawn_actor_from_class(cls, loc, rot)
    a.set_actor_label("RESTORED_" + e["Name"])
    applied = []
    # ZoneType (unserialized = class default, leave alone)
    zt = p.get("ZoneType")
    if isinstance(zt, str):
        raw = zt.split("::")[-1]
        cands = [raw.upper()]
        # CamelCase -> SNAKE_CASE (PostMatch -> POST_MATCH)
        cands.append(re.sub(r"(?<!^)(?=[A-Z])", "_", raw).upper())
        done_zt = False
        for name in cands:
            if hasattr(unreal.LineUpTypes, name):
                a.set_editor_property("zone_type", getattr(unreal.LineUpTypes, name))
                applied.append("zone_type=" + name)
                done_zt = True
                break
        if not done_zt:
            m("  zone_type %s unresolved (tried %s)" % (raw, cands))
    # CameraLocation transform (THE authentic intro camera)
    if p.get("CameraLocation"):
        try:
            a.set_editor_property("camera_location", transform(p["CameraLocation"]))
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
    m("restored %s at %s: %s" % (e["Name"], loc, applied))
    restored += 1

m("zones restored=%d" % restored)
ok = unreal.EditorLoadingAndSavingUtils.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
