"""bsp_region.py - is a point in the author's solid, in open space, or unknown (pure Python, author dump).

Walks the level Model's BSP tree (Nodes: Plane X,Y,Z,W, iFront, iBack; plane distance = dot(n,p) - W).  A walk that leaves through a missing BACK child ends in
SOLID, through a missing FRONT child in EMPTY (UnrealEd's convention for a cooked level).  Cross-checked by rays: the faces above and below the point along z
(source_floor.up_polys style, any normal) must agree.  Static meshes and volumes are not part of the BSP: 'unknown' is returned when the tree walk and the
vertical faces disagree, when the tree is missing, or when the point is inside the bounds of an author static mesh actor given in `mesh_boxes`.
"""
def _tree(dump):
    for e in dump:
        if e.get("Type") == "Model" and e.get("Outer") == "PersistentLevel" and e.get("Nodes"):
            return e
    return None

def walk(model, x, y, z):
    N = model["Nodes"]; i = 0; steps = 0
    while steps < 100000:
        steps += 1
        nd = N[i]; pl = nd["Plane"]
        d = pl["X"] * x + pl["Y"] * y + pl["Z"] * z - pl["W"]
        if d > 0.0:
            j = nd.get("iFront", -1)
            if j is None or j < 0: return "empty"
        elif d < 0.0:
            j = nd.get("iBack", -1)
            if j is None or j < 0: return "solid"
        else:                               # on the plane: take the front, a pawn standing on a face is in open space
            j = nd.get("iFront", -1)
            if j is None or j < 0: return "empty"
        i = j
    return None

def faces_along_z(model, x, y, z, pip):
    """(z of nearest face above, its nz, z of nearest face below, its nz) among faces with |nz| > 0.7 whose xy polygon holds (x,y)"""
    V = model["VertexBuffer"]["Vertices"]; off = 0; above = below = None
    for nd in model["Nodes"]:
        n = nd["NumVertices"]; pl = nd["Plane"]
        if n >= 3 and abs(pl["Z"]) > 0.7 and off + n <= len(V):
            pts = [(V[off + k]["Position"]["X"], V[off + k]["Position"]["Y"]) for k in range(n)]
            if pip(x, y, pts):
                fz = (pl["W"] - pl["X"] * x - pl["Y"] * y) / pl["Z"]
                if fz >= z and (above is None or fz < above[0]): above = (fz, pl["Z"])
                if fz <= z and (below is None or fz > below[0]): below = (fz, pl["Z"])
        off += n
    return above, below

def region(dump, x, y, z, pip, mesh_boxes=()):
    """-> ('solid'|'open'|'unknown', why)"""
    m = _tree(dump)
    if m is None: return "unknown", "no BSP tree in the dump"
    for (x0, y0, z0), (x1, y1, z1) in mesh_boxes:
        if x0 <= x <= x1 and y0 <= y <= y1 and z0 <= z <= z1: return "unknown", "inside the bounds of an author static mesh"
    w = walk(m, x, y, z)
    a, b = faces_along_z(m, x, y, z, pip)
    # a point in open space has the nearest face above facing DOWN (a ceiling) and the nearest below facing UP (a floor); in solid it is the reverse
    ray = None
    if a is not None and b is not None: ray = "open" if (a[1] < 0 and b[1] > 0) else ("solid" if (a[1] > 0 and b[1] < 0) else None)
    elif a is not None: ray = "open" if a[1] < 0 else "solid"
    elif b is not None: ray = "open" if b[1] > 0 else "solid"
    wm = {"empty": "open", "solid": "solid"}.get(w)
    if wm and ray and wm != ray: return "unknown", "tree walk says %s, faces above/below say %s" % (wm, ray)
    v = wm or ray
    if v is None: return "unknown", "no verdict from the tree or the faces"
    return v, "tree=%s faces above=%s below=%s" % (w, None if a is None else (round(a[0]), "down" if a[1] < 0 else "up"), None if b is None else (round(b[0]), "down" if b[1] < 0 else "up"))
