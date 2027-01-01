#!/usr/bin/env python3
"""cc_check.py --map NAME --pak X.pak|DIR [--sha12 PREFIX] [--append collision_ok.tsv] [-v]   READ-ONLY, no second cook.

Per StaticMesh package of the pak under RecoveredMaps (BSP meshes, CollFix, all others):
  body   = triangles of the cooked Chaos triangle mesh in the BodySetup (what the player collides with)
  render = triangles of the collision-enabled sections (bEnableCollision) of the same package's cooked StaticMesh export (LOD0, proven by an index buffer of that size); sections with collision switched off are the mesh's own setting and not counted
  nav    = triangles in the cooked NavCollision (what the navmesh build sees)
Player collision verdict (1), per mesh:
  ok       every render triangle of the cooked StaticMesh (same package) has the same three positions in the body mesh, or is a sliver under 1 uu2 or a hairline under 0.01 uu wide (the cook drops those: 8 of 507 in LavaGiant BSP_4)
  MISSING  at least one render triangle >= 1 uu2 has no counterpart in the body, or (an empty body is NOCOLL)
  NOCOLL   empty body stub (67 bytes): the mesh has no collision in this pak (also in a cook with the bad cache records hidden: LavaGiant volcano_base, volcanoback); listed, not counted as missing
  (a body of convex hulls only is ok when every render triangle lies on one of its cooked hulls)
  notjudged  body, render count or package not readable: never counted as ok
Nav verdict (2), per mesh: ok when nav triangles == body triangles; EMPTY when body > 0 and nav = 0; REDUCED when 0 < nav < body.
Exit 0 = player collision complete and nothing not judged; 1 = MISSING or not judged; 2 = tool error.  With --guard: 0 pass, 1 FAIL (player collision missing, or nav EMPTY/REDUCED), 3 TROUBLE (not judged), 2 tool error."""
import argparse, datetime, hashlib, math, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cooked_coll as cc, cc_compare as C

AREA_MIN = 1.0    # uu2: a render triangle with no counterpart in the body is a lost one only when it is at least this big (the cook drops slivers)

WIDTH_MIN = 0.01  # uu: nor when it is a hairline (area / longest edge): the cook welds its corners away, however long it is
                  # (FR-RicSim_Bathroom BSP_8: 1.1 uu2 over 30760 uu, 0.00007 uu wide)

def width(tri):
    """the height of a triangle over its longest edge"""
    a, b, c = tri
    u = [b[i] - a[i] for i in range(3)]; v = [c[i] - a[i] for i in range(3)]
    cr = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    e = max(math.dist(a, b), math.dist(b, c), math.dist(a, c))
    return math.sqrt(sum(x * x for x in cr)) / e if e else 0.0

def judge(s, name=""):
    """-> (player verdict, nav verdict, body, render, nav)"""
    if s["status"] == "unreadable": return "notjudged", "notjudged", 0, None, 0, s
    body = sum(m["t"] for m in s["meshes"]); nav = s.get("nav_tris", 0); ren = s.get("render_tris")
    if s["status"] == "empty":
        return ("notjudged" if ren is None else ("NOCOLL" if ren else "ok")), "ok", 0, ren, nav, s
    if s["status"] == "convex":          # simple hulls only, every render triangle on one of them (cooked_coll.find_hulls); nav is built from the hulls, so it may differ by a few triangles
        # the nav geometry of a hull body is the triangulated hulls (2V-4 triangles each), not the render triangles: complete when it has that surface
        full = min(ren, sum(2 * len(set(map(tuple, h))) - 4 for h in s.get("hulls") or []) or ren)
        n = "EMPTY" if nav == 0 else ("REDUCED" if nav < full else "ok")
        return "ok", n, ren, ren, nav, s
    lt = None if (ren is not None and body == ren) else cc.lost_triangles(s)
    if ren is not None and body == ren: p = "ok"            # every render triangle is in the body: nothing can be lost
    elif ren is None or lt is None: p = "notjudged"
    else:
        big = [x for x in lt[0] if x[0] >= AREA_MIN and width(x[3]) >= WIDTH_MIN]
        p = "MISSING" if big or body > ren else "ok"
        s["lost_big"] = big
    if s["nav_len"] > 200 and nav == 0: n = "notjudged"          # nav bytes present but no triangle soup found
    elif nav == body: n = "ok"
    elif nav == 0: n = "EMPTY"
    elif nav < body: n = "REDUCED"
    else: n = "notjudged"
    return p, n, body, ren, nav, s

HEADER = "#map\tsha256\tplayer_collision\tmeshes_compared\tdate\tmissing_or_notjudged_meshes\tnav\n"

def write_row(path, line):
    """one line per (map, sha256), the newest wins: the whole file is rewritten to a temp file and renamed over the old one (readers never see a half file);
    replaced lines go to <path minus .tsv>.history.tsv.  A lock file serialises concurrent writers."""
    import fcntl, tempfile
    with open(path + ".lock", "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        old = open(path).read().splitlines() if os.path.exists(path) else []
        key = tuple(line.split("\t")[:2]); keep = []; gone = []
        for l in old:
            if l.startswith("#") or not l.strip(): continue
            (gone if tuple(l.split("\t")[:2]) == key else keep).append(l)
        # an older version of the same line from before the dedupe pass may exist several times: all of them go to history
        if gone:
            with open(path[:-4] + ".history.tsv", "a") as h:
                for l in gone: h.write(l + "\n")
        fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", dir=os.path.dirname(os.path.abspath(path)))
        with os.fdopen(fd, "w") as f:
            f.write(HEADER); f.write("\n".join(keep + [line]) + "\n")
        os.chmod(tmp, 0o664); os.replace(tmp, path)

def guard_code(rows):
    """build guard after the cook.  rows = [(name, player, nav, ...)].  0 = pass; 1 = FAIL (player collision less than written, or an empty / reduced nav part);
    3 = TROUBLE (a mesh could not be judged: no verdict is never a pass).  FAIL wins over TROUBLE."""
    if any(r[1] == "MISSING" or r[2] in ("EMPTY", "REDUCED") for r in rows): return 1
    if any(r[1] == "notjudged" or r[2] == "notjudged" for r in rows): return 3
    return 0

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--map", required=True); ap.add_argument("--pak", required=True)
    ap.add_argument("--sha12"); ap.add_argument("--append"); ap.add_argument("-v", action="store_true")
    ap.add_argument("--guard", action="store_true", help="build guard: exit 0 pass, 1 FAIL (player collision less than written or empty/reduced nav), 3 TROUBLE (not judged), 2 tool error")
    o = ap.parse_args(); sha = ""
    if os.path.isfile(o.pak):
        h = hashlib.sha256()
        with open(o.pak, "rb") as f:
            for blk in iter(lambda: f.read(1 << 22), b""): h.update(blk)
        sha = h.hexdigest()
        if o.sha12 and not sha.startswith(o.sha12.lower()):
            print("REFUSE %s: pak sha256 %s does not start with %s" % (o.map, sha[:12], o.sha12)); return 2
    try: S = C.Src(o.pak)
    except Exception as e: print("tool error: %r" % (e,)); return 2
    rows = []
    for k in sorted(S.files):
        if S.is_mesh(k) is False: continue
        s = S.summary(k)
        if s.get("why") == "0 BodySetup exports" and s.get("status") == "unreadable":
            if S.is_mesh(k) is True: pass
            else: continue
        rows.append((k,) + judge(s, k))
    missing = [r for r in rows if r[1] == "MISSING"]; nj = [r for r in rows if r[1] == "notjudged"]
    nocoll = [r for r in rows if r[1] == "NOCOLL"]; navbad = [r for r in rows if r[2] in ("EMPTY", "REDUCED", "notjudged")]
    short = lambda k: k.split("/")[-1]
    if missing: v = "MISSING: " + "; ".join("%s is %d, should %d (%d render triangles lost, %.0f uu2)" % (short(r[0]), r[3], r[4], len(r[6]["lost_big"]), sum(x[0] for x in r[6]["lost_big"])) if "lost_big" in r[6] else "%s is %d, should %d" % (short(r[0]), r[3], r[4]) for r in missing)
    elif nj: v = "NOT-JUDGED %d of %d meshes: %s" % (len(nj), len(rows), ", ".join(short(r[0]) for r in nj))
    else: v = "PLAYER-COLLISION complete, %d meshes / 0 not judged" % len(rows)
    if nocoll and not missing: v += " (%d without any collision: %s)" % (len(nocoll), ", ".join("%s render %d" % (short(r[0]), r[4]) for r in nocoll))
    print("%s %s %s" % (o.map, sha[:12], v))
    print("   NAV: %s" % ("all %d meshes ok" % len(rows) if not navbad else "; ".join("%s %s body %d nav %d" % (short(r[0]), r[2], r[3], r[5]) for r in navbad)))
    for r in missing:
        lb = sorted(r[6].get("lost_big", []), key=lambda x: -x[0]); up = [x for x in lb if abs(x[2]) >= 0.7071]
        print("   LOST %s: %d triangles %.0f uu2, upward-facing (|nz|>=0.71) %d, %.0f uu2; mesh-local centroids of the largest: %s" % (short(r[0]), len(lb), sum(x[0] for x in lb), len(up), sum(x[0] for x in up),
              " ".join("(%.0f,%.0f,%.0f)" % x[1] for x in (up or lb)[:5])))
    if o.v:
        for r in rows: print("   %-9s %-9s %-52s body %-7s render %-7s nav %s" % (r[1], r[2], r[0], r[3], r[4], r[5]))
    if o.append and sha:
        line = "\t".join((o.map, sha, "MISSING" if missing else ("NOT-JUDGED" if nj else "complete"), str(len(rows)), datetime.date.today().isoformat(),
                          ",".join(short(r[0]) for r in (missing or nj)), "nav-ok" if not navbad else "nav-" + ",".join("%s:%s" % (short(r[0]), r[2]) for r in navbad)))
        write_row(o.append, line)
    if o.guard: return guard_code(rows)
    return 1 if missing or nj else 0

if __name__ == "__main__": sys.exit(main())
