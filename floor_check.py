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
Verdict per point (drop = pawn centre at the point - pawn centre where the sweep lands):
  OK    lands, drop <= SAFE.  SAFE = MaxSafeFallSpeed^2 / (2 g) = 2400^2 / (2 * 2154) = 1337 uu: UTCharacter takes
        fall damage only above 2400 uu/s (UTCharacter.cpp TakeFallingDamage), DefaultGravityZ -2154.
  DEEP  lands, drop > SAFE (the pawn arrives hurt: nobody authors a start or a walkable point that high)
  FALL  nothing above KillZ, or the pawn passes / lands in a KillZVolume or a pain volume with >= 100 damage/s
  HOLE  (NAV only, reported, does not fail) the nav surface has no pawn floor within 120 uu but the pawn lands safely
        lower down: a walkable surface without simple collision over other ground
Status (MAPPORT_STATUS), last verdict line:
  FLOOR-CHECK OK points=N (start=a obj=b pickup=c nav=d) hole=h ...
  FLOOR-CHECK FAIL fall=a deep=b of N: KIND:label(x,y,z) ... (first 8)      -> holds the map (buildwarn_lines.sh)
  FLOOR-CHECK NA <why>                                                        (no map, no points)
Every point goes to MAPPORT_FLOOR_TSV (default <status dir>/<Map>_floorcheck.tsv).
env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_FLOOR_TSV, MAPPORT_FLOOR_POINTS="label:x,y,z;..." (extra points, kind
EXTRA, z = pawn centre), MAPPORT_FLOOR_NAV=0 (no nav sampling), MAPPORT_FLOOR_STEP (grid, default 200),
MAPPORT_FLOOR_NAVMAX (default 4000 swept nav points), MAPPORT_FLOOR_PICKUP_FAIL=0 (pickups reported, not failing).
"""
import unreal, os, time
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/floor_check_status.txt")
MAP = PKG.rsplit("/", 1)[-1]
TSV = os.environ.get("MAPPORT_FLOOR_TSV") or os.path.join(os.path.dirname(SF), MAP + "_floorcheck.tsv")
R, HH = 40.0, 108.0                      # UTCharacter.cpp: InitCapsuleSize(40, 108)
MAX_SAFE_SPEED, GRAVITY = 2400.0, 2154.0  # UTCharacter.cpp MaxSafeFallSpeed; DefaultEngine.ini DefaultGravityZ
HOLE_DZ = 120.0
STEP = float(os.environ.get("MAPPORT_FLOOR_STEP", "200"))
NAVMAX = int(os.environ.get("MAPPORT_FLOOR_NAVMAX", "4000"))
DO_NAV = os.environ.get("MAPPORT_FLOOR_NAV", "1") != "0"
PICKUP_FAIL = os.environ.get("MAPPORT_FLOOR_PICKUP_FAIL", "1") != "0"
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
acts = ue.actors().get_all_level_actors()
ws = world.get_world_settings()
killz = prop(ws, "kill_z", -1.0e6)
g = GRAVITY
if prop(ws, "global_gravity_set", False):
    gz = abs(prop(ws, "global_gravity_z", 0.0) or 0.0)
    if gz > 1.0: g = gz
SAFE = MAX_SAFE_SPEED * MAX_SAFE_SPEED / (2.0 * g)

# ---- probe points and lethal volumes ---------------------------------------------------------------------------
PICK = ("Pickup", "WeaponBase", "ArmorBase", "PowerupBase", "Health_", "SupplyChest", "JumpPad", "RallyPoint", "WeaponLocker")
pts, lethal, navvols = [], [], []   # pts: [kind, label, x, y, zc (pawn centre), actor]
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
    dps = None
    if "KillZVolume" in cn: dps = 1.0e9
    elif "Volume" in cn and prop(a, "pain_causing", False): dps = float(prop(a, "damage_per_sec", 0.0) or 0.0)
    if dps is not None and dps >= 100.0:
        o, e = a.get_actor_bounds(False)
        lethal.append((a.get_actor_label(), o.x - e.x, o.x + e.x, o.y - e.y, o.y + e.y, o.z - e.z, o.z + e.z))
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
    lo[2] = max(lo[2], killz)
    step, zstep = STEP, 200.0
    while ((hi[0] - lo[0]) / step + 1) * ((hi[1] - lo[1]) / step + 1) * ((hi[2] - lo[2]) / zstep + 1) > 600000: step *= 1.25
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
def killed(x, y, ztop, zbot):
    for lab, x0, x1, y0, y1, z0, z1 in lethal:
        if x0 <= x <= x1 and y0 <= y <= y1 and zbot <= z1 and ztop >= z0 and not (z0 <= ztop <= z1): return lab
    return None

rows, cnt, bad = [], {}, []
for kind, lab, x, y, zc, actor in pts:
    ign = [actor] if actor is not None else []
    note = ""; t = None; z0 = zc
    if zc <= killz:
        verdict, drop, fz = "FALL", "", ""; note = "point below KillZ %.0f" % killz
    else:
        for lift in (0.0, 60.0, 150.0):
            z0 = zc + lift; t = sweep(x, y, z0, killz, ign)
            if not (t and t[1]): break     # t[1] = initial overlap (the capsule starts inside something)
        if t and t[1]:
            verdict, drop, fz = "OK", 0.0, zc - HH; note = "embedded (capsule starts in geometry up to +150)"
        elif not t:
            verdict, drop, fz = "FALL", "", ""; note = "nothing above KillZ %.0f" % killz
        else:
            land = t[4].z; drop = max(0.0, zc - land); fz = t[5].z
            k = killed(x, y, zc, land)
            if k: verdict = "FALL"; note = "lethal volume %s" % k
            elif drop > SAFE: verdict = "DEEP"
            elif kind == "NAV" and drop > HOLE_DZ: verdict = "HOLE"
            else: verdict = "OK"
            if z0 != zc: note = "swept from +%.0f" % (z0 - zc)
    al = cl = mesh = coll = lc = ls = ""
    if t and not t[1]: al, cl, mesh, coll = what(t)
    if verdict != "OK":
        lc = line(x, y, zc, killz - 10.0, True, ign); ls = line(x, y, zc, killz - 10.0, False, ign)
    cnt[(kind, verdict)] = cnt.get((kind, verdict), 0) + 1
    fails = verdict in ("FALL", "DEEP") and (kind != "PICKUP" or PICKUP_FAIL)
    if fails: bad.append("%s:%s(%.0f,%.0f,%.0f)%s" % (kind, lab, x, y, zc, "" if verdict == "FALL" else "deep%.0f" % drop))
    rows.append((kind, lab, "%.0f" % x, "%.0f" % y, "%.0f" % zc, verdict + ("" if fails or verdict in ("OK", "HOLE") else "(info)"),
                 ("%.0f" % drop) if drop != "" else "", ("%.0f" % fz) if fz != "" else "", al, cl, mesh, coll, lc, ls, note))
with open(TSV, "w") as f:
    f.write("kind\tlabel\tx\ty\tz_pawn_centre\tverdict\tdrop\tfloor_z\thit_actor\thit_class\thit_mesh\thit_collision\tline_complex_z\tline_simple_z\tnote\n")
    for r in rows: f.write("\t".join(str(v) for v in r) + "\n")

def n(kind=None, verdict=None):
    return sum(v for (k, vd), v in cnt.items() if (kind is None or k == kind) and (verdict is None or vd == verdict))
kinds = " ".join("%s=%d" % (k.lower(), n(k)) for k in ("START", "OBJ", "PICKUP", "NAV", "EXTRA") if n(k))
tail = "(%s) hole=%d nav: %s safe_drop=%.0f killz=%.0f %.0fs" % (kinds, n(None, "HOLE"), navinfo, SAFE, killz, time.time() - T0)
if not pts:
    m("FLOOR-CHECK NA no probe points " + tail)
elif bad:
    per = " ".join("%s:%d" % (k.lower(), n(k, "FALL") + n(k, "DEEP")) for k in ("START", "OBJ", "PICKUP", "NAV", "EXTRA") if n(k, "FALL") + n(k, "DEEP"))
    m("FLOOR-CHECK FAIL fall=%d deep=%d of %d [%s]: %s%s %s" % (n(None, "FALL"), n(None, "DEEP"), len(pts), per, " ".join(bad[:8]), " ..." if len(bad) > 8 else "", tail))
else:
    m("FLOOR-CHECK OK points=%d %s" % (len(pts), tail))
m("done")
