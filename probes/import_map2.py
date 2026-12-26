"""FR-Morbias reconstruction v2: stock meshes + lights + starts + COLLISION.

Adds the deferred BSP/collision leg on top of import_map.py:
  - World BSP UModel -> one StaticMesh (USE_COMPLEX_AS_SIMPLE) = walkable floor+walls.
  - 102 BlockingVolume convex brushes -> one merged StaticMesh (per-node plane faces,
    transformed to world) = boundary/ledge collision.
Both spawned as StaticMeshActors (BlockAll). Saves an UNCOOKED /Game umap.
"""
import unreal, json, re, os, traceback, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

JSON_IN = os.environ["MAPPORT_JSON"]
OUT_PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/import2_status.txt")
COLL_DIR = OUT_PKG.rsplit("/", 1)[0]           # /Game/RecoveredMaps
MAP_BASE = OUT_PKG.rsplit("/", 1)[1].replace("-", "_")   # e.g. FR_Morbias (generic per-map)

def mark(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("IMPORT2: " + str(s))
open(SF, "w").close()
mark("start json=%s out=%s" % (JSON_IN, OUT_PKG))
exports = json.load(open(JSON_IN, encoding="utf-8"))
mark("exports=%d" % len(exports))

def vec(p, key, d=(0.0, 0.0, 0.0)):
    v = p.get(key)
    if not v:
        return d
    return (float(v.get("X", 0)), float(v.get("Y", 0)), float(v.get("Z", 0)))

def rot(p, key):
    v = p.get(key)
    if not v:
        return (0.0, 0.0, 0.0)
    return (float(v.get("Pitch", 0)), float(v.get("Yaw", 0)), float(v.get("Roll", 0)))

by_actor_comp = {}
for c in exports:
    outer = c.get("Outer")
    if isinstance(outer, dict):
        on = outer.get("ObjectName", "")
        mm = re.search(r"PersistentLevel\.([^.']+)'", on)
        if mm:
            by_actor_comp[(mm.group(1), c.get("Name", ""))] = c

def comp_of(actor, sub):
    props = actor.get("Properties", {}) or {}
    for key, ref in props.items():
        if not isinstance(ref, dict) or "ObjectPath" not in ref:
            continue
        oname = ref.get("ObjectName", "")
        if sub.lower() not in oname.lower():
            continue
        mi = re.search(r"\.(\d+)$", ref["ObjectPath"])
        if mi:
            idx = int(mi.group(1))
            if 0 <= idx < len(exports):
                cand = exports[idx]
                mn = re.search(r"\.([^.']+)'$", oname)
                if mn and cand.get("Name") == mn.group(1):
                    return cand
        mn = re.search(r"\.([^.']+)'$", oname)
        if mn:
            cand = by_actor_comp.get((actor.get("Name", ""), mn.group(1)))
            if cand:
                return cand
    for (an, cn), c in by_actor_comp.items():
        if an == actor.get("Name") and sub.lower() in c.get("Type", "").lower():
            return c
    return None

def mesh_pkg(props):
    sm = props.get("StaticMesh")
    if not sm or not isinstance(sm, dict):
        return None
    return re.sub(r"\.\d+$", "", sm.get("ObjectPath", ""))

def to_game(pkg):
    if not pkg:
        return None
    p = re.sub(r"^/?UnrealTournament/Content/", "/Game/", pkg)
    p = re.sub(r"^/?Game/", "/Game/", p)
    if not p.startswith("/Game/"):
        p = re.sub(r"^/?Engine/Content/", "/Engine/", p)
        if not p.startswith("/Engine/") and not p.startswith("/Game/"):
            p = "/Game/" + p.lstrip("/")
    name = p.rsplit("/", 1)[-1]
    return p, "%s.%s" % (p, name)

def apply_overrides(comp, props):
    """Apply a StaticMeshComponent's OverrideMaterials from the dump (index-matched
    to the mesh's slots).  Cooked paks carry these per-instance overrides; without
    them recovered/stock meshes render with their default slot material = the
    'generic material' look.  Silently skips any override whose material package
    is not in the content tree (e.g. an unrecoverable custom graph)."""
    oms = props.get("OverrideMaterials")
    if not isinstance(oms, list):
        return 0
    n = 0
    for i, om in enumerate(oms):
        if not isinstance(om, dict):
            continue
        gp = re.sub(r"\.\d+$", "", om.get("ObjectPath", "") or "")
        g = to_game(gp)
        if not g:
            continue
        mp = g[0]
        if not ue.asset_exists(mp):
            continue
        mat = ue.assets.load_asset(mp)
        if mat:
            try:
                comp.set_material(i, mat)
                n += 1
            except Exception:
                pass
    return n

eas = ue.actors()
world = ue.new_blank_map(False)
mark("blank world=%s" % (world.get_name() if world else None))

def R(pi, ya, ro):
    return unreal.Rotator(roll=ro, pitch=pi, yaw=ya)

def V(x, y, z):
    return unreal.Vector(x, y, z)

stats = {"sma_stock": 0, "sma_skipped_custom": 0, "sma_nomesh": 0, "lights": 0, "starts": 0,
         "errors": 0, "coll_world_tris": 0, "coll_bv_tris": 0, "coll_actors": 0, "bv_used": 0,
         "overrides": 0}
mesh_cache = {}

for e in exports:
    t = e.get("Type", "")
    try:
        if t == "StaticMeshActor":
            c = comp_of(e, "StaticMeshComponent")
            if not c:
                stats["sma_nomesh"] += 1; continue
            p = c.get("Properties", {}) or {}
            pkg = mesh_pkg(p)
            if not pkg:
                stats["sma_nomesh"] += 1; continue
            g = to_game(pkg)
            if not g:
                stats["sma_skipped_custom"] += 1; continue
            game_pkg, objpath = g
            if game_pkg not in mesh_cache:
                mesh_cache[game_pkg] = ue.asset_exists(game_pkg)
            if not mesh_cache[game_pkg]:
                stats["sma_skipped_custom"] += 1; continue
            x, y, z = vec(p, "RelativeLocation")
            pi, ya, ro = rot(p, "RelativeRotation")
            sx, sy, sz = vec(p, "RelativeScale3D", (1.0, 1.0, 1.0))
            a = eas.spawn_actor_from_class(unreal.StaticMeshActor, V(x, y, z), R(pi, ya, ro))
            a.static_mesh_component.set_static_mesh(ue.assets.load_asset(objpath))
            a.set_actor_scale3d(V(sx, sy, sz))
            stats["overrides"] += apply_overrides(a.static_mesh_component, p)
            try:
                a.set_actor_label(e.get("Name", ""))
            except Exception:
                pass
            stats["sma_stock"] += 1
        elif t == "PointLight":
            c = comp_of(e, "PointLightComponent")
            p = (c or {}).get("Properties", {}) or {}
            x, y, z = vec(p, "RelativeLocation")
            a = eas.spawn_actor_from_class(unreal.PointLight, V(x, y, z), R(0, 0, 0))
            lc = a.light_component
            if "Intensity" in p:
                try:
                    lc.set_intensity(float(p["Intensity"]))
                except Exception:
                    pass
            if "AttenuationRadius" in p:
                try:
                    lc.set_attenuation_radius(float(p["AttenuationRadius"]))
                except Exception:
                    pass
            col = p.get("LightColor")
            if col:
                try:
                    lc.set_light_color(unreal.LinearColor(col.get("R", 255) / 255.0, col.get("G", 255) / 255.0, col.get("B", 255) / 255.0, 1.0))
                except Exception:
                    pass
            stats["lights"] += 1
        elif "PlayerStart" in t:
            c = comp_of(e, "CapsuleComponent")
            p = (c or {}).get("Properties", {}) or {}
            ap = e.get("Properties", {}) or {}
            x, y, z = vec(p if "RelativeLocation" in p else ap, "RelativeLocation")
            pi, ya, ro = rot(p if "RelativeRotation" in p else ap, "RelativeRotation")
            cls = getattr(unreal, "UTTeamPlayerStart", None) or getattr(unreal, "UTPlayerStart", None) or unreal.PlayerStart
            a = eas.spawn_actor_from_class(cls, V(x, y, z), R(pi, ya, ro))
            try:
                a.set_actor_label(e.get("Name", ""))
            except Exception:
                pass
            stats["starts"] += 1
    except Exception as ex:
        stats["errors"] += 1
        mark("ERR %s %s: %r" % (t, e.get("Name", ""), ex))

# ---------------- COLLISION ----------------
def build_sm_from_tris(tri_polys, asset_name):
    """tri_polys: list of convex polygons (list of (x,y,z)); fan-triangulated. Returns (sm, ntris)."""
    at = unreal.AssetToolsHelpers.get_asset_tools()
    full = COLL_DIR + "/" + asset_name
    if ue.asset_exists(full):
        ue.assets.delete_asset(full)
    sm = at.create_asset(asset_name, COLL_DIR, unreal.StaticMesh, None)
    desc = sm.create_static_mesh_description()
    grp = desc.create_polygon_group()
    ntris = 0
    for poly in tri_polys:
        if len(poly) < 3:
            continue
        # drop NaN/inf polys: one bad coord makes the whole collision mesh's
        # serialized Bounds NaN -> collision fails to register (fall-through) +
        # render mis-culling.  (BlockingVols + world BSP collision build here.)
        if not all(math.isfinite(c) for (x, y, z) in poly for c in (x, y, z)):
            continue
        vids = []
        for (x, y, z) in poly:
            vid = desc.create_vertex()
            desc.set_vertex_position(vid, unreal.Vector(x, y, z))
            vids.append(vid)
        for k in range(1, len(vids) - 1):
            tri = []
            for vid in (vids[0], vids[k], vids[k + 1]):
                vi = desc.create_vertex_instance(vid)
                try:
                    desc.set_vertex_instance_uv(vi, unreal.Vector2D(0.0, 0.0), 0)
                except Exception:
                    pass
                tri.append(vi)
            desc.create_triangle(grp, tri)
            ntris += 1
    sm.build_from_static_mesh_descriptions([desc])
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        sm.set_editor_property("body_setup", unreal.BodySetup())
        bs = sm.get_editor_property("body_setup")
    bs.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
    ue.assets.save_asset(full)
    return sm, ntris

def spawn_collision_actor(sm, label, visible=True):
    a = eas.spawn_actor_from_class(unreal.StaticMeshActor, V(0, 0, 0), R(0, 0, 0))
    smc = a.static_mesh_component
    smc.set_static_mesh(sm)
    try:
        smc.set_collision_profile_name("BlockAll")
    except Exception:
        pass
    try:
        smc.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
    except Exception:
        pass
    if not visible:
        # invisible collision (as a real BlockingVolume would be) but still blocks
        try:
            smc.set_hidden_in_game(True)
            smc.set_editor_property("hidden_in_game", True)
        except Exception:
            pass
    try:
        a.set_actor_label(label)
    except Exception:
        pass
    stats["coll_actors"] += 1
    return a

# world BSP -> collision floor/walls
try:
    world_model = None
    for e in exports:
        if e.get("Type") == "Model" and e.get("Outer") == "PersistentLevel" and (e.get("VertexBuffer") or {}).get("Vertices"):
            if world_model is None or len(e["VertexBuffer"]["Vertices"]) > len(world_model["VertexBuffer"]["Vertices"]):
                world_model = e
    if world_model:
        verts = world_model["VertexBuffer"]["Vertices"]
        off = 0
        polys = []
        for nd in world_model["Nodes"]:
            n = nd["NumVertices"]
            if n >= 3:
                polys.append([(verts[off + i]["Position"]["X"], verts[off + i]["Position"]["Y"], verts[off + i]["Position"]["Z"]) for i in range(n)])
            off += n
        sm, nt = build_sm_from_tris(polys, "SM_%s_Collision" % MAP_BASE)
        stats["coll_world_tris"] = nt
        spawn_collision_actor(sm, "COLLISION_WorldBSP")
        mark("world collision tris=%d bounds=%s" % (nt, sm.get_bounds()))
except Exception as ex:
    mark("WORLD-COLLISION-FAIL %r" % ex)
    mark(traceback.format_exc())

# BlockingVolumes -> merged convex-brush collision (per-node plane faces, local->world)
def rotate_vec(pitch, yaw, roll, x, y, z):
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    cr, sr = math.cos(math.radians(roll)), math.sin(math.radians(roll))
    rx = cp * cy * x + (sr * sp * cy - cr * sy) * y + (-(cr * sp * cy) - sr * sy) * z
    ry = cp * sy * x + (sr * sp * sy + cr * cy) * y + (cy * sr - cr * sp * sy) * z
    rz = sp * x + (-sr * cp) * y + (cr * cp) * z
    return (rx, ry, rz)

try:
    bv_polys = []
    for e in exports:
        if e.get("Type") != "BlockingVolume":
            continue
        props = e.get("Properties", {}) or {}
        bc = comp_of(e, "BrushComponent")
        model = None
        ref = props.get("Brush")
        if isinstance(ref, dict):
            mi = re.search(r"\.(\d+)$", ref.get("ObjectPath", ""))
            if mi:
                idx = int(mi.group(1))
                if 0 <= idx < len(exports) and exports[idx].get("Type") == "Model":
                    model = exports[idx]
        if model is None or not model.get("Points"):
            continue
        bp = (bc or {}).get("Properties", {}) or {}
        loc = vec(bp, "RelativeLocation")
        pi, ya, ro = rot(bp, "RelativeRotation")
        sx, sy, sz = vec(bp, "RelativeScale3D", (1.0, 1.0, 1.0))
        pts = [(float(p["X"]), float(p["Y"]), float(p["Z"])) for p in model["Points"]]
        faces_local = []
        seen_planes = set()
        for nd in model.get("Nodes", []):
            pl = nd.get("Plane", {})
            nx, ny, nz = float(pl.get("X", 0)), float(pl.get("Y", 0)), float(pl.get("Z", 0))
            w = float(pl.get("W", 0))
            key = (round(nx, 3), round(ny, 3), round(nz, 3), round(w, 1))
            if key in seen_planes:
                continue
            seen_planes.add(key)
            onpl = [p for p in pts if abs(p[0] * nx + p[1] * ny + p[2] * nz - w) < 1.0]
            if len(onpl) < 3:
                continue
            cx = sum(p[0] for p in onpl) / len(onpl)
            cy_ = sum(p[1] for p in onpl) / len(onpl)
            cz = sum(p[2] for p in onpl) / len(onpl)
            ux, uy, uz = onpl[0][0] - cx, onpl[0][1] - cy_, onpl[0][2] - cz
            ul = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
            ux, uy, uz = ux / ul, uy / ul, uz / ul
            vx, vy, vz = ny * uz - nz * uy, nz * ux - nx * uz, nx * uy - ny * ux
            def ang(p, cx=cx, cy_=cy_, cz=cz, ux=ux, uy=uy, uz=uz, vx=vx, vy=vy, vz=vz):
                dx, dy, dz = p[0] - cx, p[1] - cy_, p[2] - cz
                return math.atan2(dx * vx + dy * vy + dz * vz, dx * ux + dy * uy + dz * uz)
            faces_local.append(sorted(onpl, key=ang))
        if not faces_local:
            continue
        for face in faces_local:
            wpoly = []
            for (x, y, z) in face:
                x, y, z = x * sx, y * sy, z * sz
                rxx, ryy, rzz = rotate_vec(pi, ya, ro, x, y, z)
                wpoly.append((rxx + loc[0], ryy + loc[1], rzz + loc[2]))
            bv_polys.append(wpoly)
        stats["bv_used"] += 1
    if bv_polys:
        smb, ntb = build_sm_from_tris(bv_polys, "SM_%s_BlockingVols" % MAP_BASE)
        stats["coll_bv_tris"] = ntb
        spawn_collision_actor(smb, "COLLISION_BlockingVolumes", visible=False)
        mark("blocking-volume collision volumes=%d tris=%d bounds=%s" % (stats["bv_used"], ntb, smb.get_bounds()))
except Exception as ex:
    mark("BV-COLLISION-FAIL %r" % ex)
    mark(traceback.format_exc())

mark("stats=%s" % json.dumps(stats))
mark("saving to %s" % OUT_PKG)
ok = ue.save_map(world, OUT_PKG)
mark("save_map ok=%s exists=%s" % (ok, ue.asset_exists(OUT_PKG)))
mark("done")
