"""Native-Linux UE5.8 editor: reconstruct an uncooked .umap from CUE4Parse actor JSON.

Reads a cooked-UT4.15 umap actor-export JSON (from CUE4Parse GAME_UE4_15), spawns
stock-mesh StaticMeshActors + PointLights + PlayerStarts into a fresh blank map, and
saves an UNCOOKED /Game umap. Custom (non-resolvable) meshes are skipped and counted.

argv (via -script + we read env): JSON_IN, OUT_PKG passed through sys.argv after '--'.
We instead read two module-level constants injected by the launcher via env vars.
"""
import unreal, json, re, os, traceback
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

JSON_IN = os.environ["MAPPORT_JSON"]
OUT_PKG = os.environ["MAPPORT_OUTPKG"]     # e.g. /Game/RecoveredMaps/FR-Morbias
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/import_status.txt")

def mark(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("IMPORT: " + str(s))

open(SF, "w").close()
mark("start json=%s out=%s" % (JSON_IN, OUT_PKG))

exports = json.load(open(JSON_IN, encoding="utf-8"))
mark("exports=%d" % len(exports))

# ---- parsing helpers (from json2t3d.py) ----
def vec(p, key, d=(0.0,0.0,0.0)):
    v = p.get(key)
    if not v: return d
    return (float(v.get("X",0)), float(v.get("Y",0)), float(v.get("Z",0)))

def rot(p, key):
    v = p.get(key)
    if not v: return (0.0,0.0,0.0)
    return (float(v.get("Pitch",0)), float(v.get("Yaw",0)), float(v.get("Roll",0)))

by_actor_comp = {}
for c in exports:
    outer = c.get("Outer")
    if isinstance(outer, dict):
        on = outer.get("ObjectName","")
        m = re.search(r"PersistentLevel\.([^.']+)'", on)
        if m:
            by_actor_comp[(m.group(1), c.get("Name",""))] = c

def comp_of(actor, sub):
    props = actor.get("Properties", {}) or {}
    for key, ref in props.items():
        if not isinstance(ref, dict) or "ObjectPath" not in ref: continue
        oname = ref.get("ObjectName","")
        if sub.lower() not in oname.lower(): continue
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
            cand = by_actor_comp.get((actor.get("Name",""), mn.group(1)))
            if cand: return cand
    for (an, cn), c in by_actor_comp.items():
        if an == actor.get("Name") and sub.lower() in c.get("Type","").lower():
            return c
    return None

def mesh_pkg(props):
    sm = props.get("StaticMesh")
    if not sm or not isinstance(sm, dict): return None
    op = sm.get("ObjectPath","")            # e.g. UnrealTournament/Content/.../SM_Foo.3  OR /Game/.../SM_Foo.3
    pkg = re.sub(r"\.\d+$", "", op)
    return pkg

def to_game(pkg):
    """Normalize a package path to /Game/<...> form and return (game_pkg, asset_objpath)."""
    if not pkg: return None
    p = pkg
    p = re.sub(r"^/?UnrealTournament/Content/", "/Game/", p)
    p = re.sub(r"^/?Game/", "/Game/", p)
    if not p.startswith("/Game/"):
        # engine content or other mount -> try /Engine
        p = re.sub(r"^/?Engine/Content/", "/Engine/", p)
        if not p.startswith("/Engine/") and not p.startswith("/Game/"):
            p = "/Game/" + p.lstrip("/")
    name = p.rsplit("/",1)[-1]
    return p, "%s.%s" % (p, name)

eas = ue.actors()
world = ue.new_blank_map(False)
mark("blank world=%s" % (world.get_name() if world else None))

def start_class(tname):
    c = getattr(unreal, tname, None)
    if c is None:
        c = getattr(unreal, "UTPlayerStart", None) or unreal.PlayerStart
    return c

stats = {"sma_stock":0, "sma_skipped_custom":0, "sma_nomesh":0, "lights":0, "starts":0, "errors":0}
mesh_cache = {}

def R(pi,ya,ro): return unreal.Rotator(roll=ro, pitch=pi, yaw=ya)
def V(x,y,z): return unreal.Vector(x,y,z)

for e in exports:
    t = e.get("Type","")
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
            x,y,z = vec(p, "RelativeLocation")
            pi,ya,ro = rot(p, "RelativeRotation")
            sx,sy,sz = vec(p, "RelativeScale3D", (1.0,1.0,1.0))
            a = eas.spawn_actor_from_class(unreal.StaticMeshActor, V(x,y,z), R(pi,ya,ro))
            mesh = ue.assets.load_asset(objpath)
            comp = a.static_mesh_component
            comp.set_static_mesh(mesh)
            a.set_actor_scale3d(V(sx,sy,sz))
            try: a.set_actor_label(e.get("Name",""))
            except Exception: pass
            stats["sma_stock"] += 1
        elif t == "PointLight":
            c = comp_of(e, "PointLightComponent")
            p = (c or {}).get("Properties", {}) or {}
            x,y,z = vec(p, "RelativeLocation")
            a = eas.spawn_actor_from_class(unreal.PointLight, V(x,y,z), R(0,0,0))
            lc = a.light_component
            if "Intensity" in p:
                try: lc.set_intensity(float(p["Intensity"]))
                except Exception: pass
            if "AttenuationRadius" in p:
                try: lc.set_attenuation_radius(float(p["AttenuationRadius"]))
                except Exception: pass
            col = p.get("LightColor")
            if col:
                try: lc.set_light_color(unreal.LinearColor(col.get("R",255)/255.0, col.get("G",255)/255.0, col.get("B",255)/255.0, 1.0))
                except Exception: pass
            stats["lights"] += 1
        elif "PlayerStart" in t:
            c = comp_of(e, "CapsuleComponent")
            p = (c or {}).get("Properties", {}) or {}
            ap = e.get("Properties", {}) or {}
            x,y,z = vec(p if "RelativeLocation" in p else ap, "RelativeLocation")
            pi,ya,ro = rot(p if "RelativeRotation" in p else ap, "RelativeRotation")
            cls = start_class(t)
            a = eas.spawn_actor_from_class(cls, V(x,y,z), R(pi,ya,ro))
            try: a.set_actor_label(e.get("Name",""))
            except Exception: pass
            stats["starts"] += 1
    except Exception as ex:
        stats["errors"] += 1
        mark("ERR %s %s: %r" % (t, e.get("Name",""), ex))
        mark(traceback.format_exc().splitlines()[-1])

mark("stats=%s" % json.dumps(stats))
mark("saving to %s" % OUT_PKG)
ok = ue.save_map(world, OUT_PKG)
mark("save_map ok=%s exists=%s" % (ok, ue.asset_exists(OUT_PKG)))
mark("done")
