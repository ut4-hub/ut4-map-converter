"""landscape_xform.py -- where each Landscape component of the source map stands (pure python, no engine).

The landscape leg (import_landscape.py) used ONE root location / scale for every component of the map, taken
from the dumper's `landheights` json.  Three things were lost that way (HANDOFF "landscape root transform lost"):
  (a) a Landscape root without RelativeScale3D has the class default (128, 128, 256) - ALandscapeProxy's
      constructor - not the dumper's fallback (100, 100, 100)                      FR-City
  (b) the root's rotation                                                         FR-CanyonWIP4, FR-MoonPatrol
  (c) a map with several Landscape actors: every component went under one root    FR-Double_Loh_Heaven, FR-Kingscoast01
The level dump (<Map>-actors.json, rebuilt from the mapsrc's map.json) has all of it: each Landscape actor's root
component (RelativeLocation / RelativeRotation / RelativeScale3D) and each LandscapeComponent (attach parent,
RelativeLocation in quads, SectionBaseX/Y, HeightmapTexture).  This module joins the two files:

  actors = landscape_actors(exports)          one entry per Landscape actor, in dump order
  placed, unmatched = assign(lh_comps, actors) each height grid -> (actor index, component entry)
  world_point(xf, gx, gy, h)                  world position of grid vertex (gx, gy) with 16-bit height h

A vertex of a component is (rel.x + x, rel.y + y, (h - 32768) / 128) in the actor's space (LandscapeDataAccess),
then the root's FTransform (scale, rotation, translation).  Arithmetic = xform_chain (FTransform's).
"""
import re
import xform_chain as xc

DEFAULT_SCALE = (128.0, 128.0, 256.0)        # ALandscapeProxy::ALandscapeProxy: RootComponent->RelativeScale3D
ACTOR_TYPES = ("Landscape", "LandscapeProxy", "LandscapeStreamingProxy")
ZSCALE = 1.0 / 128.0                         # LANDSCAPE_ZSCALE
MID = 32768.0

def _leaf(ref):
    """'Texture2D'Texture2D_115'' -> Texture2D_115 ; '...PersistentLevel.Landscape_1.RootComponent0'' -> (Landscape_1, RootComponent0)"""
    if not isinstance(ref, dict):
        return None
    m = re.search(r"'([^']*)'\s*$", ref.get("ObjectName") or "")
    return m.group(1) if m else None

def _outer_name(ref):
    s = _leaf(ref)
    if not s:
        return None
    parts = s.split(":")[-1].split(".")
    return (parts[-2], parts[-1]) if len(parts) >= 2 else (None, parts[-1])

def root_xf(props):
    """(translation, quat, scale) of a Landscape actor's root component; the class default scale when absent"""
    t, q, s = xc.rel_of(props)
    defaulted = not isinstance((props or {}).get("RelativeScale3D"), dict)
    if defaulted:
        s = DEFAULT_SCALE
    return (t, q, s), defaulted

def landscape_actors(exports):
    by_on = {}
    for e in exports:
        if isinstance(e, dict) and e.get("Name"):
            by_on.setdefault((e.get("Outer"), e.get("Name")), e)
    out = []
    for e in exports:
        if not isinstance(e, dict) or e.get("Type") not in ACTOR_TYPES or e.get("Outer") != "PersistentLevel":
            continue
        name = e["Name"]
        p = e.get("Properties") or {}
        rn = _outer_name(p.get("RootComponent"))
        root = by_on.get((name, rn[1] if rn else "RootComponent0")) or by_on.get((name, "RootComponent0"))
        rp = (root or {}).get("Properties") or {}
        xf, defaulted = root_xf(rp)
        # a root attached to another actor's component (not seen in 138 sources): composed like any attach chain
        par = _outer_name(rp.get("AttachParent")); depth = 0
        while par and depth < 16:
            pe = by_on.get(par)
            if pe is None:
                break
            pp = pe.get("Properties") or {}
            xf = xc.mul(xf, xc.rel_of(pp)); par = _outer_name(pp.get("AttachParent")); depth += 1
        comps = []
        for c in exports:
            if not isinstance(c, dict) or c.get("Type") != "LandscapeComponent" or c.get("Outer") != name:
                continue
            cp = c.get("Properties") or {}
            bx, by = int(cp.get("SectionBaseX", 0) or 0), int(cp.get("SectionBaseY", 0) or 0)
            rl = cp.get("RelativeLocation")
            rel = (float(rl.get("X", 0.0)), float(rl.get("Y", 0.0)), float(rl.get("Z", 0.0))) if isinstance(rl, dict) else (float(bx), float(by), 0.0)
            al = sorted([a for a in (cp.get("WeightmapLayerAllocations") or []) if isinstance(a, dict)],
                        key=lambda a: (a.get("WeightmapTextureIndex", 0) or 0, a.get("WeightmapTextureChannel", 0) or 0))
            layers = [((a.get("LayerInfo") or {}).get("ObjectName") or "").split("'")[-2] if "'" in ((a.get("LayerInfo") or {}).get("ObjectName") or "") else "" for a in al]
            comps.append({"name": c["Name"], "layers": [l for l in layers if l], "bx": bx, "by": by, "size": int(cp.get("ComponentSizeQuads", 0) or 0),
                          "tex": _leaf(cp.get("HeightmapTexture")), "rel": rel,
                          "rel_from": "RelativeLocation" if isinstance(rl, dict) else "SectionBase"})
        lm = p.get("LandscapeMaterial")
        out.append({"name": name, "material": (lm.get("ObjectPath") if isinstance(lm, dict) else None), "type": e["Type"], "xf": xf, "scale_defaulted": defaulted,
                    "rot": xc.rot_of(xf[1]), "has_root": root is not None, "comps": comps})
    return out

def assign(lh_comps, actors):
    """every height grid of the landheights json -> (index into actors, component entry).  Key = heightmap texture
    name + section base (two actors may use the same section bases; a texture belongs to one actor; the same key in
    two actors is taken in dump order, which is the order the dumper wrote the grids in).  A grid whose key is in no
    actor falls back to the n-th LandscapeComponent in dump order when the counts agree and its section base fits;
    what is left is returned as unmatched."""
    table = {}
    order = []
    for ai, a in enumerate(actors):
        for c in a["comps"]:
            table.setdefault((c["tex"], c["bx"], c["by"]), []).append((ai, c)); order.append((ai, c))
    used = set()
    placed = [None] * len(lh_comps)
    for i, lc in enumerate(lh_comps):
        hit = [h for h in table.get((lc.get("tex"), lc.get("bx"), lc.get("by")), []) if id(h[1]) not in used]
        if hit:                                # several (same key in two actors): the first unused, in dump order
            placed[i] = hit[0]; used.add(id(hit[0][1]))
    same_order = len(order) == len(lh_comps)
    unmatched = []
    for i, lc in enumerate(lh_comps):
        if placed[i] is not None:
            continue
        cand = order[i] if same_order else None
        if cand and id(cand[1]) not in used and (cand[1]["bx"], cand[1]["by"]) == (lc.get("bx"), lc.get("by")):
            placed[i] = cand; used.add(id(cand[1]))
        else:
            unmatched.append(i)
    return placed, unmatched

def world_point(xf, gx, gy, h):
    t, q, s = xf
    v = xc.qrot(q, (s[0] * gx, s[1] * gy, s[2] * (h - MID) * ZSCALE))
    return (v[0] + t[0], v[1] + t[1], v[2] + t[2])

def old_point(root_loc, root_scale, gx, gy, h):
    """what the leg built before: one root, no rotation"""
    return (root_loc[0] + gx * root_scale[0], root_loc[1] + gy * root_scale[1], (h - MID) * ZSCALE * root_scale[2] + root_loc[2])

def comp_bounds(xf, comp, heights=None, hmin=None, hmax=None):
    """world AABB (min, max) of one component (corners x height range)"""
    n = comp["size"]
    if heights is not None:
        hmin = min(min(r) for r in heights); hmax = max(max(r) for r in heights)
    hmin = MID if hmin is None else hmin; hmax = MID if hmax is None else hmax
    rx, ry = comp["rel"][0], comp["rel"][1]
    pts = [world_point(xf, rx + dx, ry + dy, h) for dx in (0, n) for dy in (0, n) for h in (hmin, hmax)]
    return tuple(min(p[i] for p in pts) for i in range(3)), tuple(max(p[i] for p in pts) for i in range(3))

def height_at(xf, comp, heights, wx, wy):
    """world z of the component's surface under world (wx, wy), or None when the point is outside it.  Exact for an
    unrotated or yawed root; with pitch / roll the vertical through the point is solved by two fixed-point steps
    (roll -2.8 degrees on FR-CanyonWIP4: error under 1 uu)."""
    t, q, s = xf
    qi = (-q[0], -q[1], -q[2], q[3])
    n = comp["size"]; rx, ry = comp["rel"][0], comp["rel"][1]
    wz = t[2]
    res = None
    for _ in range(4):
        l = xc.qrot(qi, (wx - t[0], wy - t[1], wz - t[2]))
        gx, gy = l[0] / s[0] - rx, l[1] / s[1] - ry
        if gx < -1e-6 or gy < -1e-6 or gx > n + 1e-6 or gy > n + 1e-6:
            return None
        x0, y0 = min(int(gx), n - 1), min(int(gy), n - 1)
        fx, fy = gx - x0, gy - y0
        h = (heights[y0][x0] * (1 - fx) * (1 - fy) + heights[y0][x0 + 1] * fx * (1 - fy)
             + heights[y0 + 1][x0] * (1 - fx) * fy + heights[y0 + 1][x0 + 1] * fx * fy)
        p = world_point(xf, rx + gx, ry + gy, h)
        res = p[2]
        # the surface point above/below (wx, wy): move the local probe so that its world XY comes back to the point
        wz = p[2]
        if abs(p[0] - wx) < 0.5 and abs(p[1] - wy) < 0.5:
            break
    return res


BIG_TERRAIN_QUADS = 1000000   # above this the terrain meshes share their vertex instances (below: flat per-quad instances as always)
MAX_BLOCK_QUADS = 400000      # quads per landscape mesh: 4 triangles, 12 vertex instances each in the editor's mesh description


def blocks(mine, max_quads=MAX_BLOCK_QUADS):
    """Split one Landscape actor's [(rel, comp)] into blocks that are built, saved and freed one at a time.
    One description for the whole actor held every vertex instance of the terrain at once: FR-Mars (256 components of 126 x 126 quads,
    4.06 M quads, 16 M triangles with both windings) was killed by the memory limit at 34 GB.  Components are ordered by their grid position, so
    a block is a compact piece of terrain; the blocks share no vertex (heights of a shared edge are equal in both, no crack)."""
    order = sorted(mine, key=lambda rc: (round(rc[0][1]), round(rc[0][0])))
    out, cur, q = [], [], 0
    for rc in order:
        n = int(rc[1]["size"]) ** 2
        if cur and q + n > max_quads:
            out.append(cur); cur, q = [], 0
        cur.append(rc); q += n
    if cur: out.append(cur)
    return out
