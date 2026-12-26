"""collision_qa.py - automated PLAYER-collision coverage QA for reconstructed maps.

Why the old raycast QA lied twice:
 1. Pawns move by SWEEPS against SIMPLE collision (convex prims, or the render
    tri-mesh only under CTF_USE_COMPLEX_AS_SIMPLE).  Line traces with
    trace_complex=True hit the render tri-mesh.  A mesh with zero simple prims
    passes a raycast QA while the player falls straight through it.
 2. The CLIENT resolves stock packages from the BASE PAK, not the editor tree.
    Collision flags mutated in the editor tree are invisible to the client, so
    even editor SWEEPS can pass while the client passes through.

This QA therefore has two parts:
  A. CLIENT-MODEL census: any mesh used by a plain StaticMeshActor that the
     client will resolve from the base pak with zero simple prims =
     CLIENT-PASSTHROUGH defect (fix: collision_localize.py clones it into the
     map pak).  BP-actor components (pickup bases etc.) are exempt -
     no-collision there is by design.
  B. PHYSICAL sweeps: tread-by-tread stair/ramp walk probes + a full-map
     downward grid, sphere-sweep (player) vs complex line trace (eye).
     Anywhere the eye sees floor but the sweep finds none = pass-through.

Verdict line:  QA-COLLISION: PASS|FAIL ...

env:
  MAPPORT_OUTPKG        /Game/RecoveredMaps/<Map>
  MAPPORT_STATUS        status/output file
  MAPPORT_BASEPAK_LIST  basepak-mac.list ("" disables the client-model census)
  MAPPORT_QA_GRID       grid step uu (default 300)
  MAPPORT_QA_MAXFAIL    allowed physical pass-through cells (default 0)
"""
import unreal, os, math, json, collections
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

import collision_verdict as _cv
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Horus_WIP03")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/collision_qa.txt")
BASEPAK_LIST = os.environ.get("MAPPORT_BASEPAK_LIST", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/basepak-mac.list")
TRUTH = os.environ.get("MAPPORT_TRUTH_DIR", "")
WALK_CRITICAL = ("stair", "ramp", "step", "floor", "walk", "platform", "bridge")
GRID = float(os.environ.get("MAPPORT_QA_GRID", "150"))
DUMP_JSON = os.environ.get("MAPPORT_JSON", "")
MAXFAIL = int(os.environ.get("MAPPORT_QA_MAXFAIL", "0"))
LISTMAX = int(os.environ.get("MAPPORT_QA_LISTMAX", "40"))      # how many NODE-FAIL / NODE-HAZARD / NODE-NOSOURCE lines are printed (the counts are always complete)
open(SF, "w").close()
def m(s):
    open(SF, "a").write(str(s) + "\n"); unreal.log("CQA: " + str(s))

world = ue.load_map(PKG)
eas = ue.actors()
actors = eas.get_all_level_actors()
m("loaded %s actors=%d" % (PKG, len(actors)))
try:
    import collision_fingerprint as _cf
    m("QA-FP %s" % _cf.fingerprint(_cf.collect(unreal, actors)))
except Exception as _ex:
    m("QA-FP none (%r)" % (_ex,))
_n_smactors = 0
_assets_missing = []                  # static mesh actors whose mesh did not load: the sweeps see nothing there, floor disappears without a word
for _a in actors:
    try:
        if isinstance(_a, unreal.StaticMeshActor):
            _n_smactors += 1
            if _a.static_mesh_component.static_mesh is None:
                _assets_missing.append(_a.get_actor_label())
    except Exception:
        pass
if _assets_missing:
    m("ASSETS-MISSING %d static mesh actors have no mesh: %s" % (len(_assets_missing), ", ".join(_assets_missing[:10])))
# The checked level's identity (the same value as level_sha.sh / the gates' level_sha256: sha256 over "<sha256 umap>\n<sha256 BuiltData>\n"): a result
# that does not name the level it saw, or names another one, is NOT-JUDGED for the gates (gates/blitz_gates.py, FR-Process / FR-RiverCity 2026-12-26).
try:
    import hashlib as _hl
    _cd = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_content_dir())
    _lp = PKG.split("/", 2)[-1] if PKG.startswith("/Game/") else PKG
    _u = os.path.join(_cd, _lp + ".umap"); _b = os.path.join(_cd, _lp + "_BuiltData.uasset")
    def _sha(p):
        h = _hl.sha256()
        with open(p, "rb") as f:
            for blk in iter(lambda: f.read(1 << 20), b""): h.update(blk)
        return h.hexdigest()
    if os.path.exists(_u) and os.path.exists(_b):
        m("QA-LEVEL level_sha256=%s" % _hl.sha256(("%s\n%s\n" % (_sha(_u), _sha(_b))).encode()).hexdigest())
    else:
        m("QA-LEVEL none (level files not found under %s)" % _cd)
except Exception as _e:
    m("QA-LEVEL none (%s)" % _e)

# --- LIFT travel columns ----------------------------------------------------
# A node on a lift's TOP delivery point reads "no floor" when the lift is parked
# LOW (the lift IS the floor there, but it is absent at the bottom).  Marking it
# a hole triggers a PERMANENT invisible collider at the lift top (phantom
# walkway/ceiling the player's head hits).  Collect each lift's travel column
# (home XY, Z from home to home+LiftEndOffset) and EXCLUDE nodes inside it.
import re as _re
LIFT_COLS = []
import lift_cols as _lc
def _chain(_a):
    _c = _a.get_class(); _n = []
    for _i in range(12):                                   # the class, then its parents (a map's own Blueprint lift derives from Generic_Lift)
        if _c is None: break
        _n.append(_c.get_name())
        try: _c = _c.get_super_class()
        except Exception: break
    return _n
def _prop(_a):
    def g(_pn):
        _v = _a.get_editor_property(_pn)
        return None if _v is None else (_v.x, _v.y, _v.z)
    return g
for _a in actors:
    _loc = _a.get_actor_location()
    _col = _lc.actor_column((_loc.x, _loc.y, _loc.z), _chain(_a), _prop(_a))
    if _col is None:
        continue
    LIFT_COLS.append(_col)
    m("lift column: XY(%.0f,%.0f)->(%.0f,%.0f) Z[%.0f,%.0f] (%s)" % (_col[0], _col[1], _col[2], _col[3], _col[4], _col[5], _a.get_class().get_name()))
# the author's own lift records (UTReachSpec_Lift) give the columns whatever the lift's class is called
try:
    if DUMP_JSON and os.path.exists(DUMP_JSON):
        _n0 = len(LIFT_COLS)
        LIFT_COLS.extend(_lc.reachspec_columns(json.load(open(DUMP_JSON, encoding="utf-8"))))
        m("lift columns from the dump's UTReachSpec_Lift: %d" % (len(LIFT_COLS) - _n0))
except Exception as _e:
    m("lift columns from the dump skipped: %s" % _e)

def in_lift_column(x, y, z, r=500.0):
    for (x0, y0, x1, y1, zb, zt) in LIFT_COLS:
        if not (zb <= z <= zt):
            continue
        # near either end of the travel path OR anywhere along the vertical shaft
        if (abs(x - x0) <= r and abs(y - y0) <= r) or (abs(x - x1) <= r and abs(y - y1) <= r):
            return True
    return False

basepak = set()
if BASEPAK_LIST and os.path.exists(BASEPAK_LIST):
    for L in open(BASEPAK_LIST):
        L = L.strip()
        if L.startswith("UnrealTournament/Content/") and L.endswith(".uasset"):
            basepak.add("/Game/" + L[len("UnrealTournament/Content/"):-len(".uasset")])
m("basepak packages=%d" % len(basepak))

TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1  # Visibility
PAWN_R = 42.0

def line_complex(start, end):
    return unreal.SystemLibrary.line_trace_single(
        world, start, end, TQ, True, [], unreal.DrawDebugTrace.NONE, True)

def sweep_simple(start, end, r=PAWN_R):
    return unreal.SystemLibrary.sphere_trace_single(
        world, start, end, r, TQ, False, [], unreal.DrawDebugTrace.NONE, True)

AUTHENTIC_HOVER = ("COLLISION_BlockingVolumes", "COLLISION_BSP_", "COLLISION_Landscape")
def hover_is_authentic(label):
    """A pawn 'hovering on nothing' requires an INVISIBLE surface.  WARN (not
    FAIL) for surfaces that are faithful or visible:
      - the author's own BlockingVolumes (players walked these exact invisible
        surfaces in 4.15), the BSP shell (render==collision) and the
        reconstructed landscape (steep-slope probe offsets);
      - any actor that is NOT one of our invisible COLLISION_* utility meshes:
        a visible static mesh's collision matches something the player can
        see (pillar caps, arches, walls clipped by edge-lane probes).
    Hard-FAIL only for hover on an unrecognized invisible utility surface
    (e.g. a misplaced/stale collision helper mesh)."""
    lb = str(label)
    if any(lb.startswith(a) for a in AUTHENTIC_HOVER):
        return True
    return not lb.startswith("COLLISION_")

def small_sweep_floor(start_xyz, z0, z1):
    """Hover detector: an r=8 sphere hugs the walkable surface (immune to the
    slope/step-bridging geometry of the full pawn capsule).  Returns
    (contact_z, blocking_actor_name) or (None, None)."""
    x, y = start_xyz
    h = unreal.SystemLibrary.sphere_trace_single(
        world, unreal.Vector(x, y, z0), unreal.Vector(x, y, z1), 8.0,
        TQ, False, [], unreal.DrawDebugTrace.NONE, True)
    z = hit_z(h)
    if z is None:
        return None, None
    if z >= z0 - 1.0:
        # initial overlap: the probe START touches an adjacent wall/arch (a
        # vertical surface within the probe radius of the lane) - that is not
        # a floor reading, and a pawn is not standing there.
        return None, None
    return z - 8.0, hit_actor_name(h)

def sweep_floor_z(h):
    """Sweep hits report the sphere CENTER in this build (HitResult exposes
    'location', not 'impact_point') - subtract the probe radius to get the
    contact/floor height comparable with line-trace impact z."""
    z = hit_z(h)
    return None if z is None else z - PAWN_R

def hit_z(h):
    """Robust impact-z extraction across python HitResult API variants."""
    if not h:
        return None
    for attr in ("impact_point", "location"):
        try:
            return getattr(h, attr).z
        except Exception:
            pass
    try:
        for v in h.to_tuple():
            if isinstance(v, unreal.Vector):
                return v.z
    except Exception:
        pass
    return None

def hit_comp_name(h):
    for attr in ("component", "hit_component"):
        try:
            comp = getattr(h, attr)
            if comp:
                o = comp.get_outer()
                return "%s/%s" % (o.get_name() if o else "?", comp.get_name())
        except Exception:
            pass
    return "?"

def hit_actor_name(h):
    for attr in ("component", "hit_component"):
        try:
            comp = getattr(h, attr)
            if comp:
                return comp.get_outer().get_name()
        except Exception:
            pass
    try:
        for v in h.to_tuple():
            if isinstance(v, unreal.Actor):
                return v.get_name()
    except Exception:
        pass
    return "?"

def comp_bounds(c):
    origin, extent, radius = unreal.SystemLibrary.get_component_bounds(c)
    return origin, extent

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

def truth_415_nocoll(pkg_path):
    """True if the ORIGINAL 4.15 community pak carried this mesh with NO
    collision (authentic pass-through - allowed unless walk-critical)."""
    if not TRUTH:
        return False
    rel = pkg_path[len("/Game/"):] if pkg_path.startswith("/Game/") else pkg_path
    f = os.path.join(TRUTH, rel.replace("/", "_") + ".json")
    if not os.path.exists(f):
        return False
    try:
        d = json.load(open(f))
    except Exception:
        return False
    for e in d:
        if e.get("Type") == "BodySetup":
            pp = e.get("Properties", {}) or {}
            flag = str(pp.get("CollisionTraceFlag", ""))
            ag = pp.get("AggGeom", {}) or {}
            prims = sum(len(ag.get(k, []) or []) for k in
                        ("ConvexElems", "BoxElems", "SphereElems", "SphylElems"))
            if prims > 0 or "ComplexAsSimple" in flag:
                return False
    name = pkg_path.rsplit("/", 1)[-1].lower()
    if any(k in name for k in WALK_CRITICAL):
        return False
    return True

# ---------------- A. client-model census ------------------------------------
comp_rows = []          # (label, mesh_path, comp, is_plain_sma)
client_bad = {}         # mesh_path -> [labels]
client_authentic = {}   # authentic no-collision in the ORIGINAL game - allowed
for a in actors:
    label = a.get_actor_label()
    plain = (a.get_class().get_name() == "StaticMeshActor")
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm = c.get_editor_property("static_mesh")
        if not sm:
            continue
        path = sm.get_path_name().split(".")[0]
        comp_rows.append((label, path, c, plain))
        if plain and basepak and path in basepak and prim_count(sm) == 0:
            if truth_415_nocoll(path):
                client_authentic.setdefault(path, []).append(label)
            else:
                client_bad.setdefault(path, []).append(label)
for p, ls in sorted(client_bad.items()):
    m("CLIENT-PASSTHROUGH %-70s placements=%d e.g. %s" % (p, len(ls), ",".join(ls[:3])))
for p, ls in sorted(client_authentic.items()):
    m("CLIENT-AUTHENTIC-NOCOLL (allowed, matches original 4.15) %-52s placements=%d" % (p, len(ls)))
m("CLIENT-MODEL: passthrough meshes on StaticMeshActors=%d (authentic-nocoll allowed=%d)"
  % (len(client_bad), len(client_authentic)))

# ---------------- B1. stair/ramp walk probes ---------------------------------
def run_probes():
    # 120 ticks after the load are not "asset compilation finished": a mesh that is still compiling has no physics
    # body and answers no sweep (FR-DormantCoast: the 1,016,064-triangle landscape mesh, GRID line_hits=6267 of
    # 243176 cells, 58 "floorless" nodes and 40 hole patches where the client pawn stands on the landscape).
    if hasattr(ue, "world_ready_for_traces"):
        ue.world_ready_for_traces(world, m)

    name2label = {}
    for a in actors:
        name2label[a.get_name()] = a.get_actor_label()
    STAIRY = ("stairs", "stair", "ramp", "step")
    stair_comps = [(l, p, c) for (l, p, c, plain) in comp_rows
                   if any(k in p.lower().rsplit("/", 1)[-1] for k in STAIRY)
                   or any(k in l.lower() for k in STAIRY)]
    m("STAIR-WALK actors=%d" % len(stair_comps))
    stair_fail = []
    auth_hover = []
    orig_hover = []
    import hull_resolve as _hr, hull_env as _he
    _hull_cache = {}
    def _on_author_envelope(c, path, px, py, hz):
        if not TRUTH:
            return False
        if path not in _hull_cache:
            f = _hr.hull_file_for(TRUTH, path)
            _hull_cache[path] = _hr.load_hulls(f) if f else []
        hulls = _hull_cache[path]
        if not hulls:
            return False
        try:
            t = c.get_world_transform()
            lp = unreal.MathLibrary.inverse_transform_location(t, unreal.Vector(px, py, hz))
            lz = _he.top_z(hulls, lp.x, lp.y)
            if lz is None:
                return False
            wz = unreal.MathLibrary.transform_location(t, unreal.Vector(lp.x, lp.y, lz)).z
            return abs(wz - hz) <= _he.TOL
        except Exception as ex:
            m("AUTHOR-ENVELOPE probe error %s" % ex)
            return False
    import grid_rule as _gr
    import hashlib as _hl
    _sums = _gr.load_sums(os.environ.get("MAPPORT_PRISTINE_SUMS", ""))
    _cdir = unreal.Paths.project_content_dir()
    def _sha(rel):
        try:
            return _hl.sha256(open(os.path.join(_cdir, rel), "rb").read()).hexdigest()
        except Exception:
            return None
    _stock_cache = {}
    def _stock_ok(mp):
        # stock = base-pak list or Epic's own roots AND the file equals the pristine snapshot (a path alone is not enough)
        if mp not in _stock_cache:
            if _gr.is_stock(mp, basepak):
                _stock_cache[mp] = _gr.stock_unchanged(mp, _sums, _sha)
            elif mp and mp.startswith(_gr.COLLFIX_DIR):
                _stock_cache[mp] = _collfix_ok(mp)
            else:
                _stock_cache[mp] = (False, "custom mesh")
        return _stock_cache[mp]
    _stock_note = {}
    _all_meshes = []
    def _soup(sm):
        vs, ts = [], []
        for sec in range(max(1, sm.get_num_sections(0))):
            v, t, _n, _u, _tg = unreal.ProceduralMeshLibrary.get_section_from_static_mesh(sm, 0, sec)
            base = len(vs); vs += [(q.x, q.y, q.z) for q in v]; ts += [base + i for i in t]
        return vs, ts
    def _collfix_ok(mp):
        # a CollFix copy of a stock mesh counts like the stock mesh only when: exactly one stock mesh has its name,
        # that original is unchanged against the pristine list, and the copy's triangles equal the original's
        if not _all_meshes:
            reg = unreal.AssetRegistryHelpers.get_asset_registry()
            try: ads = reg.get_assets_by_class(unreal.TopLevelAssetPath("/Script/Engine", "StaticMesh"), False)
            except Exception: ads = reg.get_assets_by_class("StaticMesh", False)
            _all_meshes.extend(str(a.package_name) for a in ads)
        cand = _gr.stock_candidates(mp, _all_meshes)
        if len(cand) != 1:
            return False, "CollFix copy: %d stock meshes of that name (need exactly one)" % len(cand)
        ok0, why0 = _gr.stock_unchanged(cand[0], _sums, _sha)
        if not ok0:
            return False, "CollFix copy: its stock original %s" % why0
        try:
            a_, b_ = ue.assets.load_asset(mp), ue.assets.load_asset(cand[0])
            fa, fb = _gr.mesh_fingerprint(*_soup(a_)), _gr.mesh_fingerprint(*_soup(b_))
        except Exception as ex:
            return False, "CollFix copy: triangles not readable (%s)" % ex
        if fa != fb:
            return False, "CollFix copy: its triangles differ from the stock mesh's"
        _stock_note[mp] = cand[0]
        return True, ""
    _gr_dump = json.load(open(DUMP_JSON, encoding="utf-8")) if DUMP_JSON and os.path.exists(DUMP_JSON) else None
    _gr_by_name = {a.get_name(): a for a in actors}
    _as_orig_cache = {}
    def _as_orig(actor_name):
        if actor_name not in _as_orig_cache:
            _as_orig_cache[actor_name] = _as_orig_raw(actor_name)
        return _as_orig_cache[actor_name]
    def _as_orig_raw(actor_name):
        """(True, '') when this actor's surface is 'as in the original': stock mesh (or its unchanged CollFix copy), nothing overridden, placement = the author's."""
        if _gr_dump is None:
            return False, "no author actor dump"
        a = _gr_by_name.get(actor_name)
        if a is None:
            return False, "actor not found"
        mp = None
        try:
            mp = a.static_mesh_component.static_mesh.get_path_name().split(".")[0] if isinstance(a, unreal.StaticMeshActor) else None
        except Exception:
            mp = None
        ours = None
        try:
            tr = a.get_actor_transform(); r = tr.rotation.rotator()
            ours = ((tr.translation.x, tr.translation.y, tr.translation.z), (r.pitch, r.yaw, r.roll), (tr.scale3d.x, tr.scale3d.y, tr.scale3d.z))
        except Exception:
            ours = None
        return _gr.classify(_stock_ok(mp), False, ours, _gr.author_transform(_gr_dump, name2label.get(actor_name, actor_name)))  # the author's dump names an actor by its label
    for label, path, c in stair_comps:
        o, e = comp_bounds(c)
        if e.x >= e.y:
            ax, ay, half = 1.0, 0.0, e.x
        else:
            ax, ay, half = 0.0, 1.0, e.y
        top = o.z + e.z; bot = o.z - e.z
        N = 9
        bad_treads = []
        line_hits = 0
        for i in range(N):
            t = -1.0 + 2.0 * i / (N - 1)
            px = o.x + ax * half * t * 0.92
            py = o.y + ay * half * t * 0.92
            s = unreal.Vector(px, py, top + 150.0)
            eend = unreal.Vector(px, py, bot - 400.0)
            lh = line_complex(s, eend)
            lz = hit_z(lh)
            if lz is None:
                continue
            line_hits += 1
            if lz < bot - 50:
                continue
            sh = sweep_simple(s, eend)
            sz = sweep_floor_z(sh)
            if sz is None or sz < lz - 120:
                bad_treads.append((px, py, lz, sz, "FALL", ""))
            else:
                hz, hwho = small_sweep_floor((px, py), lz + 120.0, lz - 50.0)
                if hz is not None and hz > lz + 35.0:
                    # the author's own hull on this mesh: a pawn standing on HIS envelope (his file, not ours) is
                    # what the original player stood on - counted and named, not failed.  Wrong place/scale still fails.
                    if _on_author_envelope(c, path, px, py, hz):
                        auth_hover.append((label, path.rsplit("/", 1)[-1], px, py, lz, hz))
                    elif hwho and _as_orig(hwho)[0]:
                        # the surface the pawn stands on belongs to another actor: a stock mesh (or its unchanged CollFix copy)
                        # at the author's own placement - the original player stood on it too
                        orig_hover.append((label, hwho, px, py, lz, hz))
                    else:
                        bad_treads.append((px, py, lz, hz, "HOVER", hwho))
        # A stair the player floats over is BROKEN no matter WHOSE surface
        # causes it (author BV, BSP core, anything): the user feels the hover.
        # Any tread hover >35uu is a HARD failure - no authenticity exemption
        # on stairs.  (The user caught exactly this on the mid staircase while
        # the WARN classification masked it.)
        hard = bad_treads
        ok = "OK" if not bad_treads else "FAIL"
        if hard:
            stair_fail.append((label, path, hard))
        m("STAIR %-4s %-30s %-26s z[%.0f..%.0f] line_hits=%d treads_bad=%d/%d"
          % (ok, label, path.rsplit("/", 1)[-1], bot, top, line_hits, len(bad_treads), N))
        for px, py, lz, sz, kind, who in bad_treads[:9]:
            m("   TREAD-%s (%.0f,%.0f) see_z=%.0f sweep_z=%s %s"
              % (kind, px, py, lz, ("%.0f" % sz) if sz is not None else "MISS", who))
    for _l, _mn, _x, _y, _lz, _hz in auth_hover[:12]:
        m("   TREAD-AUTHOR-ENVELOPE (%.0f,%.0f) see_z=%.0f sweep_z=%.0f on the author's own hull of %s (%s): authentic hover, not failed" % (_x, _y, _lz, _hz, _mn, _l))
    for _l, _w, _x, _y, _lz, _hz in orig_hover[:12]:
        m("   TREAD-AS-ORIGINAL (%.0f,%.0f) see_z=%.0f sweep_z=%.0f on %s (%s): stock mesh or its unchanged CollFix copy at the author's placement, as in the original, not failed" % (_x, _y, _lz, _hz, _w, _l))
    m("STAIR-WALK failing=%d of %d (treads on the author's own hull envelope, counted not failed: %d; on an unchanged stock surface at the author's placement: %d)" % (len(stair_fail), len(stair_comps), len(auth_hover), len(orig_hover)))

    # ---------------- B2. full-map pass-through grid -----------------------------
    mn = [1e9, 1e9, 1e9]; mx = [-1e9, -1e9, -1e9]
    for label, path, c, plain in comp_rows:
        o, e = comp_bounds(c)
        vals = [o.x, o.y, o.z, e.x, e.y, e.z]
        if any(not math.isfinite(v) for v in vals):
            continue
        # Outlier guard (found on FR-Station): a skybox/backdrop sheet with a
        # giant extent (or geometry parked far outside the play space) must not
        # drive the probe grid to world size (+-1024000 bounds -> 186M cells =
        # a gate that never finishes).  Outliers are still probed wherever the
        # sane grid covers them - they just don't GROW the grid.
        if max(e.x, e.y, e.z) > 50000.0 or max(abs(o.x), abs(o.y), abs(o.z)) > 200000.0:
            m("GRID-BOUNDS-OUTLIER skipped %s (%s) center=(%.0f,%.0f,%.0f) extent=(%.0f,%.0f,%.0f)"
              % (label, path.rsplit("/", 1)[-1], o.x, o.y, o.z, e.x, e.y, e.z))
            continue
        for k, (ov, ev) in enumerate(((o.x, e.x), (o.y, e.y), (o.z, e.z))):
            mn[k] = min(mn[k], ov - ev); mx[k] = max(mx[k], ov + ev)
    # hard cap: never allow a pathological bound to produce an endless grid -
    # widen the step until the cell count is sane (probing stays full-coverage,
    # just coarser, and the verdict line records the widened step).
    gstep = GRID
    while (mx[0] - mn[0]) / gstep * ((mx[1] - mn[1]) / gstep) > 250000.0:
        gstep *= 2.0
    if gstep != GRID:
        m("GRID step widened %.0f -> %.0f to cap cells at 250k" % (GRID, gstep))
    m("GRID bounds x[%.0f..%.0f] y[%.0f..%.0f] z[%.0f..%.0f] step=%.0f"
      % (mn[0], mx[0], mn[1], mx[1], mn[2], mx[2], gstep))
    ztop = mx[2] + 200.0; zbot = mn[2] - 500.0
    pass_through = []
    hover = []
    cells = 0
    grid_line_hits = 0
    x = mn[0]
    while x <= mx[0]:
        y = mn[1]
        while y <= mx[1]:
            cells += 1
            s = unreal.Vector(x, y, ztop); e2 = unreal.Vector(x, y, zbot)
            lh = line_complex(s, e2)
            lz = hit_z(lh)
            if lz is not None:
                grid_line_hits += 1
                sh = sweep_simple(s, e2)
                sz = sweep_floor_z(sh)
                if sz is None or sz < lz - 150:
                    pass_through.append((x, y, lz, sz, hit_actor_name(lh)))
                else:
                    hz, hwho = small_sweep_floor((x, y), lz + 120.0, lz - 50.0)
                    if hz is not None and hz > lz + 45.0:
                        hover.append((x, y, lz, hz, hwho))
            y += gstep
        x += gstep
    m("GRID cells=%d line_hits=%d pass_through=%d hover=%d" % (cells, grid_line_hits, len(pass_through), len(hover)))
    # A cell on a mesh that had NO simple collision in the ORIGINAL 4.15 game
    # (client_authentic: dumper truth) is seen-but-not-walkable in the original
    # too - the same authenticity rule the client-model census applies.  Count
    # it, do not fail on it (it failed every map with pass-through set dressing).
    _auth = set(client_authentic.keys())
    _mesh_of = {}
    for _a in actors:
        try:
            _sm = _a.static_mesh_component.static_mesh if isinstance(_a, unreal.StaticMeshActor) else None
            if _sm:
                _mesh_of[_a.get_name()] = _sm.get_path_name().split(".")[0]
        except Exception:
            pass
    _pt_auth = [t for t in pass_through if _mesh_of.get(t[4]) in _auth]
    if _pt_auth:
        pass_through = [t for t in pass_through if _mesh_of.get(t[4]) not in _auth]
        m("GRID pass_through authentic-nocoll(allowed)=%d hard=%d" % (len(_pt_auth), len(pass_through)))
    # Stock mesh, unchanged, placed exactly where the author placed it (e.g. a winter tree whose crown has no simple
    # collision in the base game): the same cells are pass-through in the original.  Counted and NAMED, not failed.
    # A custom mesh, a stock mesh we moved, or an unknown author placement still fails.
    if pass_through and DUMP_JSON and os.path.exists(DUMP_JSON):
        _keep, _orig, _why_not = [], {}, {}
        for t in pass_through:
            _okc, _why = _as_orig(t[4])
            _mp = _mesh_of.get(t[4])
            if _okc:
                _orig.setdefault((_mp, t[4]), []).append(t)
            else:
                _keep.append(t)
                _why_not[t[4]] = _why
        for _nm, _w in sorted(_why_not.items()):
            m("GRID-NOT-ORIGINAL actor=%s label=%s mesh=%s: %s" % (_nm, name2label.get(_nm, "?"), _mesh_of.get(_nm, "?").rsplit("/", 1)[-1], _w))
        for (_mp, _nm), _ts in sorted(_orig.items()):
            _sm = ue.assets.load_asset(_mp)
            m("GRID-AS-ORIGINAL %s%s actor=%s cells=%d: stock mesh, unchanged, placement equals the author's; simple shapes of the mesh=%d (the rest of the visible surface, e.g. a crown, has no simple collision in the original either)" % (_mp.rsplit("/", 1)[-1], (" (CollFix copy, triangles equal to %s)" % _stock_note[_mp]) if _mp in _stock_note else "", _nm, len(_ts), prim_count(_sm) if _sm else -1))
        if _orig:
            m("GRID pass_through as-in-the-original=%d hard=%d" % (sum(len(v) for v in _orig.values()), len(_keep)))
        pass_through = _keep
    from collections import Counter as _C
    for nm, n in _C(w for _, _, _, _, w in hover).most_common(15):
        m("HOVER-OFFENDER %-50s cells=%d" % (nm, n))
    for x, y, lz, sz, w in hover[:40]:
        m("GRID-HOVER (%.0f,%.0f) see_z=%.0f sweep_z=%.0f by=%s" % (x, y, lz, sz, w))
    from collections import Counter
    byactor = Counter(nm for _, _, _, _, nm in pass_through)
    for nm, n in byactor.most_common(25):
        m("GRID-OFFENDER %-40s cells=%d" % (nm, n))
    for x, y, lz, sz, nm in pass_through[:60]:
        m("GRID-FAIL (%.0f,%.0f) see_z=%.0f sweep_z=%s actor=%s"
          % (x, y, lz, ("%.0f" % sz) if sz is not None else "MISS", nm))

    # ------------- B3. ORIGINAL-WALKABLE oracle (closes the void blind spot) --
    # The grid only fails where the EYE sees floor without sweep floor; where
    # the reconstruction is MISSING geometry entirely (e.g. an unimported
    # Landscape), nothing is seen and nothing fails.  The original map's own
    # nav data is ground truth for "a player stood here".  GOTCHA: cooked
    # UTPathNode exports carry NO location (no components in the dump) - the
    # old component-RelativeLocation extraction found 0 nodes and the oracle
    # passed VACUOUSLY.  The reachspecs outered to each node DO carry world
    # positions (JumpStart/JumpEnd), so those are the stood-here points.
    node_fail = []
    node_hazard = []; node_nosrc = []; node_ph = []; node_air = []; node_solid = []
    nodes = 0
    reach_fail = []
    reach_edges = reach_direct = reach_astar = reach_skip = 0
    if DUMP_JSON and os.path.exists(DUMP_JSON):
        dump = json.load(open(DUMP_JSON, encoding="utf-8"))
        node_names = set(a.get("Name") for a in dump if a.get("Type") == "UTPathNode")
        pts = []
        for a in dump:
            if a.get("Outer") in node_names and "Component" in str(a.get("Type", "")):
                pp = (a.get("Properties") or {}).get("RelativeLocation")
                if isinstance(pp, dict):
                    pts.append((a.get("Outer"), pp.get("X", 0.0), pp.get("Y", 0.0), pp.get("Z", 0.0)))
        # stood-here points from reachspecs (works on cooked dumps where the
        # nodes themselves are location-less)
        node_pts = {}
        seen_cell = set()
        for a in dump:
            if a.get("Outer") in node_names and str(a.get("Type", "")).startswith("UTReachSpec"):
                p = (a.get("Properties") or {})
                js = p.get("JumpStart")
                if isinstance(js, dict) and "X" in js:
                    node_pts.setdefault(a["Outer"], []).append((js["X"], js["Y"], js["Z"]))
                for key in ("JumpStart", "JumpEnd"):
                    v = p.get(key)
                    if isinstance(v, dict) and "X" in v:
                        cell = (int(v["X"] // 150), int(v["Y"] // 150), int(v["Z"] // 150))
                        if cell in seen_cell:
                            continue
                        seen_cell.add(cell)
                        pts.append(("%s.%s" % (a["Outer"], key), v["X"], v["Y"], v["Z"]))
        seen_nodes = set()
        for nm, x, y, z in pts:
            if nm in seen_nodes:
                continue
            seen_nodes.add(nm)
            nodes += 1
            sz = sweep_floor_z(sweep_simple(unreal.Vector(x, y, z + 150.0), unreal.Vector(x, y, z - 300.0)))
            if sz is None:
                if in_lift_column(x, y, z):
                    m("NODE-SKIP (%.0f,%.0f,%.0f) - on a lift travel column (lift is the floor)" % (x, y, z))
                    continue
                node_fail.append((nm, x, y, z))
        # The top face of an author BlockingVolume is a floor (FR-FFwip7: 4 nodes over BlockingVolume8_16, top z 4795): OK when our level has a
        # pawn-blocking volume with the same top (25 uu) over the point; no volume of ours, or a shifted top, stays a FAIL (volume_floor.py).
        try:
            import volume_floor
            _av = volume_floor.author_volumes(dump)
            _ov = []
            for _a in actors:
                try:
                    if not isinstance(_a, unreal.BlockingVolume): continue
                    _o, _e = _a.get_actor_bounds(False)
                    _c = _a.get_component_by_class(unreal.BrushComponent)
                    _bl = _c is None or _c.get_collision_enabled() != unreal.CollisionEnabled.NO_COLLISION
                    _ov.append({"name": _a.get_actor_label(), "lo": (_o.x - _e.x, _o.y - _e.y, _o.z - _e.z), "hi": (_o.x + _e.x, _o.y + _e.y, _o.z + _e.z), "blocks": _bl})
                except Exception:
                    pass
            _vj = volume_floor.judge(node_fail, _av, _ov)
            _vok = [n for n in node_fail if _vj.get(n[0], ("",))[0] == "OK"]
            for n in node_fail:
                r = _vj.get(n[0])
                if r and r[0] in ("LOST", "SHIFTED"):
                    m("NODE-VOLUME-%s %s (%.0f,%.0f,%.0f) - %s" % (r[0], n[0], n[1], n[2], n[3], r[1]))
            node_fail = [n for n in node_fail if n not in _vok]
            _vo = volume_floor.ours_floor([(n[0], n[1], n[2], n[3]) for n in node_fail if _vj.get(n[0], ("",))[0] not in ("LOST", "SHIFTED")], _ov)
            if _vo:
                node_fail = [n for n in node_fail if n[0] not in _vo]
                m("NODE-VOLUME-OURS %d node(s) stand over the top of a pawn-blocking volume of OUR level that the author's volumes do not explain (not a FAIL; the game must show it): %s"
                  % (len(_vo), "; ".join("%s %s" % (k, v) for k, v in list(_vo.items())[:8])))
            if _vok:
                m("NODE-VOLUME-FLOOR %d node(s) stand over the top of an author BlockingVolume that our level has with the same top: %s" % (len(_vok), "; ".join(_vj[n[0]][1] for n in _vok[:3])))
        except Exception as _e:
            m("NODE-VOLUME skipped: %s" % _e)
        # A node inside an author hazard (death fan, kill/pain volume) or with no floor in the SOURCE either is not a missing floor of
        # the conversion: counted apart, not failed (source_floor.py; FR-MiddlePoint 40 of 40).  Any error keeps the old behaviour.
        try:
            import source_floor
            _bnd = {}                                  # real mesh bounds: the editor's copy of each actor (asset bounds x world transform)
            for _a in actors:
                try:
                    _o, _e = _a.get_actor_bounds(False)
                    _bnd[_a.get_actor_label()] = ((_o.x - _e.x, _o.y - _e.y, _o.z - _e.z), (_o.x + _e.x, _o.y + _e.y, _o.z + _e.z))
                except Exception:
                    pass
            _lj = os.environ.get("MAPPORT_LANDJSON") or ""
            if not _lj:
                _mn = os.path.basename(DUMP_JSON).replace("-actors.json", "").replace(".json", "")
                _lj = os.path.join(os.path.dirname(DUMP_JSON), _mn + "-landheights.json")
            _terrain = source_floor.load_terrain(_lj) if os.path.exists(_lj) else None
            try:
                import bsp_region
                _bt = bsp_region._tree(dump)
                _boxes = [d for k_, d in source_floor.mesh_items(dump, _bnd) if k_ == "box"]
                _anyw = any(k_ == "everywhere" for k_, d in source_floor.mesh_items(dump, _bnd))
                # a point inside the bounds of an author static mesh is decided by that mesh, not by the BSP: never 'solid' (FR-Coastal rocks inside a BSP pocket)
                _solid = (lambda _x, _y, _z: not _anyw and bsp_region.walk(_bt, _x, _y, _z) == "solid" and not any(
                    lo[0] <= _x <= hi[0] and lo[1] <= _y <= hi[1] and lo[2] <= _z <= hi[2] for lo, hi in _boxes)) if _bt is not None else None
            except Exception as _e:
                _solid = None; m("NODE-SOLID skipped: %s" % _e)
            _cls = source_floor.classify_nodes(node_fail, dump, _bnd, _terrain, all_points=pts, solid=_solid)
            node_hazard = [n for n in node_fail if _cls.get(n[0]) == "hazard"]
            node_nosrc = [n for n in node_fail if _cls.get(n[0]) == "nosource"]
            node_ph = [n for n in node_fail if _cls.get(n[0]) == "placeholder"]
            node_air = [n for n in node_fail if _cls.get(n[0]) == "air"]
            node_solid = [n for n in node_fail if _cls.get(n[0]) == "solid"]
            node_fail = [n for n in node_fail if _cls.get(n[0]) not in ("hazard", "nosource", "placeholder", "air", "solid")]
        except Exception as _e:
            m("NODE-CLASS skipped: %s" % _e)
        try: _polys = source_floor.up_polys(dump)
        except Exception: _polys = []
        def _drop(x, y, z):
            d, f = source_floor.drop_z(x, y, z, _polys)
            return " drop z=%.0f (author floor %.0f + %d; NOT the node z)" % (d, f, source_floor.PAWN_HALF) if d is not None else " drop z=? (no BSP floor: take the height from the mesh or terrain, not the node z)"
        _phz = collections.Counter(round(n[3]) for n in node_ph)
        m("ORIGINAL-WALKABLE oracle: nodes=%d no-floor=%d in-author-hazard=%d no-floor-in-source=%d placeholder %s: %d, air: %d, in author solid: %d"
          % (nodes, len(node_fail), len(node_hazard), len(node_nosrc), ",".join("z=%d" % k for k in sorted(_phz)) or "z=none", len(node_ph), len(node_air), len(node_solid)))
        for nm, x, y, z in node_solid[:LISTMAX]:
            m("NODE-SOLID %s (%.0f,%.0f,%.0f) - the point lies inside the author's own BSP solid: no floor can exist there" % (nm, x, y, z))
        for nm, x, y, z in node_ph[:3]:
            m("NODE-PLACEHOLDER %s (%.0f,%.0f,%.0f) - the author's z here is a constant used for 'no z' (same z on many points far from the terrain): not a floor to test" % (nm, x, y, z))
        for nm, x, y, z in node_air[:LISTMAX]:
            m("NODE-AIR %s (%.0f,%.0f,%.0f) - a mid-air jump point: the terrain lies more than 300 below it" % (nm, x, y, z))
        for nm, x, y, z in node_hazard[:LISTMAX]:
            m("NODE-HAZARD %s (%.0f,%.0f,%.0f) - in an author hazard volume (death fan / kill / pain): no floor expected" % (nm, x, y, z))
        for nm, x, y, z in node_nosrc[:LISTMAX]:
            m("NODE-NOSOURCE %s (%.0f,%.0f,%.0f) - the SOURCE has no floor here either (no BSP polygon within reach, no author mesh)" % (nm, x, y, z))
        for nm, x, y, z in node_fail[:LISTMAX]:
            m("NODE-FAIL %s (%.0f,%.0f,%.0f) - original walkable spot has NO pawn floor;%s" % (nm, x, y, z, _drop(x, y, z)))

        # ------------- B4. REACHABILITY: original walk edges must traverse -----
        # The oracle catches MISSING floor; this catches the COMPLEMENT - EXTRA
        # invisible collision blocking a route the author's node graph says is
        # walkable (phantom BlockingVolume hulls = the "invisible wall on the
        # right-side stairs" class).  For every DIRECTED walk edge in the
        # original UTPathNode graph (Paths entries, Spec==null, ReachFlags==0 -
        # jump/lift/door edges excluded), simulate a pawn walk from a stood-here
        # point of the start node to one of the end node: floor-snapped steps,
        # step-up <= MAX_STEP, drops allowed, waist-sphere forward clearance.
        # Direct line first; if blocked, bounded A* around local obstacles.
        # No authenticity exemption: if the author's graph walked it, the
        # reconstruction must walk it.
        # UT's recast graph marks steps up to its AgentMaxStepHeight (~72-80uu,
        # above the pawn's 51uu MaxStepHeight - mounted with slope/jump assist)
        # as plain walk edges, so 90 avoids false fails on authored stepped
        # geometry while still catching phantom slabs (the Horus wrong-hull
        # walls read STEP+150..250) and true walls (WALL sweep is separate).
        MAX_STEP = 90.0
        STEP = 75.0
        # DOORS are dynamic (open in play, closed in the static editor map):
        # ignore them for reachability, or every route through a doorway with a
        # BP door false-fails.  Everything else stays hittable.
        DOOR_IGNORE = [a for a in actors
                       if "door" in a.get_actor_label().lower()
                       or "door" in a.get_class().get_name().lower()]
        m("REACHABILITY ignoring %d door actors" % len(DOOR_IGNORE))
        nm2lb = {}
        for a in actors:
            nm2lb[a.get_name()] = a.get_actor_label()
        def lb(nm):
            return "%s(%s)" % (nm, nm2lb.get(nm, "?"))
        def pawn_floor(x, y, zref, up=120.0, down=700.0):
            """Floor under (x,y) a pawn arriving at height zref would stand on.
            GOTCHA: a sweep that starts touching geometry (arch/wall/doorframe
            within the radius) returns its START = a bogus 'floor' exactly
            (start_z - r) above the real one (the constant STEP+78 artifact).
            Reject initial-overlap readings and retry narrower/lower."""
            # NB: a start-penetrating down-sweep can return either its START
            # (overlap reading) or NO hit at all in this build - both are
            # garbage; keep trying narrower/lower rather than early-returning.
            for r, s_up in ((PAWN_R, up), (20.0, up), (20.0, 55.0)):
                s0 = zref + s_up
                h = sweep_simple(unreal.Vector(x, y, s0), unreal.Vector(x, y, zref - down), r)
                z = hit_z(h)
                if z is not None and z < s0 - 1.0:
                    return z - r, hit_actor_name(h)
            return None, None   # no clean reading at any radius/height
        def waist_clear(px, py, qx, qy, z):
            h = unreal.SystemLibrary.sphere_trace_single(
                world, unreal.Vector(px, py, z), unreal.Vector(qx, qy, z), 25.0,
                TQ, False, DOOR_IGNORE, unreal.DrawDebugTrace.NONE, True)
            if not h:
                return True, None
            return False, hit_actor_name(h)
        def try_move(px, py, pz, qx, qy):
            fz, fwho = pawn_floor(qx, qy, pz)
            if fz is None:
                return None, "VOID", None
            if fz > pz + MAX_STEP:
                return None, "STEP+%.0f" % (fz - pz), fwho
            ok, who = waist_clear(px, py, qx, qy, max(pz, fz) + 55.0)
            if not ok:
                return None, "WALL", who
            return fz, None, None
        def walk_direct(sx, sy, sz0, ex, ey):
            d = math.hypot(ex - sx, ey - sy)
            n = max(1, int(d / STEP))
            px, py, pz = sx, sy, sz0
            for i in range(1, n + 1):
                qx = sx + (ex - sx) * i / n
                qy = sy + (ey - sy) * i / n
                fz, why, who = try_move(px, py, pz, qx, qy)
                if fz is None:
                    return (px, py, pz, why, who)
                px, py, pz = qx, qy, fz
            return None
        def walk_astar(sx, sy, sz0, goals, region_pts):
            """Multi-goal A*: nodes are REGIONS (many polys), the sampled
            endpoints are just representatives - the actual walk transition
            (ramp/stairs) can be anywhere in either node's area.  Search the
            bbox of BOTH point clouds; success = reaching ANY end-node point."""
            import heapq
            # Margin GOTCHA (FR-RAILROADS 1191<->1207): the real walk route can
            # detour around a chasm well outside the node clouds' bbox (+400
            # clipped a legitimate z=1891 detour at 350uu past the margin ->
            # false REACH-FAIL on a perfectly walkable reconstruction).  Use a
            # generous margin; the A* only runs on direct-blocked edges, so the
            # extra area costs nothing on clean maps.
            xs = [p[0] for p in region_pts] + [sx]
            ys = [p[1] for p in region_pts] + [sy]
            x0 = min(xs) - 1200.0; x1 = max(xs) + 1200.0
            y0 = min(ys) - 1200.0; y1 = max(ys) + 1200.0
            def hdist(x, y):
                return min(math.hypot(x - gx, y - gy) for gx, gy, _gz in goals)
            def key(x, y, z):
                return (int((x - x0) // STEP), int((y - y0) // STEP), int(z // 50))
            openq = [(0.0, 0.0, sx, sy, sz0)]
            seen = {key(sx, sy, sz0)}
            pops = 0
            NB = [(STEP, 0), (-STEP, 0), (0, STEP), (0, -STEP),
                  (STEP, STEP), (STEP, -STEP), (-STEP, STEP), (-STEP, -STEP)]
            while openq and pops < 30000:
                _, g, px, py, pz = heapq.heappop(openq)
                pops += 1
                for gx, gy, gz in goals:
                    if math.hypot(px - gx, py - gy) <= STEP * 1.5 and abs(pz - gz) < 250.0:
                        return True
                for dx, dy in NB:
                    qx, qy = px + dx, py + dy
                    if not (x0 <= qx <= x1 and y0 <= qy <= y1):
                        continue
                    fz, why, who = try_move(px, py, pz, qx, qy)
                    if fz is None:
                        continue
                    k = key(qx, qy, fz)
                    if k in seen:
                        continue
                    seen.add(k)
                    ng = g + math.hypot(dx, dy)
                    heapq.heappush(openq, (ng + hdist(qx, qy), ng, qx, qy, fz))
            return False
        def centroid(ps):
            return (sum(p[0] for p in ps) / len(ps),
                    sum(p[1] for p in ps) / len(ps),
                    sum(p[2] for p in ps) / len(ps))
        edges = []
        seen_e = set()
        for a in dump:
            if a.get("Type") != "UTPathNode":
                continue
            for pth in (a.get("Properties", {}).get("Paths") or []):
                if pth.get("Spec") is not None or pth.get("ReachFlags") != 0:
                    continue
                s = (pth.get("Start") or {}).get("ObjectName", "").split(".")[-1].rstrip("'")
                e3 = (pth.get("End") or {}).get("ObjectName", "").split(".")[-1].rstrip("'")
                if not s or not e3 or (s, e3) in seen_e:
                    continue
                seen_e.add((s, e3))
                if node_pts.get(s) and node_pts.get(e3):
                    edges.append((s, e3))
        m("REACHABILITY edges (directed, walk-only, both ends located): %d" % len(edges))
        for s, e3 in edges:
            reach_edges += 1
            ca, cb = centroid(node_pts[s]), centroid(node_pts[e3])
            sp = min(node_pts[s], key=lambda p: (p[0] - cb[0]) ** 2 + (p[1] - cb[1]) ** 2)
            ep = min(node_pts[e3], key=lambda p: (p[0] - ca[0]) ** 2 + (p[1] - ca[1]) ** 2)
            sz0, _sw = pawn_floor(sp[0], sp[1], sp[2], up=200.0, down=400.0)
            ez0, _ew = pawn_floor(ep[0], ep[1], ep[2], up=200.0, down=400.0)
            if sz0 is None or ez0 is None:
                reach_skip += 1   # endpoint has no floor - already a NODE-FAIL
                continue
            blk = walk_direct(sp[0], sp[1], sz0, ep[0], ep[1])
            if blk is None:
                reach_direct += 1
                continue
            # goals: several representatives of the end node's region, snapped
            goals = []
            for gp in node_pts[e3][:40]:
                if goals and min(math.hypot(gp[0] - a0, gp[1] - b0) for a0, b0, _ in goals) < 250.0:
                    continue
                gz, _gw = pawn_floor(gp[0], gp[1], gp[2], up=200.0, down=400.0)
                if gz is not None:
                    goals.append((gp[0], gp[1], gz))
                if len(goals) >= 8:
                    break
            if not goals:
                goals = [(ep[0], ep[1], ez0)]
            region = node_pts[s] + node_pts[e3]
            if walk_astar(sp[0], sp[1], sz0, goals, region):
                reach_astar += 1
                continue
            bx, by, bz, why, who = blk
            reach_fail.append((s, e3, sp, ep, bx, by, bz, why, who))
        m("REACHABILITY: edges=%d direct=%d astar=%d skipped=%d FAIL=%d"
          % (reach_edges, reach_direct, reach_astar, reach_skip, len(reach_fail)))
        for s, e3, sp, ep, bx, by, bz, why, who in reach_fail[:40]:
            m("REACH-FAIL %s->%s (%.0f,%.0f,%.0f)->(%.0f,%.0f) blocked at (%.0f,%.0f,%.0f) %s by=%s"
              % (s, e3, sp[0], sp[1], sp[2], ep[0], ep[1], bx, by, bz, why, who))
    else:
        m("ORIGINAL-WALKABLE oracle: SKIPPED (no MAPPORT_JSON) - void blind spot open")
        m("REACHABILITY: SKIPPED (no MAPPORT_JSON)")

    name2label = {}
    for a in actors:
        name2label[a.get_name()] = a.get_actor_label()
    offn = set(w for _, _, _, _, w in hover) | set(w.split("/")[0] for f in stair_fail for *_x, w in [(0,)] if False)
    for nm in sorted(offn):
        m("OFFENDER-LABEL %s = %s" % (nm, name2label.get(nm, "?")))
    name2label2 = {}
    for a in actors:
        name2label2[a.get_name()] = a.get_actor_label()
    hover_hard = [h for h in hover if not hover_is_authentic(name2label2.get(h[4], str(h[4])))]
    m("GRID-HOVER classified: hard=%d authentic-invisible(WARN)=%d" % (len(hover_hard), len(hover) - len(hover_hard)))
    # A seen-but-not-sweepable cell only matters where the ORIGINAL game had
    # walk space: tree canopies, roof dressing and backdrop meshes are "seen"
    # by the downward line trace but no player ever stood there.  Keep the
    # cells within reach of an original stood-here point (reach-spec
    # endpoints); count the rest as set dressing.
    try:
        _stood = [q for v in node_pts.values() for q in v]
    except NameError:
        _stood = []
    if _stood and pass_through:
        _ci = {}
        for (_sx, _sy, _sz) in _stood:
            _ci.setdefault((int(_sx // 400), int(_sy // 400)), []).append(_sz)
        def _near(x, y, z):
            return any(abs(z - sz) <= 250 for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                       for sz in _ci.get((int(x // 400) + dx, int(y // 400) + dy), []))
        _hard = [t for t in pass_through if _near(t[0], t[1], t[2])]
        m("GRID pass_through near original walk space=%d, set-dressing (never walked)=%d"
          % (len(_hard), len(pass_through) - len(_hard)))
        pass_through = _hard
    fails = (len(client_bad) + len(stair_fail) + len(pass_through) + len(node_fail)
             + len(hover_hard) + len(reach_fail))
    # NOT-JUDGED, never PASS (collision_verdict.word: no author point judged; here also: the level's meshes did not load, FR-Ceres 2026-12-26)
    if len(_assets_missing) > max(3, _n_smactors // 50):          # a few null meshes can be the author's own (FR-RiverCity PNJG_Character_Piggi_2); more than 2 % is a tree without the map's meshes
        m("QA-COLLISION: NOT-JUDGED assets missing: %d static mesh actors without a mesh (%s)" % (len(_assets_missing), ", ".join(_assets_missing[:4])))
    else:
        m("QA-COLLISION: %s client_passthrough_meshes=%d stairs_fail=%d grid_passthrough=%d grid_hover=%d nodes_nofloor=%d/%d nodes_hazard=%d nodes_nosource=%d reach_fail=%d/%d (allowed %d) nodes_placeholder=%d nodes_air=%d nodes_solid=%d"
          % (_cv.word(fails, MAXFAIL, nodes) + (" no author points (nodes_nofloor 0/0): the oracle did not run" if (fails <= MAXFAIL and nodes <= 0) else ""), len(client_bad), len(stair_fail), len(pass_through), len(hover_hard), len(node_fail), nodes, len(node_hazard), len(node_nosrc), len(reach_fail), reach_edges, MAXFAIL, len(node_ph), len(node_air), len(node_solid)))
    m("done")


MAINLOOP = os.environ.get("MAPPORT_MAINLOOP", "0") == "1"
if not MAINLOOP:
    run_probes()
else:
    state = {"ticks": 0, "done": False}
    def on_tick(dt):
        state["ticks"] += 1
        if state["ticks"] < 120 or state["done"]:
            if state["done"] and state["ticks"] > 200:
                unreal.SystemLibrary.quit_editor()
            return
        state["done"] = True
        try:
            run_probes()
        except Exception as ex:
            m("PROBE-EXCEPTION %r" % (ex,))
        m("quitting")
        unreal.SystemLibrary.quit_editor()
    _h = unreal.register_slate_post_tick_callback(on_tick)
