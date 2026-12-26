#!/usr/bin/env python3
"""author_route.py: could a bot play the ORIGINAL map?  Data only (no editor), stdlib only.

  author_route.py MAPSRC_DIR [--jump-limit Z] [--near UU] [--json]
      MAPSRC_DIR = a map source folder holding bundle/level/nav.json.gz and mapsrc/map.json
  author_route.py --nav nav.json.gz --map map.json [...]

One line per map:
  AUTHOR-ROUTE YES|YES-SPECIAL|YES-WEAK|NO|NA map=<name> mode=blitz|ctf legs=<leg>:<yes|no|na>,... reached=<n>/<total> limit=<Z> unlimited=<yes|no|na> flag=<node>(poi|pos:<uu>) deliv=<node>(...) start=<node>(...) [why=<reason>]

The author's navigation graph (UTPathNode paths with their reach specs) is walked from the objective nodes:
  walk edges, Team (door) links, JumpPad and Lift links always count; a HighJump link only when its RequiredJumpZ is at most --jump-limit
  (default 730 = the pawn's JumpZ; --assist-limit, default 1330, adds a dodge jump: a route that needs it gives YES-SPECIAL; above that = equipment, not counted).
Legs: blitz = attackers' start -> flag, flag -> delivery;  ctf = start -> own flag, flag A -> flag B and B -> A.
Node match: the objective actor named in a node's points of interest = exact ("poi").  Otherwise the nearest node by position (the position
of a node is only known from its own jump specs): "pos:<distance>" - a match farther than --near (default 600 uu) is WEAK.
A leg that is not reachable with a weak end never gives NO: the line is NA with the reason.  YES needs every leg reachable.
"unlimited" repeats the walk with no jump limit (NO there too = the author's own graph never joins the two ends)."""
import collections, gzip, json, math, os, statistics, sys

# a normal player: JumpZVelocity of the pawn (DefaultCharacter UTCharacterMovement.JumpZ 730); a dodge jump adds DodgeJumpImpulse 600 on top (730 + 600),
# multi-jump is off in the pawn defaults (MaxMultiJumpCount 0).  HighJump specs above the assisted value need equipment (boots, pads) and are never counted.
NORMAL_JUMP = 730.0
ASSIST_JUMP = 1330.0
KIND = {"Team": "Team", "HighJump": "HighJump", "JumpPad": "JumpPad", "Lift": "Lift"}


def _load(p):
    op = gzip.open if p.endswith(".gz") else open
    with op(p, "rt", encoding="utf-8") as f:
        return json.load(f)


def _tail(ref):
    return ref.split(".")[-1] if isinstance(ref, str) else None


def graph(nav):
    """nav.json(.gz) -> dict(edges={node:[(end, kind, required_jump_z)]}, pois={node:[names]}, pos={node:(x,y,z)})."""
    nodes = None
    for o in nav.get("objects", []):
        if "RecastNavMesh" in str(o.get("class", "")) and o.get("sub"):
            nodes = o["sub"]; break
    if nodes is None:
        return None
    specs, pos, pois, edges = {}, {}, {}, collections.defaultdict(list)
    for n in nodes:
        a = _tail(n.get("id"))
        starts = []
        for s in n.get("sub", []):
            kind = KIND.get(str(s.get("class", "")).split("_")[-1], "?")
            specs[_tail(s.get("id"))] = (kind, s.get("props", {}))
            js = s.get("props", {}).get("JumpStart")
            if isinstance(js, dict) and "X" in js:
                starts.append(js)
        if starts:
            pos[a] = tuple(statistics.median(v[k] for v in starts) for k in "XYZ")
        pois[a] = [str(q.get("$ref") or q.get("$name") or "") for q in n.get("props", {}).get("POIs", []) if isinstance(q, dict)]
    for n in nodes:
        a = _tail(n.get("id"))
        for p in n.get("props", {}).get("Paths", []):
            e = p.get("End"); e = _tail(e.get("$ref")) if isinstance(e, dict) else None
            if not e:
                continue
            sp = p.get("Spec"); kind, rz = "walk", 0.0
            if isinstance(sp, dict) and sp.get("$ref"):
                kind, pr = specs.get(_tail(sp["$ref"]), ("?", {}))
                rz = float(pr.get("RequiredJumpZ", 0.0) or 0.0)
            edges[a].append((e, kind, rz))
        edges.setdefault(a, [])
    return {"edges": dict(edges), "pois": pois, "pos": pos}


def reach(g, start, limit=None):
    """Nodes reachable from start.  limit None = every HighJump counts."""
    seen = {start}; st = [start]
    while st:
        x = st.pop()
        for e, kind, rz in g["edges"].get(x, ()):
            if e in seen:
                continue
            if kind == "HighJump" and limit is not None and rz > limit:
                continue
            seen.add(e); st.append(e)
    return seen


def _rot_axes(r):
    """FRotator (degrees) -> the three axis vectors (UE convention)."""
    p, y, ro = (math.radians((r or {}).get(k, 0.0) or 0.0) for k in ("Pitch", "Yaw", "Roll"))
    sp, cp, sy, cy, sr, cr = math.sin(p), math.cos(p), math.sin(y), math.cos(y), math.sin(ro), math.cos(ro)
    return ((cp * cy, cp * sy, sp),
            (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp),
            (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))


def _comp_index(acts):
    ix = {}
    for a in acts:
        for s in a.get("sub", []) or []:
            if s.get("id"):
                ix[s["id"]] = s
    return ix


def _world(c, ix, depth=0):
    """component -> (location, axes, scale) in world space, following AttachParent across actors; None when the chain is broken"""
    pr = c.get("props") or {}
    l = pr.get("RelativeLocation") or {}
    loc = (l.get("X", 0.0), l.get("Y", 0.0), l.get("Z", 0.0))
    sc = pr.get("RelativeScale3D") or {}
    scl = (sc.get("X", 1.0), sc.get("Y", 1.0), sc.get("Z", 1.0))
    ax = _rot_axes(pr.get("RelativeRotation"))
    par = (pr.get("AttachParent") or {}).get("$ref")
    if not par:
        return loc, ax, scl
    pc = ix.get(par)
    if pc is None or depth > 32:
        return None
    pw = _world(pc, ix, depth + 1)
    if pw is None:
        return None
    ploc, pax, pscl = pw
    v = [loc[i] * pscl[i] for i in range(3)]
    wl = tuple(ploc[k] + v[0] * pax[0][k] + v[1] * pax[1][k] + v[2] * pax[2][k] for k in range(3))
    wax = tuple(tuple(sum(ax[j][i] * pax[i][k] for i in range(3)) for k in range(3)) for j in range(3))
    return wl, wax, tuple(scl[i] * pscl[i] for i in range(3))


def _loc(a, ix=None):
    """actor -> world position of its root component.  A root attached to another actor's component (or with no location of its own) is resolved through the attach chain in the source itself (map.json), which carries every relative transform; None when it cannot be."""
    rc = (a.get("props", {}).get("RootComponent") or {}).get("$ref")
    for s in a.get("sub", []):
        if s.get("id") == rc:
            pr = s.get("props") or {}
            l = pr.get("RelativeLocation")
            if ix is not None and (pr.get("AttachParent") or l is None):
                w = _world(s, ix)
                if w is not None and (pr.get("AttachParent") or any(k in pr for k in ("RelativeRotation", "RelativeScale3D"))):
                    return tuple(w[0])
            if isinstance(l, dict):
                return (l.get("X", 0.0), l.get("Y", 0.0), l.get("Z", 0.0))
    return None


def objectives(mp):
    """map.json -> (mode, {role: (actor id, position)}, [start positions]).  roles: flagA/flagB (ctf) or flag/deliv (blitz)."""
    acts = mp.get("actors", [])
    ix = _comp_index(acts)
    blitz = [a for a in acts if str(a.get("class", "")).endswith(("UTBlitzFlagSpawner_C", "UTBlitzFlagSpawner", "UTBlitzDeliveryPoint_C", "UTBlitzDeliveryPoint"))]   # FR-MiddlePoint: the class has no _C
    out = {}; mode = "ctf"
    if blitz:
        mode = "blitz"
        for a in blitz:
            out["flag" if "FlagSpawner" in a["class"] else "deliv"] = (a["id"], _loc(a, ix))
    else:
        for a in acts:
            c = str(a.get("class", "")); i = a.get("id", "")
            if "FlagBase" in c or "FlagBase" in i:
                role = "flagA" if ("Red" in c or "Red" in i) else ("flagB" if ("Blue" in c or "Blue" in i) else None)
                if role:
                    out[role] = (i, _loc(a, ix))
    starts = [_loc(a, ix) for a in acts if "PlayerStart" in str(a.get("class", "")) and _loc(a, ix)]
    return mode, out, starts


def node_for(g, actor, near):
    """-> (node, how, distance) how = poi | pos | none"""
    aid, p = actor
    for n, ps in g["pois"].items():
        if any(_tail(q) == aid or q == aid or q.endswith("." + aid) or ("'" in q and q.rstrip("'").endswith("." + aid)) for q in ps):
            return n, "poi", 0
    if p and g["pos"]:
        best = min(g["pos"], key=lambda k: math.dist(g["pos"][k], p))
        return best, "pos", round(math.dist(g["pos"][best], p))
    return None, "none", None


def evaluate(nav, mp, limit=NORMAL_JUMP, near=600.0, name="?", assist=ASSIST_JUMP):
    g = graph(nav)
    if g is None:
        return {"verdict": "NA", "map": name, "why": "no navigation graph in the source"}
    mode, ob, starts = objectives(mp)
    need = ("flag", "deliv") if mode == "blitz" else ("flagA", "flagB")
    if any(k not in ob or not ob[k][1] for k in need):
        return {"verdict": "NA", "map": name, "mode": mode, "why": "objective actors not found in map.json (%s)" % ",".join(sorted(ob))}
    m = {k: node_for(g, ob[k], near) for k in need}
    legs = [("flag>deliv", "flag", "deliv")] if mode == "blitz" else [("A>B", "flagA", "flagB"), ("B>A", "flagB", "flagA")]
    total = len(g["edges"]); reached = 0
    def isweak(x): return x[1] != "poi" and (x[2] is None or x[2] > near)
    res = []        # (leg, state yes|special|no|na, reason, state at no limit)
    for lname, a, b in legs:
        na, nb = m[a][0], m[b][0]
        if na is None or nb is None:
            res.append((lname, "na", "no node for %s" % (a if na is None else b), None)); continue
        r = reach(g, na, limit); reached = max(reached, len(r))
        st = "yes" if nb in r else ("special" if nb in reach(g, na, assist) else "no")
        unl = nb in reach(g, na, None)
        weak = [("%s %s" % (x, h)) + (":%d" % d if h == "pos" else "") for x, (n_, h, d) in ((a, m[a]), (b, m[b])) if isweak((n_, h, d))]
        if st == "no" and weak:
            res.append((lname, "na", "weak node match: " + ", ".join(weak), unl))
        else:
            res.append((lname, st, "", unl))
    sn = []
    for p in starts:
        if g["pos"]:
            bn = min(g["pos"], key=lambda k: math.dist(g["pos"][k], p)); sn.append((bn, round(math.dist(g["pos"][bn], p))))
    if mode == "blitz":
        if sn:
            na = m["flag"][0]
            ok = [n for n, d in sn if na in reach(g, n, limit)]; sp = [n for n, d in sn if na in reach(g, n, assist)]
            if ok: res.append(("start>flag", "yes", "", None))
            elif sp: res.append(("start>flag", "special", "", None))
            elif all(d > near for _, d in sn): res.append(("start>flag", "na", "weak start match: nearest node %d uu" % min(d for _, d in sn), None))
            else: res.append(("start>flag", "no", "", None))
        else:
            res.append(("start>flag", "na", "no start positions", None))
    # a start leg that cannot be matched does not hold a map whose other legs are reachable; it stays in the line
    states = [r[1] for r in res if not (r[0] == "start>flag" and r[1] == "na")]
    if "no" in states: verdict = "NO"
    elif "na" in states: verdict = "NA"
    elif "special" in states: verdict = "YES-SPECIAL"
    else: verdict = "YES"
    weak_end = any(isweak(m[k]) for k in need) or (res and res[-1][0] == "start>flag" and res[-1][1] in ("yes", "special") and all(d > near for _, d in sn))
    if verdict in ("YES", "YES-SPECIAL") and weak_end:
        verdict += "-WEAK" if verdict == "YES" else "-WEAK"
    why = "; ".join(r[2] for r in res if r[2] and (verdict.startswith("YES") is False or r[1] == "na"))
    unl = [r[3] for r in res if r[3] is not None]
    d = {"verdict": verdict, "map": name, "mode": mode, "legs": ["%s:%s" % (r[0], r[1]) for r in res], "reached": reached, "total": total,
         "limit": limit, "assist": assist, "unlimited": ("na" if not unl else ("yes" if all(unl) else "no")), "why": why}
    for k, (n_, h, dd) in m.items():
        d[k] = "%s(%s)" % (n_, h if h == "poi" else "pos:%s" % dd)
    if sn:
        d["start"] = "%s(pos:%d)" % min(sn, key=lambda t: t[1])
    return d


def line(d):
    s = "AUTHOR-ROUTE %s map=%s" % (d["verdict"], d["map"])
    if "mode" in d:
        s += " mode=%s" % d["mode"]
    if "legs" in d:
        s += " legs=%s reached=%d/%d limit=%g assist=%g unlimited=%s" % (",".join(d["legs"]), d["reached"], d["total"], d["limit"], d["assist"], d["unlimited"])
    for k in ("flag", "deliv", "flagA", "flagB", "start"):
        if k in d:
            s += " %s=%s" % (k, d[k])
    if d.get("why"):
        s += " why=%s" % d["why"]
    return s


def main(argv):
    a = list(argv); assist = ASSIST_JUMP; limit = NORMAL_JUMP; near = 600.0; js = False; nav = mp = src = None
    while a:
        x = a.pop(0)
        if x == "--jump-limit": limit = float(a.pop(0))
        elif x == "--assist-limit": assist = float(a.pop(0))
        elif x == "--near": near = float(a.pop(0))
        elif x == "--json": js = True
        elif x == "--nav": nav = a.pop(0)
        elif x == "--map": mp = a.pop(0)
        else: src = x
    name = os.path.basename(os.path.abspath(src)) if src else "?"
    if src:
        nav = nav or os.path.join(src, "bundle", "level", "nav.json.gz"); mp = mp or os.path.join(src, "mapsrc", "map.json")
    try:
        d = evaluate(_load(nav), _load(mp), limit, near, name, assist)
    except (OSError, ValueError, KeyError) as e:
        d = {"verdict": "NA", "map": name, "why": "cannot read the source: %s" % e}
    print(json.dumps(d) if js else line(d))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
