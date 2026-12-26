"""collision_localize.py - make client-side collision REAL for base-pak meshes.

THE SKEW THIS FIXES: the shipped client resolves stock packages from the BASE
pak, not from the editor tree.  Editing collision flags on a stock mesh in the
editor tree therefore NEVER reaches the client (the map pak only ships closure
packages absent from the base pak).  Any stock mesh that was cooked into the
base pak with zero simple-collision prims and a default trace flag is
PASS-THROUGH for pawns in the client (sweeps see nothing), even though editor
raycast QA - and editor sweeps against a locally-CAS-mutated tree - pass.

THE FIX (self-contained, no base-pak overrides, no shared-tree mutation):
for each such mesh used by a plain StaticMeshActor in the map, DUPLICATE the
mesh into the map-pak namespace (/Game/RecoveredMaps/CollFix/<Name>), set
complex-as-simple on the CLONE, and repoint the map's components at it.  The
clone always ships in the map pak; the base pak is untouched; other maps are
unaffected.  Clones are shared across maps and with force_collision.py (leg
11.5): collfix.py makes them, one per stock mesh (metadata tag CollFixSrc; a
second stock mesh with the same leaf name gets <Name>_<8 hex>), so a mesh the
previous leg already copied is found on its copy here and is not copied again,
and an existing copy that has the flag is not rewritten.  MAPPORT_COLLFIX_CREATED
lists every CollFix package the map's StaticMeshActors use after this leg (this
leg's and the previous leg's).

AUTHENTICITY RULE: if the original 4.15 community pak carries a cooked copy of
the mesh (dumppkg JSON in MAPPORT_TRUTH_DIR) and that copy shows NO collision
(no simple prims, default trace flag), the original game let players pass
through it - we honor that and DON'T clone, except for meshes whose name marks
them as walk-critical (stairs/ramp/floor/walk/platform).  Meshes not carried by
the community pak are 4.15 BASE-GAME assets: those were solid in the original
game (their collision was lost in the 4.15->5.8 content migration), so they
get cloned.

Also reports render-bounds sanity (NaN detection) for every map-pak-shipped
mesh - NaN bounds break culling AND Chaos trimesh cooking (= more silent
pass-through), and only surface as LogStaticMesh warnings at load.

env:
  MAPPORT_OUTPKG            /Game/RecoveredMaps/<Map>
  MAPPORT_BASEPAK_LIST      basepak-mac.list (client base-pak file list)
  MAPPORT_TRUTH_DIR         dumppkg JSON dir from the ORIGINAL 4.15 pak ("" ok)
  MAPPORT_COLLFIX_CREATED   out: list of clone packages created/used
  MAPPORT_STATUS            status file
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import mesh_records
try:
    import collfix
except Exception as _ex:          # work dir without collfix.py: the inline clone below
    collfix = None
    unreal.log_warning("CLOC: collfix.py not importable (%r): inline clone" % (_ex,))

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
BASEPAK = os.environ.get("MAPPORT_BASEPAK_LIST", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/basepak-mac.list")
TRUTH = os.environ.get("MAPPORT_TRUTH_DIR", "")
CREATED_OUT = os.environ.get("MAPPORT_COLLFIX_CREATED", "")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/collision_localize.txt")
CLONE_ROOT = "/Game/RecoveredMaps/CollFix"
WALK_CRITICAL = ("stair", "ramp", "step", "floor", "walk", "platform", "bridge")

open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("CLOC: " + str(s))

basepak = set()
for L in open(BASEPAK):
    L = L.strip()
    if L.startswith("UnrealTournament/Content/") and L.endswith(".uasset"):
        basepak.add("/Game/" + L[len("UnrealTournament/Content/"):-len(".uasset")])
m("basepak packages=%d" % len(basepak))

def truth_415(pkg_path):
    """None = not carried by the community pak (base-game asset).
    True = 4.15 copy had real collision.  False = authentic no-collision."""
    if not TRUTH:
        return None
    rel = pkg_path[len("/Game/"):] if pkg_path.startswith("/Game/") else pkg_path
    f = os.path.join(TRUTH, rel.replace("/", "_") + ".json")
    if not os.path.exists(f):
        return None
    try:
        d = json.load(open(f))
    except Exception:
        return None
    for e in d:
        if e.get("Type") == "BodySetup":
            p = e.get("Properties", {}) or {}
            flag = str(p.get("CollisionTraceFlag", ""))
            ag = p.get("AggGeom", {}) or {}
            prims = sum(len(ag.get(k, []) or []) for k in
                        ("ConvexElems", "BoxElems", "SphereElems", "SphylElems"))
            if prims > 0 or "ComplexAsSimple" in flag:
                return True
    return False

def prim_count(sm):
    bs = sm.get_editor_property("body_setup")
    if not bs:
        return 0
    tot = 0
    try:
        agg = bs.get_editor_property("agg_geom")
        for p in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems", "tapered_capsule_elems"):
            try:
                tot += len(agg.get_editor_property(p))
            except Exception:
                pass
    except Exception:
        pass
    return tot

world = ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
m("loaded %s actors=%d" % (PKG, len(actors)))

# ---- render-bounds sanity for every mesh the MAP PAK ships ------------------
nan_meshes = []
seen = set()
for a in actors:
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh")
        if not sm:
            continue
        path = sm.get_path_name().split(".")[0]
        if path in seen:
            continue
        seen.add(path)
        if path in basepak:
            continue  # base-pak copy is what ships; tree state irrelevant
        try:
            b = sm.get_bounds()
            vals = [b.origin.x, b.origin.y, b.origin.z,
                    b.box_extent.x, b.box_extent.y, b.box_extent.z]
            bad = any((not math.isfinite(v)) for v in vals)
        except Exception as ex:
            bad = True
        nv = 0
        try:
            nv = sm.get_num_vertices(0)
        except Exception:
            pass
        if bad:
            nan_meshes.append(path)
            m("NAN-BOUNDS %s verts=%d" % (path, nv))
m("nan-bounds map-pak meshes=%d" % len(nan_meshes))

# ---- clone + CAS + repoint --------------------------------------------------
CAS = unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE
clones = {}       # orig pkg -> clone pkg
skipped_auth = []
created = []

def clone_for(orig_pkg, sm):
    if orig_pkg in clones:
        return clones[orig_pkg]
    if collfix is not None:
        cp, cl, made = collfix.copy_for(orig_pkg, sm, m)
        if cp is None:
            m("CLONE-FAIL %s" % orig_pkg)
            return None
        clones[orig_pkg] = cp
        created.append(cp)
        return cp
    name = orig_pkg.rsplit("/", 1)[-1]
    clone_pkg = CLONE_ROOT + "/" + name
    if ue.asset_exists(clone_pkg):
        cl = ue.assets.load_asset(clone_pkg)
    else:
        cl = ue.assets.duplicate_asset(orig_pkg, clone_pkg)
        if cl is None:
            m("CLONE-FAIL %s" % orig_pkg)
            return None
    bs = cl.get_editor_property("body_setup")
    if bs is None:
        cl.set_editor_property("body_setup", unreal.BodySetup())
        bs = cl.get_editor_property("body_setup")
    bs.set_editor_property("collision_trace_flag", CAS)
    ue.set_cas_readable(cl)
    ue.assets.save_asset(clone_pkg)
    clones[orig_pkg] = clone_pkg
    created.append(clone_pkg)
    return clone_pkg

repointed = 0
prior_copies = 0
nocoll = 0; nocoll_meshes = []; unknown_logged = set()
RECORDS = {}; AUTHOR_OWN = set(); NODES = []
try:
    if os.environ.get("MAPPORT_MESH_RECORDS"): RECORDS = json.load(open(os.environ["MAPPORT_MESH_RECORDS"]))
    if os.environ.get("MAPPORT_AUTHOR_ACTORS"): AUTHOR_OWN = mesh_records.author_collision_actors(json.load(open(os.environ["MAPPORT_AUTHOR_ACTORS"])))
    if os.environ.get("MAPPORT_AUTHOR_NODES"): NODES = [tuple(p) for p in json.load(open(os.environ["MAPPORT_AUTHOR_NODES"]))]
except Exception as ex:
    m("MESHREC-INPUT unreadable (%r): rule off" % (ex,)); RECORDS = {}
def critical_name(n): return any(k in n for k in WALK_CRITICAL)
def actor_bounds(a):
    o, e = a.get_actor_bounds(False)
    return (o.x - e.x, o.y - e.y, o.z - e.z, o.x + e.x, o.y + e.y, o.z + e.z)
for a in actors:
    if a.get_class().get_name() != "StaticMeshActor":
        continue  # never touch gameplay BP components (pickup bases etc.)
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh")
        if not sm:
            continue
        path = sm.get_path_name().split(".")[0]
        if path.startswith(CLONE_ROOT):
            if path not in created:
                created.append(path); prior_copies += 1   # force_collision (or an earlier run) put it there
            continue  # already localized
        if path not in basepak:
            continue  # ships via map pak from the tree - tree CAS is effective
        if prim_count(sm) > 0:
            continue  # base-pak copy has authored simple collision - fine
        t = truth_415(path)
        name = path.rsplit("/", 1)[-1].lower()
        rv = mesh_records.verdict(RECORDS.get(path.rsplit("/", 1)[-1]))
        if rv == "UNKNOWN" and "grass" in name and path not in unknown_logged:
            unknown_logged.add(path); m("GRASS-UNKNOWN %s" % path)
        if rv == "NONE" and t is not True and not critical_name(name):
            # author-era copies of this mesh have no simple shape and no trace flag: pawns passed through it in the original.  The author's own
            # component setting and an author path node standing on the mesh keep it as it is; otherwise the component gets no collision (a
            # copy with complex-as-simple would block, and so would the base-pak mesh).
            an = a.get_name()
            if an in AUTHOR_OWN:
                m("MESHREC-KEEP %s on %s: the author set collision on the component" % (path, an))
            elif NODES and mesh_records.node_stands_on(actor_bounds(a), NODES):
                m("MESHREC-KEEP %s on %s: an author path node stands on it" % (path, an))
            else:
                try:
                    c.set_collision_enabled(unreal.CollisionEnabled.NO_COLLISION)
                    nocoll += 1
                    if path not in nocoll_meshes: nocoll_meshes.append(path)
                except Exception as ex:
                    m("MESHREC-FAIL %s on %s: %r" % (path, an, ex))
                continue
        critical = any(k in name for k in WALK_CRITICAL)
        if t is False and not critical:
            if path not in skipped_auth:
                skipped_auth.append(path)
            continue  # authentic no-collision deco in the original game
        cp = clone_for(path, sm)
        if not cp:
            continue
        cl = ue.assets.load_asset(cp)
        c.set_editor_property("static_mesh", cl)
        repointed += 1

m("clones=%d repointed_components=%d already_on_copy=%d%s" % (len(clones), repointed, prior_copies,
  (" (copies made=%d reused=%d name_clash=%d)" % (collfix.stats["made"], collfix.stats["reused"], collfix.stats["name_clash"])) if collfix is not None else " (inline clone: no collfix.py)"))
for o, c in sorted(clones.items()):
    m("LOCALIZED %s -> %s" % (o, c))
m("MESHREC records=%d no_collision_components=%d meshes=%s" % (len(RECORDS), nocoll, ",".join(x.rsplit("/", 1)[-1] for x in nocoll_meshes)))
for p in skipped_auth:
    m("AUTHENTIC-NOCOLL (kept pass-through, matches original 4.15) %s" % p)

ue.save_map(world, PKG)
if CREATED_OUT:
    open(CREATED_OUT, "w").write("\n".join(sorted(set(created))) + ("\n" if created else ""))
m("saved map; collfix packages=%d" % len(set(created)))
m("done")
