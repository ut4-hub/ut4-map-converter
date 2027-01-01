#!/usr/bin/env python3
"""cc_compare.py - READ-ONLY: is the collision cooked into a map pak what a cook without the shared derived-data cache gives?

  cc_compare.py --map NAME --pak X.pak|DIR --ref Y.pak|DIR [--handoff DIR] [--mapsrc map.json] [--out report.tsv]

  --pak      the finished pak (or a folder of loose cooked files / an extracted pak)
  --ref      the reference: a cooked folder (or pak) of the SAME meshes cooked without the shared collision caches
  --handoff  hand-off folder of the map (Content/RecoveredMaps/...): lists the CollFix / BSP mesh packages the level uses
             (without it: every StaticMesh package of the pak under RecoveredMaps)
  --mapsrc   map.json of the map (actor placements) for the drop places of walkable differences
Per mesh: same | same-geometry (same triangles, other welding or vertex order) | different | unreadable.  Unreadable is never same.
Exit 0 = nothing different or unreadable; 1 = something is; 2 = tool error."""
import argparse, json, math, os, sys, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cooked_coll as cc, pak_read

WALK_NZ = 0.7071   # upward face: normal z at least cos(45 deg)
PAWN_UP = 110.0    # pawn centre = floor + 110

class Src:
    """packages of a pak or a folder: name (lower case, recoveredmaps/x) -> (uasset bytes, uexp bytes)"""
    def __init__(self, path):
        self.files = {}
        if os.path.isdir(path):
            for r, _, fs in os.walk(path):
                for f in fs:
                    if f.endswith(".uasset"):
                        full = os.path.join(r, f); rel = os.path.relpath(full, path).replace(os.sep, "/")
                        key = self.key(rel)
                        if key: self.files.setdefault(key, (full, full[:-7] + ".uexp"))
            self.pak = None
        else:
            self.pak = pak_read.Pak(path)
            for n in self.pak.names():
                if n.endswith(".uasset"):
                    key = self.key(n)
                    if key: self.files[key] = (n, n[:-7] + ".uexp")
    @staticmethod
    def key(rel):
        low = rel.lower(); i = low.find("content/recoveredmaps/")
        if i >= 0: return low[i + len("content/"):-len(".uasset")]
        return None
    def summary(self, key):
        a, e = self.files[key]
        if self.pak is None: return cc.summary(a) if os.path.exists(e) else dict(status="unreadable", why="no .uexp", meshes=[])
        tmp = tempfile.mkdtemp(prefix="cccmp.", dir=os.environ.get("CCC_TMP"))
        try:
            ua = os.path.join(tmp, "x.uasset"); open(ua, "wb").write(self.pak.read(a)); open(ua[:-7] + ".uexp", "wb").write(self.pak.read(e))
            return cc.summary(ua)
        except Exception as ex: return dict(status="unreadable", why="pak: %r" % (ex,), meshes=[])
        finally: shutil.rmtree(tmp, ignore_errors=True)
    def is_mesh(self, key):
        # cheap: read only the export table
        try:
            a, e = self.files[key]; import cooked_pkg
            if self.pak is None: d = cooked_pkg.read(a)
            else:
                tmp = tempfile.mkdtemp(prefix="cccmp.", dir=os.environ.get("CCC_TMP"))
                try:
                    ua = os.path.join(tmp, "x.uasset"); open(ua, "wb").write(self.pak.read(a)); d = cooked_pkg.read(ua)
                finally: shutil.rmtree(tmp, ignore_errors=True)
            return any(x["class"] == "StaticMesh" for x in d["exports"])
        except Exception: return None   # unknown: the caller treats it as a mesh and reports unreadable

def normal_z(a, b, c):
    ux, uy, uz = (b[i] - a[i] for i in range(3)); vx, vy, vz = (c[i] - a[i] for i in range(3))
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    l = math.sqrt(nx * nx + ny * ny + nz * nz)
    return (nz / l if l else 0.0), l / 2.0

def walk_tris(tris):
    """upward (walkable) triangles of a triangle set -> [(area, centroid)]; winding unknown, so the face is upward if its normal or the flipped normal points up AND the sorted order is not used: use abs-free rule on the stored order is unreliable, so both signs count only when nz > 0 after orienting by the stored vertex order of the mesh"""
    out = []
    for t in tris:
        nz, ar = normal_z(*t)
        if abs(nz) >= WALK_NZ: out.append((ar, tuple(sum(p[i] for p in t) / 3 for i in range(3)), nz))
    return out

def oriented_tris(m):
    """triangles in stored vertex order (for the normal sign); keyed by sorted positions so two meshes can be compared"""
    v = m["v"]; P = lambda i: (v[3 * i], v[3 * i + 1], v[3 * i + 2]); d = {}
    for k in range(0, len(m["ix"]), 3):
        t = tuple(P(i) for i in m["ix"][k:k + 3])
        if t[0] == t[1] or t[1] == t[2] or t[0] == t[2]: continue
        d[tuple(sorted(t))] = t
    return d

def rot_matrix(p, y, r):
    cp, sp, cy, sy, cr, sr = (f(math.radians(a)) for a in (p, y, r) for f in (math.cos, math.sin))
    X = (cp * cy, cp * sy, sp)
    Y = (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp)
    Z = (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp)
    return X, Y, Z

def to_world(pt, loc, rot, sc):
    X, Y, Z = rot_matrix(*rot); x, y, z = pt[0] * sc[0], pt[1] * sc[1], pt[2] * sc[2]
    return tuple(loc[i] + X[i] * x + Y[i] * y + Z[i] * z for i in range(3))

def placements(mapsrc):
    """-> {package path lower case: [(loc, (pitch,yaw,roll), scale, actor name)]} from the mapsrc map.json"""
    out = {}
    if not mapsrc or not os.path.exists(mapsrc): return out
    m = json.load(open(mapsrc))
    for a in m.get("actors", []):
        for s in a.get("sub", []):
            p = s.get("props", {}); sm = p.get("StaticMesh")
            if not isinstance(sm, dict) or "$path" not in sm: continue
            L = p.get("RelativeLocation", {}); R = p.get("RelativeRotation", {}); S = p.get("RelativeScale3D", {"X": 1, "Y": 1, "Z": 1})
            key = sm["$path"].lower().lstrip("/")
            if key.startswith("game/"): key = key[5:]
            out.setdefault(key, []).append(((L.get("X", 0), L.get("Y", 0), L.get("Z", 0)), (R.get("Pitch", 0), R.get("Yaw", 0), R.get("Roll", 0)),
                                           (S.get("X", 1), S.get("Y", 1), S.get("Z", 1)), a.get("name", "?")))
    return out

def fmt3(p): return "(%.0f,%.0f,%.0f)" % tuple(p)

def compare(a, b):
    """summaries of the pak (a) and the reference (b) -> (verdict, detail, only_a tris, only_b tris, ma, mb)"""
    if a["status"] == "unreadable": return "unreadable", "pak: " + a.get("why", ""), None, None, None, None
    if b["status"] == "unreadable": return "unreadable", "ref: " + b.get("why", ""), None, None, None, None
    if a["status"] == "empty" and b["status"] == "empty": return "same", "no collision in both", None, None, None, None
    if a["status"] != b["status"]:
        return "different", "pak %s, ref %s" % (a["status"], b["status"]), None, None, (a["meshes"] or [None])[0], (b["meshes"] or [None])[0]
    if a["status"] == "convex":
        v = "same" if a["hulls"] == b["hulls"] else "different"
        return v, "convex hulls only: %d / %d" % (len(a["hulls"]), len(b["hulls"])), None, None, None, None
    if len(a["meshes"]) != len(b["meshes"]): return "different", "%d vs %d triangle meshes" % (len(a["meshes"]), len(b["meshes"])), None, None, None, None
    det = []; ta = {}; tb = {}; verdict = "same"
    for ma, mb in zip(a["meshes"], b["meshes"]):
        if ma["v"] == mb["v"] and ma["ix"] == mb["ix"]: continue
        oa, ob = oriented_tris(ma), oriented_tris(mb)
        onlya = [oa[k] for k in oa if k not in ob]; onlyb = [ob[k] for k in ob if k not in oa]
        if not onlya and not onlyb and ma["bounds"] == mb["bounds"]:
            if verdict == "same": verdict = "same-geometry"
            det.append("welding/order only: verts %d vs %d, tris %d vs %d" % (ma["n"], mb["n"], ma["t"], mb["t"])); continue
        verdict = "different"; ta = onlya; tb = onlyb
        det.append("verts %d vs %d, tris %d vs %d, tris only in pak %d, only in ref %d, bounds %s vs %s" % (
            ma["n"], mb["n"], ma["t"], mb["t"], len(onlya), len(onlyb),
            fmt3(ma["bounds"][:3]) + fmt3(ma["bounds"][3:]), fmt3(mb["bounds"][:3]) + fmt3(mb["bounds"][3:])))
    return verdict, "; ".join(det), ta, tb, a["meshes"][0] if a["meshes"] else None, b["meshes"][0] if b["meshes"] else None

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--map", required=True); ap.add_argument("--pak", required=True); ap.add_argument("--ref", required=True)
    ap.add_argument("--handoff"); ap.add_argument("--mapsrc"); ap.add_argument("--out"); ap.add_argument("--drops", type=int, default=5)
    o = ap.parse_args()
    try: A = Src(o.pak); B = Src(o.ref)
    except Exception as e: print("tool error: %r" % (e,)); return 2
    keys = sorted(A.files)
    if o.handoff:
        hk = set()
        for r, _, fs in os.walk(o.handoff):
            for f in fs:
                if f.endswith(".uasset"):
                    k = Src.key(os.path.relpath(os.path.join(r, f), o.handoff).replace(os.sep, "/"))
                    if k: hk.add(k)
        keys = [k for k in keys if k in hk]
        miss = sorted(k for k in hk if k not in A.files and "/collfix/" in k)
        for k in miss: print("NOTE hand-off CollFix package not in the pak: %s" % k)
    pl = placements(o.mapsrc); rows = []; tally = {}
    for k in keys:
        if A.is_mesh(k) is False: continue
        sa = A.summary(k)
        if sa.get("why") == "0 BodySetup exports": continue          # not a mesh package
        if k not in B.files: verdict, det, ta, tb, ma, mb = "unreadable", "no reference package", None, None, None, None
        else: verdict, det, ta, tb, ma, mb = compare(sa, B.summary(k))
        nav = ""
        if k in B.files and verdict != "unreadable":
            nav = "nav-same" if sa.get("nav_sha") == B.summary(k).get("nav_sha") else "nav-DIFFERENT (%s vs %s bytes)" % (sa.get("nav_len"), B.summary(k).get("nav_len"))
        tally[verdict] = tally.get(verdict, 0) + 1
        rows.append((k, verdict, det, nav))
        print("%-14s %-60s %s %s" % (verdict, k, det, nav))
        if verdict == "different" and (ta or tb):
            for label, tris in (("walkable only in PAK (floor the reference does not have)", ta), ("walkable only in REF (floor missing in the pak)", tb)):
                w = walk_tris(tris or [])
                if not w: continue
                w.sort(key=lambda x: -x[0]); area = sum(x[0] for x in w)
                print("    %s: %d faces, area %.0f uu2" % (label, len(w), area))
                inst = pl.get(k, [])
                if not inst: print("      places: none known (no placement for this mesh in the map source)")
                for loc, rot, sc, nm in inst[:3]:
                    pts = [to_world(c, loc, rot, sc) for _, c, _ in w[:o.drops]]
                    print("      %s drop pawn centres (floor+%d): %s" % (nm, PAWN_UP, " ".join("(%.0f,%.0f,%.0f)" % (p[0], p[1], p[2] + PAWN_UP) for p in pts)))
    print("SUMMARY %s: %s" % (o.map, ", ".join("%s=%d" % kv for kv in sorted(tally.items())) or "no meshes"))
    if o.out:
        with open(o.out, "w") as f:
            for r in rows: f.write("\t".join(r) + "\n")
    return 1 if any(t in tally for t in ("different", "unreadable")) else 0

if __name__ == "__main__": sys.exit(main())
