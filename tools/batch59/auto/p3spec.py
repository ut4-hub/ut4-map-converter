#!/usr/bin/env python3
"""p3spec.py - drop line and walk spec of a map, made from what the build already wrote (pure Python, no Unreal, read-only on the build outputs).

  p3spec.py drop <Map> [--write]   the dropq.list line   <Map>|<epoch>|x y z|x y z|x y z   (the three lowest standing points)
  p3spec.py walk <Map> [--write]   the walk/volume spec  (JSON list of warm / drop / walk steps, the format volrisk/mk.py reads)
  p3spec.py both <Map> [--write]
  p3spec.py lint <Map>             the steps of the EXISTING spec (hand-made or made) whose pawn starts inside a team-safe / hazard volume of the source map: the other team's pawn
                                   dies there in 4 frames (-875), the step tests nothing (FR-Chopse, FR-Diesel).  Exit 1 and one line per step; the spec is not changed.

Directories (env or option): P3S_WORK  build outputs  <Map>_floorcheck.tsv, <Map>_cqa.txt, <Map>_killz.txt   (default <base>/work-mapport)
                             P3S_SRC   mapsrc output  <Map>/mapsrc/map.json, <Map>/bundle/level/nav.json.gz, bsp.json.gz   (default <base>/mapsrc-out)
                             P3S_DROPLIST  dropq.list, P3S_SPECS  directory of <Map>.json    (defaults <base>/verify59-n3/floor3/dropq.list, <base>/verify59-n3/volrisk/specs)
  <base> = P3S_BASE (p3cmds.sh pipes this file over ssh to the batch host: python3 - <args>, so nothing needs installing there).
--write appends the line / writes the spec ONLY when none exists (a hand-made one always wins), under a lock; stdout is the line / the JSON either way.

Exit: 0 made (or one exists already), 78 nothing derivable (the last line says why), 2 usage.

Drop points (the old rule, kept): the three lowest author path nodes (JumpStart / JumpEnd of the nav output, floor = Z - 10), pawn centre at floor + 112, so a point at
the floor's own z never puts the pawn into the floor.  A node is NOT a drop point when
  - the build found no pawn floor at it (cqa NODE-FAIL: the pawn would fall by the build's fault, that is a finding, not a place to stand),
  - its floor is not above the map's kill height,
  - it lies inside a volume that hurts or kills or is water (UTPainVolume, PainCausingVolume, KillZVolume, UTWaterVolume, physics volumes with damage or water),
    or inside any team-safe volume (bIsTeamSafeVolume: the other team's pawn dies there by design, -875 health in 4 frames).
Volumes are axis-aligned boxes of their hulls (rotated hulls are boxed wider: that only drops candidates).
Without nav nodes the lowest swept nav samples of <Map>_floorcheck.tsv stand in.

Walk spec: warm = the first PlayerStart of the map (as the hand-made specs do); then
  drop  findings of the build: floor check rows that are not OK (tsv), NODE-FAIL nodes of the collision QA (label n<id>)   - pawn is put there and watched
  drop  "plug <BlockingVolume>": every place where the floor check found a BlockingVolume as the pawn's floor (tsv): stands on the volume's body or falls
  walk  toward a thin BlockingVolume at a drop-off ("rail"), start 350 uu before its face on BSP floor, 90 steps (the volume must hold the pawn)
Steps in hazard / team-safe volumes are left out.  The command list of mk.py is limited to 14000 characters: steps are added by priority until it is full.
"""
import collections, fcntl, gzip, json, math, os, re, shutil, sys, tarfile, time

DROP_LIFT = 112          # pawn centre above the node floor (the hand-made lines: floor + 112)
NODE_LIFT = 10           # a path node position lies this far above its floor (killz_rule.NODE_LIFT)
PLUG_LIFT = 110
START_HALF = 92          # a PlayerStart lies this far above its floor
MIN_SEP = 300            # two drop points of one line are at least this far apart (xy)
CMD_LIMIT = 13800        # mk.py refuses 14000
MAX_WALKS = 2
MAX_FINDING_DROPS = 8
MAX_PLUGS = 8

HAZARD_CLASSES = ("UTPainVolume", "PainCausingVolume", "KillZVolume", "UTWaterVolume", "UTLavaVolume", "LavaVolume", "WaterVolume", "UTBoxWaterVolume")
PHYS_CLASSES = ("UTCustomPhysicsVolume", "PhysicsVolume")


def base_dir():
    """<base> = P3S_BASE; else the directory above work-mapport/ when this file is installed in work-mapport/auto.  Run from stdin (p3cmds.sh pipes it
    over ssh to the batch host) there is no __file__: P3S_BASE is then required."""
    if os.environ.get("P3S_BASE"):
        return os.environ["P3S_BASE"]
    try:
        d = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if os.path.basename(d) == "work-mapport":
            return os.path.dirname(d)
    except NameError:
        pass
    raise SystemExit("P3S_BASE is not set (the base directory that holds work-mapport/ and mapsrc-out/)")


def paths(a=None):
    b = base_dir(); a = a or {}
    return {"work": a.get("work") or os.environ.get("P3S_WORK") or os.path.join(b, "work-mapport"),
            "src": a.get("src") or os.environ.get("P3S_SRC") or os.path.join(b, "mapsrc-out"),
            "droplist": a.get("droplist") or os.environ.get("P3S_DROPLIST") or os.path.join(b, "verify59-n3", "floor3", "dropq.list"),
            "specs": a.get("specs") or os.environ.get("P3S_SPECS") or os.path.join(b, "verify59-n3", "volrisk", "specs")}


# ---------------------------------------------------------------- readers
def _jload(p):
    try:
        if p.endswith(".gz"):
            return json.load(gzip.open(p, "rt"))
        return json.load(open(p))
    except (OSError, ValueError):
        return None


def floor_table(work, M):
    """rows of the floor check table of the build whose result (_floorcheck.txt) lies beside it; a table more than 10 minutes older than that result belongs to an earlier
    build (the copy back left the tables out: 2026-12-26 Process, citadel, RiverCity had a new result beside yesterday's table) and counts as missing"""
    t, x = os.path.join(work, M + "_floorcheck.tsv"), os.path.join(work, M + "_floorcheck.txt")
    try:
        if os.path.getmtime(t) < os.path.getmtime(x) - 600: return []
    except OSError: pass
    return read_tsv(t)


def read_tsv(p):
    try:
        L = open(p, errors="replace").read().split("\n")
    except OSError:
        return []
    if not L or not L[0].startswith("kind\t"):
        return []
    h = L[0].split("\t"); out = []
    for l in L[1:]:
        f = l.split("\t")
        if len(f) >= 8:
            r = dict(zip(h, f + [""] * (len(h) - len(f))))
            try:
                r["x"], r["y"], r["z_pawn_centre"], r["drop"] = float(r["x"]), float(r["y"]), float(r["z_pawn_centre"]), float(r["drop"] or 0)
                r["floor_z"] = float(r["floor_z"]) if r.get("floor_z") not in (None, "") else None
            except ValueError:
                continue
            out.append(r)
    return out


def unpack_bundle(srcdir, M):
    """bundle/ of a map's source from its <Map>.mapsrc-bundle.tar.gz when only the archive is there (most CTF sources: the checks then found no BSP and no path nodes)"""
    d = os.path.join(srcdir, M); b = os.path.join(d, "bundle"); t = os.path.join(d, M + ".mapsrc-bundle.tar.gz")
    if os.path.isdir(b) or not os.path.isfile(t): return
    tmp = b + ".tmp-%d" % os.getpid()
    try:
        with tarfile.open(t) as tf: tf.extractall(tmp, filter="data")
        os.rename(tmp, b)
    except (OSError, tarfile.TarError, TypeError):
        shutil.rmtree(tmp, ignore_errors=True)


def path_nodes(srcdir, M):
    """[(x, y, floor z, name)] of the distinct JumpStart / JumpEnd points of the nav output; name = n<path node number>."""
    unpack_bundle(srcdir, M)
    j = _jload(os.path.join(srcdir, M, "bundle", "level", "nav.json.gz"))
    out = {}
    if not j:
        return []
    for o in j.get("objects", []):
        for n in o.get("sub", []) or []:
            if not str(n.get("class", "")).endswith("UTPathNode"):
                continue
            m = re.search(r"UTPathNode_(\d+)", n.get("name", ""))
            nm = "n" + m.group(1) if m else n.get("name", "?")
            for s in n.get("sub", []) or []:
                p = s.get("props") or {}
                for k in ("JumpStart", "JumpEnd"):
                    v = p.get(k)
                    if isinstance(v, dict) and all(isinstance(v.get(c), (int, float)) and math.isfinite(v[c]) for c in "XYZ") and any(v[c] for c in "XYZ"):
                        key = (round(v["X"]), round(v["Y"]), round(v["Z"] - NODE_LIFT))
                        out.setdefault(key, nm)
    return sorted(((k[0], k[1], k[2], nm) for k, nm in out.items()), key=lambda t: t[2])          # stable: equal floors stay in node order


def node_fails(work, M):
    """{(x, y, raw z)} of the collision QA's NODE-FAIL lines (build found no pawn floor), with their names n<id>"""
    out = {}
    try:
        for l in open(os.path.join(work, M + "_cqa.txt"), errors="replace"):
            m = re.match(r"NODE-FAIL UTPathNode_(\d+)\.\w+ \((-?\d+),\s*(-?\d+),\s*(-?\d+)\)", l)
            if m:
                out[(int(m[2]), int(m[3]), int(m[4]))] = "n" + m[1]
    except OSError:
        pass
    return out


def kill_z(work, srcmap, M):
    """the map's kill height: the build's own value (killz.txt), else the source's"""
    try:
        for l in open(os.path.join(work, M + "_killz.txt"), errors="replace"):
            m = re.search(r"KILLZ-CHECK \w+ killz=(-?[\d.]+)", l)
            if m:
                return float(m[1])
    except OSError:
        pass
    for a in (srcmap or {}).get("actors", []):
        if str(a.get("class", "")).endswith("WorldSettings") and isinstance((a.get("props") or {}).get("KillZ"), (int, float)):
            return float(a["props"]["KillZ"])
    return None


def _rot_axes(p, y, r):
    sp, cp = math.sin(math.radians(p)), math.cos(math.radians(p)); sy, cy = math.sin(math.radians(y)), math.cos(math.radians(y)); sr, cr = math.sin(math.radians(r)), math.cos(math.radians(r))
    return ((cp * cy, cp * sy, sp), (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp), (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))


def actor_loc(a):
    for s in a.get("sub", []) or []:
        p = s.get("props") or {}
        if "RelativeLocation" in p:
            l = p["RelativeLocation"]; return (l.get("X", 0), l.get("Y", 0), l.get("Z", 0))
    return None


def actor_boxes(a):
    """world AABBs [x0,y0,z0,x1,y1,z1] of the hulls of a volume actor"""
    out = []
    for s in a.get("sub", []) or []:
        if not str(s.get("class", "")).endswith("BrushComponent"):
            continue
        p = s.get("props") or {}; L = p.get("RelativeLocation", {}); S = p.get("RelativeScale3D", {}); R = p.get("RelativeRotation", {})
        X, Y, Z = _rot_axes(R.get("Pitch", 0), R.get("Yaw", 0), R.get("Roll", 0)); sc = (S.get("X", 1), S.get("Y", 1), S.get("Z", 1)); l = (L.get("X", 0), L.get("Y", 0), L.get("Z", 0))
        for b in s.get("sub", []) or []:
            for ce in ((b.get("props") or {}).get("AggGeom") or {}).get("ConvexElems") or []:
                pts = []
                for v in ce.get("VertexData", []):
                    q = (v["X"] * sc[0], v["Y"] * sc[1], v["Z"] * sc[2]); pts.append(tuple(q[0] * X[i] + q[1] * Y[i] + q[2] * Z[i] + l[i] for i in range(3)))
                if pts:
                    out.append([min(q[i] for q in pts) for i in range(3)] + [max(q[i] for q in pts) for i in range(3)])
    return out


TEST_TEAM = 1          # the team of the client's test pawn (UTPlayerState Team -> TeamInfo TeamIndex 1)


def classify_volumes(srcmap):
    """({'hazard': [box], 'safe': [box], 'block': [(name, box)]}) from the source map's actors"""
    hz, safe, block, safe_enemy, safe_team = [], [], [], [], []
    for a in (srcmap or {}).get("actors", []):
        c = str(a.get("class", "")).split(".")[-1]; p = a.get("props") or {}
        if c in HAZARD_CLASSES or (c in PHYS_CLASSES and (p.get("bWaterVolume") or p.get("DamagePerSec"))) or (c == "UTGameVolume" and p.get("bWaterVolume")):
            hz += actor_boxes(a)
        elif c == "UTGameVolume" and p.get("bIsTeamSafeVolume"):
            safe += actor_boxes(a)
            safe_team += [(b, int(p.get("TeamIndex", 0) or 0)) for b in actor_boxes(a)]
            if int(p.get("TeamIndex", 0) or 0) != TEST_TEAM:
                safe_enemy += actor_boxes(a)       # the other team's safe volume: it kills the test pawn within 10 frames (health -875), which looks like a map fault
        elif c == "BlockingVolume":
            for b in actor_boxes(a):
                block.append((a.get("id") or a.get("name") or "BlockingVolume", b))
    return {"hazard": hz, "safe": safe, "safe_enemy": safe_enemy, "safe_team": safe_team, "block": block}


def in_boxes(x, y, z, boxes, pad=40, zlo=0, zhi=200):
    """the pawn standing at (x, y) with floor z: its capsule column [z+zlo, z+zhi] meets a box (xy widened by the capsule)"""
    for b in boxes:
        if b[0] - pad <= x <= b[3] + pad and b[1] - pad <= y <= b[4] + pad and b[2] <= z + zhi and b[5] >= z + zlo:
            return True
    return False


# ---------------------------------------------------------------- drop line
def candidates(M, P, vols, srcmap):
    """standing points [(x, y, floor z, name)] lowest first that may be drop points, and the notes"""
    notes = []
    nodes = path_nodes(P["src"], M)
    src = "path nodes"
    if not nodes:
        rows = [r for r in floor_table(P["work"], M) if r["kind"] == "NAV" and r["verdict"] == "OK" and r["floor_z"] is not None]
        nodes = sorted(((round(r["x"]), round(r["y"]), round(r["floor_z"]), "nav") for r in rows), key=lambda t: t[2])
        src = "floor check nav samples"
    if not nodes:
        # maps without either (many CTF maps: no path nodes in the dump, no floor table): the author's player starts are standing points (actor = capsule centre)
        nodes = sorted(((round(l[0]), round(l[1]), round(l[2]) - START_HALF, "start") for l in (actor_loc(x) for x in (srcmap or {}).get("actors", [])
                       if "PlayerStart" in str(x.get("class", "")).split(".")[-1]) if l), key=lambda t: t[2])
        src = "player starts"
    if not nodes:
        return [], ["no author path nodes, no floor check samples and no player start"], src
    bad = node_fails(P["work"], M)
    badxy = {(k[0], k[1], k[2] - NODE_LIFT) for k in bad}
    kz = kill_z(P["work"], srcmap, M)
    out = []; nf = nk = nh = 0
    for x, y, z, nm in nodes:
        if (x, y, z) in badxy:
            nf += 1; continue
        if kz is not None and z <= kz:
            nk += 1; continue
        if in_boxes(x, y, z, vols["hazard"] + vols["safe"]):
            nh += 1; continue
        out.append((x, y, z, nm))
    notes.append("%d %s; left out: %d without pawn floor, %d at or under the kill height %s, %d in hurting / water / team-safe volumes" % (len(nodes), src, nf, nk, kz, nh))
    return out, notes, src


def pick_low(cands, n=3):
    out = []
    for c in cands:                       # sorted by z
        if all(math.hypot(c[0] - o[0], c[1] - o[1]) >= MIN_SEP or abs(c[2] - o[2]) >= 200 for o in out):
            out.append(c)
        if len(out) == n:
            break
    return out


def drop_line(M, P, ctx=None):
    srcmap = _jload(os.path.join(P["src"], M, "mapsrc", "map.json"))
    vols = classify_volumes(srcmap)
    cands, notes, _ = candidates(M, P, vols, srcmap)
    low = pick_low(cands)
    if len(low) < 3:
        return None, notes + ["only %d usable low point(s)" % len(low)]
    return "%s|0|%s" % (M, "|".join("%d %d %d" % (x, y, z + DROP_LIFT) for x, y, z, _ in low)), notes


# ---------------------------------------------------------------- walk spec
def samp_len(f):
    return len("%d:BugIt,%d:getall UTCharacter Health,%d:getall UTCharacterMovement MovementMode" % (f, f + 1, f + 2)) + 1


def cmd_len(spec):
    """the length of mk.py's command string for a spec (same layout: 200 frames per step)"""
    n = len("1690:ke * SetWeaponHand HAND_Hidden") + samp_len(1700) + len(",1796:getall BrushComponent BrushBodySetup,1797:getall UTWorldSettings KillZ"); f = 1800
    team = TEST_TEAM
    for it in spec:
        p = " ".join(str(v) for v in it["p"])
        if it.get("team") is not None and it["team"] != team:
            n += len(",%d:ke * ChangeTeam %d" % (f, it["team"])); team = it["team"]; f += 250
        if it["t"] in ("warm", "drop"):
            n += len(",%d:BugItGo %s 0 0 0" % (f, p)) + 3 * samp_len(f + 4)
        else:
            n += len(",%d:BugItGo %s 0 %d 0" % (f, p, it["yaw"])) + samp_len(f + 25)
            n += sum(len(",%d:ke * AddMovementInput (%s) 1.0 true" % (f + 30 + k, it["vec"])) for k in range(it["n"]))
            e = f + 30 + it["n"]
            n += sum(samp_len(k) for k in range(f + 42, e + 60, 12)) + samp_len(e + 120)
        f += 200
    return n + len(",%d:getall BrushComponent BrushBodySetup" % (f + 20))      # the second volume list at the end (p3_mkwalk.py)


def first_start(srcmap, bad=(), avoid=()):
    """the warm point: a player start of the test pawn's own team (TeamNum 1) before any other, a UTTeamPlayerStart before a plain PlayerStart (a stray PlayerStart at the origin is
    common in author maps: FR-Spacecadet_01 has one over nothing), never one the floor check marked (bad = [(x, y)]) and never one inside the other team's safe volume (avoid = boxes:
    the pawn dies there within 10 frames, FR-Lifted01 UTGameVolume14_5, FR-FudgeFactory UTGameVolume2_4); the actor order decides among equals"""
    c = []
    for i, a in enumerate((srcmap or {}).get("actors", [])):
        cl = str(a.get("class", "")).split(".")[-1]
        if "PlayerStart" in cl:
            l = actor_loc(a)
            if not l or any(abs(l[0] - x) < 2 and abs(l[1] - y) < 2 for x, y in bad): continue
            team = int((a.get("props") or {}).get("TeamNum", 0) or 0)
            enemy = in_boxes(l[0], l[1], l[2] - 100, avoid, pad=0, zlo=-300, zhi=300) if avoid else False
            c.append((1 if enemy else 0, 0 if team == TEST_TEAM else 1, 0 if cl.startswith("UTTeam") else 1, i, [round(l[0]), round(l[1]), round(l[2])]))
    return min(c)[-1] if c else None


def tag_teams(spec, vols):
    """a step whose pawn starts inside a team-safe volume of team T needs a pawn of team T there (the game kills the other team's pawn within 10 frames: FR-Ceres, red start room).
    The step gets "team": T; p3_mkwalk.py sends ChangeTeam before it and keeps the pawn on that team until a step names another one.  Returns a new list."""
    out = []
    for it in spec:
        it = dict(it)
        if it.get("p"):
            x, y, z = it["p"]
            for b, t in vols.get("safe_team", []):
                if in_boxes(x, y, z - 100, [b], pad=40, zlo=-300, zhi=300):
                    it["team"] = t; break
        out.append(it)
    cur = TEST_TEAM; keep = False             # "team" is kept from the first step that leaves the test team on (and then on every tagged step, to switch back)
    for it in out:
        if it.get("team") is not None:
            if it["team"] != cur: keep = True; cur = it["team"]
            if not keep: del it["team"]
    return out


def warm_is_stale(spec, srcmap):
    """True when a spec's warm-up point is a start the test pawn (team TEST_TEAM) dies at: inside the other team's safe volume, or a start of the other team while the map has starts of the test team
    (made by an older generator: FR-Ceres wrote (4750,18449,-208), a red start with no TeamNum = team 0, on 2026-12-25).  Hand-made points elsewhere are left alone."""
    w = next((it for it in spec if it.get("t") == "warm" and it.get("p")), None)
    if not w or not srcmap: return False
    vols = classify_volumes(srcmap); x, y, z = w["p"]
    if in_boxes(x, y, z - 100, vols["safe_enemy"], pad=0, zlo=-300, zhi=300): return True
    own = other = False
    for a in srcmap.get("actors", []):
        if "PlayerStart" in str(a.get("class", "")):
            l = actor_loc(a)
            if not l: continue
            team = int((a.get("props") or {}).get("TeamNum", 0) or 0)
            if abs(l[0] - x) < 2 and abs(l[1] - y) < 2 and team != TEST_TEAM: other = True
            if team == TEST_TEAM: own = True
    return other and own


def bsp_floor_grid(src, M):
    """upward BSP faces as a grid for floor lookups (volrisk an2.Grid); {} without BSP"""
    j = _jload(os.path.join(src, M, "bundle", "level", "bsp.json.gz"))
    polys = []
    for o in (j or {}).get("objects", []):
        d = o.get("data") or {}
        if not str(o.get("class", "")).endswith("Model") or not d.get("Nodes"):
            continue
        V = d["VertexBuffer"]["Vertices"]
        for n in d["Nodes"]:
            nv, iv = n["NumVertices"], n["iVertexIndex"]
            if nv < 3 or iv < 0 or iv + nv > len(V):
                continue
            pl = n["Plane"]
            if pl["Z"] < 0.5:
                continue
            polys.append((pl["X"], pl["Y"], pl["Z"], pl["W"], [(V[iv + k]["Position"]["X"], V[iv + k]["Position"]["Y"]) for k in range(nv)]))
    g = collections.defaultdict(list); C = 256
    for p in polys:
        xs = [q[0] for q in p[4]]; ys = [q[1] for q in p[4]]
        for cx in range(int(min(xs) // C), int(max(xs) // C) + 1):
            for cy in range(int(min(ys) // C), int(max(ys) // C) + 1):
                g[(cx, cy)].append(p)
    return g


def floors_at(g, x, y, zmin, zmax):
    out = []
    for nx, ny, nz, w, pts in g.get((int(x // 256), int(y // 256)), []):
        inside = False; n = len(pts); j = n - 1
        for i in range(n):
            xi, yi = pts[i]; xj, yj = pts[j]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
                inside = not inside
            j = i
        if inside:
            z = (w - nx * x - ny * y) / nz
            if zmin <= z <= zmax:
                out.append(z)
    return max(out) if out else None


def rails(M, P, vols):
    """thin BlockingVolumes with BSP floor in front of them and a drop-off behind: [(depth, step)] deepest first"""
    g = bsp_floor_grid(P["src"], M)
    if not g:
        return []
    out = []
    for name, b in vols["block"]:
        x0, y0, z0, x1, y1, z1 = b; dx, dy = x1 - x0, y1 - y0
        if min(dx, dy) > 250 or max(dx, dy) < 150 or z1 - z0 < 60:
            continue
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if dx <= dy:
            axes = [("X", 1, 0), ("X", -1, 0)]
        else:
            axes = [("Y", 0, 1), ("Y", 0, -1)]
        for nm, sx, sy in axes:
            face = (x0 if sx > 0 else x1) if sx else (y0 if sy > 0 else y1)
            sp = (face - sx * 350, cy) if sx else (cx, face - sy * 350)
            span = abs(dx) if sx else abs(dy)
            ep = (face + sx * (span + 250), cy) if sx else (cx, face + sy * (span + 250))
            f0 = floors_at(g, sp[0], sp[1], z0 - 400, z1)
            if f0 is None:
                continue
            path = [floors_at(g, sp[0] + sx * t, sp[1] + sy * t, f0 - 60, f0 + 60) for t in range(0, 350, 50)]
            if any(p is None for p in path):
                continue
            beyond = floors_at(g, ep[0], ep[1], f0 - 6000, f0 + 300)
            depth = 6000 if beyond is None else f0 - beyond
            if depth < 300:
                continue
            sign = 1 if (sx + sy) > 0 else -1
            yaw = (0 if sx > 0 else 180) if sx else (90 if sy > 0 else 270)
            out.append((depth, {"t": "walk", "p": [round(sp[0]), round(sp[1]), round(f0 + 110)], "yaw": yaw, "vec": "%s=%s" % (nm, "1.0" if sign > 0 else "-1.0"), "n": 90, "l": "%s %s%s" % (name, "+" if sign > 0 else "-", nm)}))
    out.sort(key=lambda t: -t[0])
    return out


def _spread(items, key, minsep=300):
    out = []
    for it in items:
        k = key(it)
        if all(math.hypot(k[0] - key(o)[0], k[1] - key(o)[1]) >= minsep or abs(k[2] - key(o)[2]) >= 200 for o in out):
            out.append(it)
    return out


def walk_spec(M, P):
    srcmap = _jload(os.path.join(P["src"], M, "mapsrc", "map.json"))
    vols = classify_volumes(srcmap)
    tsv = floor_table(P["work"], M)
    start = first_start(srcmap, [(r["x"], r["y"]) for r in tsv if r["kind"] == "START" and r["verdict"] != "OK"], vols["safe_enemy"])
    notes = []
    if srcmap and not start:
        # every start is marked by the floor check (FR-RuinCombat_FlagRun_Demo: "nothing above KillZ" for all 11 starts, the floor is in a merged sublevel the check cannot see,
        # while the client drop stands at z 14063): warm at the first start anyway, the client run decides
        start = first_start(srcmap, (), vols["safe_enemy"])
        if start: notes.append("every PlayerStart is marked by the floor check; warm at the first one anyway (the client run decides)")
    if not srcmap or not start:
        return None, ["no source map.json or no PlayerStart"]
    bad = vols["hazard"] + vols["safe"]
    kz = kill_z(P["work"], srcmap, M)
    ok = lambda x, y, z: not in_boxes(x, y, z - PLUG_LIFT, bad) and (kz is None or z - PLUG_LIFT > kz)
    steps = []                         # (priority, step)
    # 1. findings: floor check rows that are not OK
    fnd = [r for r in tsv if r["verdict"] != "OK" and "(info)" not in r["verdict"]]       # (info) rows are the checker's own "not a finding"

    for r in _spread(fnd, lambda r: (r["x"], r["y"], r["z_pawn_centre"]), 150)[:MAX_FINDING_DROPS]:
        z = round(r["z_pawn_centre"])
        if ok(r["x"], r["y"], z):
            steps.append({"t": "drop", "p": [round(r["x"]), round(r["y"]), z], "l": ("%s %s" % (r["verdict"], r["label"]))[:40]})
    # 2. NODE-FAIL nodes of the collision QA (author path nodes the build found no floor at), lowest first
    nf = sorted(node_fails(P["work"], M).items(), key=lambda kv: kv[0][2])
    nfd = [((x, y, z - NODE_LIFT), nm) for (x, y, z), nm in nf]
    got = 0
    for (x, y, fz), nm in _spread(nfd, lambda t: t[0], 300):
        if got >= MAX_FINDING_DROPS - len(steps) + 0 and got >= 4:
            break
        z = fz + DROP_LIFT
        if ok(x, y, z):
            steps.append({"t": "drop", "p": [x, y, z], "l": nm}); got += 1
    # 3. plugs: BlockingVolume as the pawn's floor
    seen = set(); plugs = []
    for r in tsv:
        if r.get("hit_class") == "BlockingVolume" and r["verdict"] == "OK" and r["floor_z"] is not None and r["hit_actor"] not in seen:
            seen.add(r["hit_actor"]); plugs.append(r)
    plugs.sort(key=lambda r: (r["kind"] != "NAV", r["floor_z"]))
    for r in plugs[:MAX_PLUGS]:
        z = round(r["floor_z"] + PLUG_LIFT)
        if ok(r["x"], r["y"], z):
            steps.append({"t": "drop", "p": [round(r["x"]), round(r["y"]), z], "l": "plug " + r["hit_actor"]})
    # 4. rails
    walks = [s for _, s in rails(M, P, vols)[:MAX_WALKS] if ok(s["p"][0], s["p"][1], s["p"][2])]
    spec = tag_teams([{"t": "warm", "p": start}], vols)
    # walks first (they decide the budget), then drops in the order above
    for s in walks + steps:
        trial = tag_teams(spec + [s], vols)
        if cmd_len(trial) <= CMD_LIMIT:
            spec = trial
    if len(spec) == 1 and not tsv:
        # without the table nothing is known about the floors: never "nothing to test" (FR-Mall 2026-12-26 was released on that line, its table held 6 findings)
        return None, ["no point list yet: the floor check table %s_floorcheck.tsv is missing here or older than the floor check result, fetch it from the building host (tsv absent)" % M]
    if len(spec) == 1:
        return None, ["nothing to test: %d floor check findings, %d NODE-FAIL nodes, %d floor-check BlockingVolume floors, %d rails (tsv %s)" % (len(fnd), len(nf), len(plugs), len(walks), "present" if tsv else "absent")]
    notes.append("%d findings, %d NODE-FAIL, %d plugs, %d rails -> %d steps, %d command characters" % (len(fnd), len(nf), len(plugs), len(walks), len(spec) - 1, cmd_len(spec)))
    return spec, notes


# ---------------------------------------------------------------- write (under a lock; never over a hand-made one)
def write_line(P, M, line):
    d = P["droplist"]; os.makedirs(os.path.dirname(d), exist_ok=True)
    with open(d, "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX); f.seek(0)
        if any(l.startswith(M + "|") for l in f.read().split("\n")):
            return False
        f.seek(0, 2); f.write(line + "\n"); f.flush()
    return True


def write_spec(P, M, spec):
    os.makedirs(P["specs"], exist_ok=True); p = os.path.join(P["specs"], M + ".json")
    fd = None
    try:
        fd = os.open(p + ".new", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return False
    try:
        if os.path.exists(p):
            return False
        os.write(fd, json.dumps(spec).encode()); os.close(fd); fd = None
        os.link(p + ".new", p)            # link fails when a spec appeared meanwhile
        return True
    except FileExistsError:
        return False
    finally:
        if fd is not None:
            os.close(fd)
        try:
            os.unlink(p + ".new")
        except OSError:
            pass


def lint_spec(spec, vols):
    """[(index, step, 'team-safe' | 'hazard')] of the drop / walk steps (not the warm-up, it is judged by nobody) whose pawn centre starts inside such a volume"""
    out = []
    for i, st in enumerate(spec):
        if st.get("t") == "warm":
            continue
        x, y, z = st["p"]
        for kind in ("safe", "hazard"):
            if in_boxes(x, y, z - PLUG_LIFT, vols[kind]):
                out.append((i, st, "team-safe" if kind == "safe" else "hazard")); break
    return out


def main(argv):
    a = [x for x in argv[1:] if not x.startswith("--")]; w = "--write" in argv
    if len(a) == 2 and a[0] == "lint":
        P = paths(); M = a[1]
        try:
            spec = json.load(open(os.path.join(P["specs"], M + ".json")))
        except (OSError, ValueError) as ex:
            print("no readable spec: %s" % ex); return 78
        vols = classify_volumes(_jload(os.path.join(P["src"], M, "mapsrc", "map.json")))
        bad = lint_spec(spec, vols)
        for i, st, k in bad:
            print("step %d %s %s from %s starts inside a %s volume: the other team's pawn dies there in 4 frames; move or drop the step" % (i, st["t"], st.get("l", ""), st["p"], k))
        return 1 if bad else 0
    if len(a) == 2 and a[0] == "stale":          # stale M [--write]: an existing spec whose warm-up point is a start of the other team: set aside (--write), the walk spec is made again
        P = paths(); M = a[1]; sp = os.path.join(P["specs"], M + ".json")
        try:
            spec = json.load(open(sp))
        except (OSError, ValueError):
            print("no spec"); return 0
        if not warm_is_stale(spec, _jload(os.path.join(P["src"], M, "mapsrc", "map.json"))):
            print("spec ok"); return 0
        print("stale: the warm-up point %s is a start the blue test pawn dies at (other team's safe volume or a red start)" % (next(it["p"] for it in spec if it.get("t") == "warm"),))
        if w:
            os.replace(sp, sp + ".stale-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())); print("set aside")
        return 0
    if len(a) != 2 or a[0] not in ("drop", "walk", "both"):
        print(__doc__.split("\n")[0]); return 2
    kind, M = a; P = paths(); rc = 0; why = []
    if kind in ("drop", "both"):
        have = None
        try:
            have = next((l.strip() for l in open(P["droplist"]) if l.startswith(M + "|")), None)
        except OSError:
            pass
        if have:
            print(have); sys.stderr.write("drop: a line exists already (hand-made or earlier)\n")
        else:
            line, notes = drop_line(M, P)
            sys.stderr.write("drop: " + "; ".join(notes) + "\n")
            if line:
                print(line)
                if w:
                    sys.stderr.write("drop: %s\n" % ("written" if write_line(P, M, line) else "a line appeared meanwhile, not written"))
            else:
                rc = 78; why.append("no drop line: " + notes[-1])
    if kind in ("walk", "both"):
        sp = os.path.join(P["specs"], M + ".json")
        if os.path.exists(sp):
            print(open(sp).read()); sys.stderr.write("walk: a spec exists already\n")
        else:
            spec, notes = walk_spec(M, P)
            sys.stderr.write("walk: " + "; ".join(notes) + "\n")
            if spec:
                print(json.dumps(spec))
                if w:
                    sys.stderr.write("walk: %s\n" % ("written" if write_spec(P, M, spec) else "a spec appeared meanwhile, not written"))
            else:
                rc = 78; why.append("no walk spec: " + notes[-1])
    if why:
        print("; ".join(why))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
