"""floor_check.py: does a pawn have ground under every place the map sends it?  Read-only (the map is never saved).

Runs on the FINAL saved map (rebake.sh, after the nav step, before closure/cook).  Probe points:
  START   every PlayerStart (the actor location is the pawn's capsule centre)
  OBJ     Flag Run spawner / delivery point; flag bases when the map has no Flag Run pair
  PICKUP  pickup, weapon, armor, powerup bases, supply chests, jump pads, rally points
  NAV     the walkable surface: the saved nav mesh sampled on a grid, kept when a walking path from a PlayerStart
          reaches the sample.  The nav mesh is built from the editor's collision INCLUDING per-triangle (complex)
          geometry, the pawn moves on SIMPLE collision only: a surface the nav mesh covers and the sweep below does not
          find is a floor the bots are routed over and every pawn falls through.
          (The author's UT path nodes in bundle/level/nav.json.gz carry poly references, no positions, and the dump has
          no Recast tiles, so they cannot be placed in the world; their points of interest are the actors above.)
Query per point: the game's own movement query, a sweep of UTCharacter's capsule (radius 40, half height 108) straight
down against SIMPLE collision with the "Pawn" profile, from the point to the world's KillZ.  A line trace on the
Visibility channel or against complex collision sees meshes the pawn falls through; it is printed next to the sweep
for the failing points (columns line_complex_z / line_simple_z), never used for the verdict.
The collision scene exists only after the asset-compile flush (ue_compat.world_ready_for_traces; "collision scene"
line in the status).
Verdict per point (drop = pawn centre at the point - pawn centre where the sweep lands):
  OK    lands, drop <= SAFE.  SAFE = MaxSafeFallSpeed^2 / (2 g) = 2400^2 / (2 * 2154) = 1337 uu: UTCharacter takes
        fall damage only above 2400 uu/s (UTCharacter.cpp TakeFallingDamage), DefaultGravityZ -2154.
  DEEP  lands, drop > SAFE (the pawn arrives hurt: nobody authors a start or a walkable point that high)
  FALL  nothing above KillZ, or the pawn's physics volume at the point, on the way down or where it lands is a
        KillZVolume or a pain volume with >= 100 damage/s (volume bodies queried by overlap, highest Priority wins)
  HIGH  (OBJ only) the objective is more than 300 uu above the ground the pawn lands on: it hangs over a pit
  TIE   (reported, does not fail) such a volume shares the top priority with a harmless one at that spot, EXCEPT at a player start (FALL: it spawns into whichever the engine lists first)
  HOLE  (NAV only, reported, does not fail) the nav surface has no pawn floor within 120 uu but the pawn lands safely
        lower down: a walkable surface without simple collision over other ground
Status (MAPPORT_STATUS), last verdict line:
  FLOOR-CHECK OK points=N (start=a obj=b pickup=c nav=d) hole=h ...
  FLOOR-CHECK FAIL fall=a deep=b high=c of N [kind:count ...]: KIND:label(x,y,z) ... (first 8)      -> holds the map (buildwarn_lines.sh)
  FLOOR-CHECK NA <why>                                                        (no map, no points)
Every point goes to MAPPORT_FLOOR_TSV (default <status dir>/<Map>_floorcheck.tsv).
env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_FLOOR_TSV, MAPPORT_FLOOR_POINTS="label:x,y,z;..." (extra points, kind
EXTRA, z = pawn centre), MAPPORT_FLOOR_NAV=0 (no nav sampling), MAPPORT_FLOOR_STEP (grid, default 200),
MAPPORT_FLOOR_NAVMAX (default 4000 swept nav points), MAPPORT_FLOOR_PICKUP_FAIL=1|0|restored (see PICKUP_MODE below).
"""
import unreal, os, time
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import floor_sweep

PKG = os.environ.get("MAPPORT_OUTPKG", "")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/floor_check_status.txt")
MAP = PKG.rsplit("/", 1)[-1]
TSV = os.environ.get("MAPPORT_FLOOR_TSV") or os.path.join(os.path.dirname(SF), MAP + "_floorcheck.tsv")
R, HH = 40.0, 108.0                      # UTCharacter.cpp: InitCapsuleSize(40, 108)
MAX_SAFE_SPEED, GRAVITY = 2400.0, 2154.0  # UTCharacter.cpp MaxSafeFallSpeed; DefaultEngine.ini DefaultGravityZ
HOLE_DZ = 120.0
OBJ_HIGH = 320.0   # objective actor more than 300 uu above the ground a pawn lands on (FR-Aycombohon: 521 over the pit)
STEP = float(os.environ.get("MAPPORT_FLOOR_STEP", "200"))
NAVMAX = int(os.environ.get("MAPPORT_FLOOR_NAVMAX", "4000"))
DO_NAV = os.environ.get("MAPPORT_FLOOR_NAV", "1") != "0"
# pickups over nothing are REPORTED (pickup_over_nothing=n), not failing, by default ("0").  "1" = every one fails;
# "restored" = a pickup base the faithful restore placed (label RESTORED_*) with nothing under it above KillZ fails.
# Why not failing: client drops 2026-12-25 (host-a verify59-n3/floor2).  True: FR-D-Day-v3 ArmorBase3 (pawn dies), FR-City
# ShockAmmoPickup5 (landscape was missing), FR-citadel PowerupBase_9 / WeaponBase_29 and FR-Coastal's two cable rally
# points (pawn dies).  False: FR-Crescendo (pawn STANDS at 3 of 4 flagged pickups: a floor this commandlet does not
# see), jump pads (the pawn is launched: FR-citadel, FR-Grim, FR-Fortress-V5); real-source maps hang powerups in the
# air (CTF-Castle, DM-Mik14b).
PICKUP_MODE = os.environ.get("MAPPORT_FLOOR_PICKUP_FAIL", "0")
PICKUP_FAIL = PICKUP_MODE == "1"
T0 = time.time()
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("FLOORCHECK: " + str(s))

def prop(o, name, default=None):
    try: return o.get_editor_property(name)
    except Exception: return default

world = ue.load_map(PKG) if PKG else None
if world is None:
    m("FLOOR-CHECK NA map %s did not load" % PKG); m("done"); raise SystemExit
# A pythonscript commandlet never ticks: until the asset-compile queue is flushed the level's meshes have NO physics
# body and every sweep returns nothing (ue_compat.world_ready_for_traces: FR-BrokenStreet 0 of 400 before, 396 after).
h1, n1 = ue.world_ready_for_traces(world, m)
if n1 and h1 < 0.5 * n1:
    m("FLOOR-CHECK NA the collision scene is not built in this editor run (%d of %d actors answer a trace): no verdict" % (h1, n1)); m("done"); raise SystemExit
acts = ue.actors().get_all_level_actors()
# the saved level's actor labels: audit_census.py takes a rebuilt Blueprint actor as present only when its label is here
try:
    import json as _json
    with open(os.path.join(os.path.dirname(SF), MAP + "-levellabels.json"), "w") as _f:
        _json.dump({"map": MAP, "n": len(acts), "labels": sorted(a.get_actor_label() for a in acts)}, _f)
except Exception as _ex:
    m("LEVEL-LABELS not written: %r" % (_ex,))
ws = world.get_world_settings()
killz = prop(ws, "kill_z", -1.0e6)
g = GRAVITY
if prop(ws, "global_gravity_set", False):
    gz = abs(prop(ws, "global_gravity_z", 0.0) or 0.0)
    if gz > 1.0: g = gz
SAFE = MAX_SAFE_SPEED * MAX_SAFE_SPEED / (2.0 * g)

# ---- probe points and lethal volumes ---------------------------------------------------------------------------
PICK = ("Pickup", "WeaponBase", "ArmorBase", "PowerupBase", "Health_", "SupplyChest", "JumpPad", "RallyPoint", "WeaponLocker")
pts, lethal, navvols, physvols = [], [], [], []   # pts: [kind, label, x, y, zc (pawn centre), actor]
flagbases = []
for a in acts:
    cn = a.get_class().get_name()
    try: l = a.get_actor_location()
    except Exception: continue
    if "PlayerStart" in cn:
        pts.append(["START", a.get_actor_label(), l.x, l.y, l.z, a])
    elif "BlitzFlagSpawner" in cn or "BlitzDeliveryPoint" in cn:
        pts.append(["OBJ", a.get_actor_label(), l.x, l.y, l.z + HH + 20.0, a])
    elif "FlagBase" in cn:
        flagbases.append(["OBJ", a.get_actor_label(), l.x, l.y, l.z + HH + 20.0, a])
    elif any(k in cn for k in PICK):
        pts.append(["PICKUP", a.get_actor_label(), l.x, l.y, l.z + HH + 20.0, a])
    if "NavMeshBoundsVolume" in cn:
        navvols.append(a.get_actor_bounds(False))
    if isinstance(a, unreal.PhysicsVolume):
        dps = 0.0
        if "KillZVolume" in cn: dps = 1.0e9
        elif prop(a, "pain_causing", False): dps = float(prop(a, "damage_per_sec", 0.0) or 0.0)
        o, e = a.get_actor_bounds(False)
        v = {"a": a, "label": a.get_actor_label(), "prio": int(prop(a, "priority", 0) or 0), "lethal": dps >= 100.0,
             "box": (o.x - e.x, o.x + e.x, o.y - e.y, o.y + e.y, o.z - e.z, o.z + e.z)}
        physvols.append(v)
        if v["lethal"]: lethal.append(v)
if not any("Blitz" in p[5].get_class().get_name() for p in pts if p[0] == "OBJ"):
    pts += flagbases; flagbases = []
for t in os.environ.get("MAPPORT_FLOOR_POINTS", "").split(";"):
    if ":" in t:
        lab, v = t.split(":", 1); v = [float(x) for x in v.replace(" ", ",").split(",") if x.strip()]
        if len(v) == 3: pts.append(["EXTRA", lab.strip(), v[0], v[1], v[2], None])
m("map %s actors=%d killz=%.0f safe_drop=%.0f lethal_volumes=%d flagbases_ignored=%d" % (PKG, len(acts), killz, SAFE, len(lethal), len(flagbases)))

# ---- nav surface samples ---------------------------------------------------------------------------------------
NS = unreal.NavigationSystemV1
navinfo = "off"
def nav_points():
    global navinfo
    starts = [p for p in pts if p[0] == "START"]
    if navvols:
        lo = [min(o.x - e.x for o, e in navvols), min(o.y - e.y for o, e in navvols), min(o.z - e.z for o, e in navvols)]
        hi = [max(o.x + e.x for o, e in navvols), max(o.y + e.y for o, e in navvols), max(o.z + e.z for o, e in navvols)]
    elif pts:
        lo = [min(p[2] for p in pts) - 3000, min(p[3] for p in pts) - 3000, min(p[4] for p in pts) - 1500]
        hi = [max(p[2] for p in pts) + 3000, max(p[3] for p in pts) + 3000, max(p[4] for p in pts) + 1500]
    else:
        navinfo = "no bounds"; return []
    if navvols and pts:   # a nav volume far larger than the play area made the grid useless (FR-City: step 11102, 0 samples)
        plo = [min(p[2] for p in pts) - 3000, min(p[3] for p in pts) - 3000, min(p[4] for p in pts) - 1500]
        phi = [max(p[2] for p in pts) + 3000, max(p[3] for p in pts) + 3000, max(p[4] for p in pts) + 1500]
        lo = [max(a, b) for a, b in zip(lo, plo)]; hi = [min(a, b) for a, b in zip(hi, phi)]
    lo[2] = max(lo[2], killz)
    step, zstep = STEP, 200.0
    while ((hi[0] - lo[0]) / step + 1) * ((hi[1] - lo[1]) / step + 1) * ((hi[2] - lo[2]) / zstep + 1) > 3000000: step *= 1.25
    ext = unreal.Vector(step * 0.5, step * 0.5, zstep * 0.5)
    seen, out, x = set(), [], lo[0]
    while x <= hi[0]:
        y = lo[1]
        while y <= hi[1]:
            z = lo[2]
            while z <= hi[2]:
                try:
                    r = NS.project_point_to_navigation(world, unreal.Vector(x, y, z), None, None, ext)
                except Exception:
                    r = None
                if isinstance(r, tuple): r = r[1] if (len(r) > 1 and r[0]) else None
                if r is not None and r is not False and not isinstance(r, bool):
                    k = (round(r.x / 50.0), round(r.y / 50.0), round(r.z / 50.0))
                    if k not in seen:
                        seen.add(k); out.append((r.x, r.y, r.z))
                z += zstep
            y += step
        x += step
    found = len(out)
    # keep what a walking path from a start reaches (roofs and prop tops carry nav polys too)
    reach, srcs = None, []
    if starts and out:
        n = len(starts); srcs = [starts[i] for i in sorted(set((0, n // 3, (2 * n) // 3, n - 1)))]
        def reaches(s, p):
            try:
                path = NS.find_path_to_location_synchronously(world, unreal.Vector(s[2], s[3], s[4] - HH), unreal.Vector(p[0], p[1], p[2]))
                return bool(path) and path.is_valid() and not path.is_partial() and len(path.get_editor_property("path_points")) > 0
            except Exception:
                return None
        test = reaches(srcs[0], (srcs[0][2], srcs[0][3], srcs[0][4] - HH))
        if test is not None:
            keep = [p for p in out if any(reaches(s, p) for s in srcs)]
            if keep: reach = len(keep); out = keep
    if len(out) > NAVMAX:
        k = len(out) / float(NAVMAX); out = [out[int(i * k)] for i in range(NAVMAX)]
    navinfo = "grid=%.0f found=%d reachable=%s swept=%d" % (step, found, reach if reach is not None else "NA(all kept)", len(out))
    return out
if DO_NAV:
    for i, (x, y, z) in enumerate(nav_points()):
        pts.append(["NAV", "nav%d" % i, x, y, z + HH + 15.0, None])
m("nav samples: %s (%.0fs)" % (navinfo, time.time() - T0))

# ---- the sweep -------------------------------------------------------------------------------------------------
NONE = unreal.DrawDebugTrace.NONE
TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
def sweep(x, y, z0, z1, ign):
    h = unreal.SystemLibrary.capsule_trace_single_by_profile(world, unreal.Vector(x, y, z0), unreal.Vector(x, y, z1), R, HH, "Pawn", False, ign, NONE, True)
    return h.to_tuple() if h else None
def thin(x, y, z0, z1, ign):
    h = unreal.SystemLibrary.capsule_trace_single_by_profile(world, unreal.Vector(x, y, z0), unreal.Vector(x, y, z1), 8.0, HH, "Pawn", False, ign, NONE, True)
    return h.to_tuple() if h else None
def line(x, y, z0, z1, cx, ign):
    h = unreal.SystemLibrary.line_trace_single(world, unreal.Vector(x, y, z0), unreal.Vector(x, y, z1), TQ, cx, ign, NONE, True)
    return ("%.0f" % h.to_tuple()[4].z) if h else "none"
def what(t):
    a, c = t[9], t[10]; al = cl = mesh = coll = ""
    try:
        if a is not None: al = a.get_actor_label(); cl = a.get_class().get_name()
        if c is not None:
            sm = prop(c, "static_mesh")
            if sm is not None:
                mesh = sm.get_path_name().split(".")[0]; bs = prop(sm, "body_setup"); n = 0
                if bs is not None:
                    ag = bs.get_editor_property("agg_geom")
                    for p in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems"):
                        try: n += len(ag.get_editor_property(p))
                        except Exception: pass
                    coll = "prims=%d,%s" % (n, str(bs.get_editor_property("collision_trace_flag")).split(".")[-1].split(":")[0])
            else: mesh = c.get_class().get_name()
    except Exception: pass
    return al, cl, mesh, coll
# The pawn's physics volume, as USceneComponent::UpdatePhysicsVolume picks it: of the volumes whose BODY contains the
# capsule centre the one with the highest Priority; a KillZVolume kills on entry.  A volume without a body (the T3D
# import drops volume bodies) is not found here either, as in the game.  Equal priorities: the engine takes whichever
# the overlap query returns first, so a lethal volume tied with a harmless one is reported as TIE, not as a verdict.
OT = [unreal.ObjectTypeQuery.OBJECT_TYPE_QUERY1, unreal.ObjectTypeQuery.OBJECT_TYPE_QUERY2, unreal.ObjectTypeQuery.ECC_GAME_VOLUME]
def pawn_overlaps(x, y, z):
    """Volumes that contain the point: the object-type query of before (world static / dynamic) PLUS the game-volume channel.  A UTGameVolume
    has object type ECC_GAME_VOLUME, which the two-type list did not reach: every team volume read as 'no body', and a start in a kill slab
    AND a team volume looked like a plain fall.  (A capsule sweep by the Pawn profile is no replacement: a multi sweep reports no initial
    overlap of an overlap-type volume unless it also hits something blocking.)"""
    try: return list(unreal.SystemLibrary.sphere_overlap_actors(world, unreal.Vector(x, y, z), 1.0, OT, unreal.PhysicsVolume, []) or [])
    except Exception: return []
def volume_at(x, y, z):
    cand = [v for v in physvols if v["box"][0] <= x <= v["box"][1] and v["box"][2] <= y <= v["box"][3] and v["box"][4] <= z <= v["box"][5]]
    if not cand: return None, False
    names = set(g.get_path_name() for g in pawn_overlaps(x, y, z))
    inside = [v for v in cand if v["a"].get_path_name() in names]
    if not inside: return None, False
    top = max(v["prio"] for v in inside); best = [v for v in inside if v["prio"] == top]
    leth = [v for v in best if v["lethal"]]
    if not leth: return None, False
    # a KillZVolume kills on entry: tied with a harmless volume (a team volume at the same priority) the pawn lives or dies by the order of the engine's overlap
    # result, which is not a verdict to wave through (FR-BrokenStreet: 19 of 19 deaths) -> it counts as lethal, whatever the point.  Pain volumes keep the TIE.
    kz = any("KillZ" in v["a"].get_class().get_name() for v in leth)
    return leth[0]["label"] + ("" if len(leth) == len(best) else " tied with " + ",".join(v["label"] for v in best if not v["lethal"])), (len(leth) != len(best)) and not kz
def killed(x, y, ztop, zbot):
    # (volume, tie) for the pawn centre at the point, where it lands, and inside every lethal volume it passes on the way
    zs = [ztop, zbot]
    for v in lethal:
        b = v["box"]
        if b[0] <= x <= b[1] and b[2] <= y <= b[3] and b[4] <= ztop and b[5] >= zbot:
            lo, hi = max(b[4], zbot), min(b[5], ztop); zs += [lo + 1.0, (lo + hi) * 0.5, hi - 1.0]
    tie = None
    for z in zs:
        k, t = volume_at(x, y, z)
        if k and not t: return k + " at z %.0f" % z, False
        if k and tie is None: tie = k + " at z %.0f" % z
    return tie, tie is not None
nobody = []
for v in physvols:
    b = v["box"]; c = ((b[0] + b[1]) * 0.5, (b[2] + b[3]) * 0.5, (b[4] + b[5]) * 0.5)
    got = pawn_overlaps(*c)
    if v["a"].get_path_name() not in set(g.get_path_name() for g in got): nobody.append(v["label"])
m("physics volumes=%d lethal=%s not found by an overlap at their own centre (no body, or a hollow shape)=%s" % (len(physvols), [v["label"] for v in lethal], nobody))

rows, cnt, bad = [], {}, []
pkc = {"fail": 0, "info": 0}
for kind, lab, x, y, zc, actor in pts:
    ign = [actor] if actor is not None else []
    note = ""; t = None; z0 = zc; wall_floor = None
    if zc <= killz:
        verdict, drop, fz = "FALL", "", ""; note = "point below KillZ %.0f" % killz
    else:
        t, z0, inside_of, ign = floor_sweep.sweep_down(sweep, x, y, zc, killz, ign, lambda a: a.get_actor_label())
        if inside_of: note = "starts inside %s (ignored)" % ",".join(inside_of)
        if inside_of and not t and kind == "NAV":
            # A nav sample closer than the capsule radius to a wall of the very body it stands on: the pawn-sized
            # capsule touches the wall at every height, the body is ignored above and nothing is left (FR-8-Ball-v02:
            # 81 samples along the boundary wall of the merged BSP shell, the floor is that same actor).  Ask again
            # with a thin capsule from the sample, nothing ignored: a floor it finds is the floor.
            t2 = thin(x, y, zc, killz, [actor] if actor is not None else [])
            if t2 and not t2[1]:
                t = t2; z0 = zc; note = "by a wall of %s: floor by thin probe" % ",".join(inside_of)
            else:
                # the sample lies in the wall plane itself (8-Ball: 9-18 uu beyond it): a simple line from the sample
                h = unreal.SystemLibrary.line_trace_single(world, unreal.Vector(x, y, zc), unreal.Vector(x, y, killz), TQ, False, [actor] if actor is not None else [], NONE, True)
                if h and (zc - HH) - h.to_tuple()[4].z <= HOLE_DZ:
                    wall_floor = h.to_tuple()[4].z; note = "in a wall of %s: floor by line" % ",".join(inside_of)
        if t and t[1]:
            verdict, drop, fz = "OK", 0.0, zc - HH; note = "embedded (capsule starts in geometry up to +150)"
            k, tie = killed(x, y, zc, zc)
            if k: verdict = "TIE" if (tie and kind != "START") else "FALL"; note = "kill volume %s; %s" % (k, note)
        elif not t and wall_floor is not None:
            verdict, drop, fz = "OK", 0.0, wall_floor
        elif not t:
            verdict, drop, fz = "FALL", "", ""; note = (note + "; " if note else "") + "nothing above KillZ %.0f" % killz
            k, tie = killed(x, y, zc, killz)
            if k: note += "; kill volume %s" % k
        else:
            land = t[4].z; drop = max(0.0, zc - land); fz = t[5].z
            k, tie = killed(x, y, zc, land)
            if k and (not tie or kind == "START"): verdict = "FALL"; note = "kill volume %s" % k + ("" if not tie else " (same priority as a harmless volume: the pawn spawns into whichever the engine's overlap result lists first)")
            elif drop > SAFE: verdict = "DEEP"
            elif kind == "OBJ" and drop > OBJ_HIGH: verdict = "HIGH"; note = "objective %.0f uu above the ground under it" % (drop - 20.0)
            elif k: verdict = "TIE"; note = "kill volume %s" % k
            elif kind == "NAV" and drop > HOLE_DZ: verdict = "HOLE"
            else: verdict = "OK"
            if z0 != zc: note = (note + "; " if note else "") + "swept from +%.0f" % (z0 - zc)
    al = cl = mesh = coll = lc = ls = ""
    if t and not t[1]: al, cl, mesh, coll = what(t)
    if verdict != "OK":
        lc = line(x, y, zc, killz - 10.0, True, ign); ls = line(x, y, zc, killz - 10.0, False, ign)
    cnt[(kind, verdict)] = cnt.get((kind, verdict), 0) + 1
    pk_fail = PICKUP_FAIL or (PICKUP_MODE == "restored" and verdict == "FALL" and str(lab).startswith("RESTORED_"))
    if kind == "PICKUP" and verdict in ("FALL", "DEEP", "HIGH"): pkc["fail" if pk_fail else "info"] += 1
    fails = verdict in ("FALL", "DEEP", "HIGH") and (kind != "PICKUP" or pk_fail)
    if fails: bad.append("%s:%s(%.0f,%.0f,%.0f)%s" % (kind, lab, x, y, zc, "" if verdict == "FALL" else "%s%.0f" % (verdict.lower(), drop)))
    rows.append((kind, lab, "%.0f" % x, "%.0f" % y, "%.0f" % zc, verdict + ("" if fails or verdict in ("OK", "HOLE", "TIE") else "(info)"),
                 ("%.0f" % drop) if drop != "" else "", ("%.0f" % fz) if fz != "" else "", al, cl, mesh, coll, lc, ls, note))
with open(TSV, "w") as f:
    f.write("kind\tlabel\tx\ty\tz_pawn_centre\tverdict\tdrop\tfloor_z\thit_actor\thit_class\thit_mesh\thit_collision\tline_complex_z\tline_simple_z\tnote\n")
    for r in rows: f.write("\t".join(str(v) for v in r) + "\n")

def n(kind=None, verdict=None):
    return sum(v for (k, vd), v in cnt.items() if (kind is None or k == kind) and (verdict is None or vd == verdict))
kinds = " ".join("%s=%d" % (k.lower(), n(k)) for k in ("START", "OBJ", "PICKUP", "NAV", "EXTRA") if n(k))
_pk = pkc["info"]
tail = "(%s) tie=%d hole=%d%s nav: %s safe_drop=%.0f killz=%.0f %.0fs" % (kinds, n(None, "TIE"), n(None, "HOLE"), (" pickup_over_nothing=%d" % _pk) if _pk else "", navinfo, SAFE, killz, time.time() - T0)
if not pts:
    m("FLOOR-CHECK NA no probe points " + tail)
elif bad:
    per = " ".join("%s:%d" % (k.lower(), n(k, "FALL") + n(k, "DEEP") + n(k, "HIGH")) for k in ("START", "OBJ", "NAV", "EXTRA") if n(k, "FALL") + n(k, "DEEP") + n(k, "HIGH")) + ((" pickup:%d" % pkc["fail"]) if pkc["fail"] else "")
    nf = lambda v: n(None, v) - n("PICKUP", v) + (n("PICKUP", v) if PICKUP_FAIL else (pkc["fail"] if v == "FALL" else 0))
    m("FLOOR-CHECK FAIL fall=%d deep=%d high=%d of %d [%s]: %s%s %s" % (nf("FALL"), nf("DEEP"), nf("HIGH"), len(pts), per, " ".join(bad[:8]), " ..." if len(bad) > 8 else "", tail))
else:
    m("FLOOR-CHECK OK points=%d %s" % (len(pts), tail))
# ---- SLOT-CHECK (same read-only run): every visible mesh actor draws with a material.  A mesh built from a description has a section but NO
# material slot until static_materials is set (import_landscape.py bound its material with set_material(), which does nothing on such a mesh:
# the published FR-Invictus-Beta009W terrain was the grey-blue default checkerboard).  FAIL = a visible component whose mesh has vertices and no slot,
# or an empty slot, or (landscape actors) the engine's default grid material.  The default grid material on a BSP bucket is only counted.
try:
    SL = unreal.EditorStaticMeshLibrary
    bad_slot, grid_other, seen_m = [], 0, 0
    skip = {"nomesh": 0, "hidden": 0, "invisible": 0, "nomainpass": 0, "noverts": 0}
    for a in acts:
        for c in a.get_components_by_class(unreal.StaticMeshComponent):
            sm = prop(c, "static_mesh")
            if sm is None: skip["nomesh"] += 1; continue
            if prop(c, "hidden_in_game", False): skip["hidden"] += 1; continue
            if not prop(c, "visible", True): skip["invisible"] += 1; continue
            if not prop(c, "render_in_main_pass", True): skip["nomainpass"] += 1; continue
            try: _e = sm.get_bounds().box_extent; nv = 1 if (_e.x + _e.y + _e.z) > 1.0 else 0      # the mesh has geometry (get_number_verts answers 0 in this editor run)
            except Exception: nv = 1
            if nv <= 0: skip["noverts"] += 1; continue
            seen_m += 1
            lab = a.get_actor_label(); nm = c.get_num_materials(); mats = [c.get_material(i) for i in range(nm)]
            land = lab.startswith("COLLISION_Landscape")
            if nm == 0: bad_slot.append("%s(no slot)" % lab); continue
            for mt in mats:
                if mt is None: bad_slot.append("%s(empty slot)" % lab); break
                if "WorldGridMaterial" in mt.get_path_name():
                    if land: bad_slot.append("%s(default grid material)" % lab); break
                    grid_other += 1
    if bad_slot:
        m("SLOT-CHECK FAIL %d of %d visible mesh components draw without a material: %s%s (default grid material on other meshes: %d)" % (len(bad_slot), seen_m, " ".join(bad_slot[:8]), " ..." if len(bad_slot) > 8 else "", grid_other))
        m("SLOT-CHECK skipped %s" % (skip,))
    else:
        m("SLOT-CHECK OK %d visible mesh components, every slot set (default grid material on other meshes: %d; skipped %s)" % (seen_m, grid_other, skip))
except Exception as _sx:
    m("SLOT-CHECK NA %r" % (_sx,))
# ---- NOMESH-CHECK (same read-only run, the END of the build: every restore step has run): a StaticMeshActor with no mesh is invisible.  BP_Rotate_Mesh_C (a StaticMeshActor
# Blueprint whose mesh is only on the instance) came out meshless (14 fans of FR-Flux_UT4, 6 rocks of the published FR-FaceClassic-v04).  A meshless host that a Recon_* proxy
# (relocate_maplocal.py: the dropped map-local mesh rebuilt as a separate actor at the host's transform; FR-FudgeFactory's 17 conveyor belts) stands on is covered, not counted.
try:
    cov = [(a.get_actor_location()) for a in acts if a.get_actor_label().startswith("Recon_")]
    nomesh, covered, nsma, authentic = [], 0, 0, 0
    # actors whose SOURCE component has no StaticMesh either (the author's mesh asset was deleted: FR-Fort5 SandPDO*, FR-Oudegracht, FR-Platforms; the level is invisible and has no body there too) are authentic, not a loss
    src_null = set()
    try:
        import json as _j
        _dump = _j.load(open(os.environ["MAPPORT_JSON"], encoding="utf-8"))
        _cm = {}
        for _e in _dump:
            if _e.get("Type") == "StaticMeshComponent": _cm.setdefault(_e.get("Outer"), _e)
        for _e in _dump:
            if _e.get("Type") == "StaticMeshActor":
                _c = _cm.get(_e.get("Name"))
                if _c is not None and not (_c.get("Properties") or {}).get("StaticMesh"): src_null.add(_e.get("Name"))
    except Exception:
        pass
    for a in acts:
        if not isinstance(a, unreal.StaticMeshActor): continue
        nsma += 1
        try:
            c = a.static_mesh_component
            if c is None or prop(c, "static_mesh") is not None: continue
        except Exception:
            continue
        loc = a.get_actor_location()
        if any(abs(p.x - loc.x) < 8 and abs(p.y - loc.y) < 8 and abs(p.z - loc.z) < 20 for p in cov):
            covered += 1; continue
        if a.get_name() in src_null or a.get_actor_label() in src_null:
            authentic += 1; continue
        nomesh.append(a.get_actor_label())
    if nomesh:
        m("NOMESH-CHECK FAIL %d of %d StaticMeshActors have no mesh (invisible): %s%s (covered by a Recon_ proxy: %d, no mesh in the source either: %d)" % (len(nomesh), nsma, " ".join(nomesh[:8]), " ..." if len(nomesh) > 8 else "", covered, authentic))
    else:
        m("NOMESH-CHECK OK %d StaticMeshActors, none without a mesh (covered by a Recon_ proxy: %d, no mesh in the source either: %d)" % (nsma, covered, authentic))
except Exception as _nx:
    m("NOMESH-CHECK NA %r" % (_nx,))
m("done")
