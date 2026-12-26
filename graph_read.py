#!/usr/bin/env python3
"""graph_read.py - the path graph (UTPathNode / UTReachSpec_*) of a map as one comparable structure, from the author's actors dump and from a running server's
`getall` log, and the static comparison of the two.  Pure python.  Written 2026-12-26 (FR-Megapheus-v01, FR-Cliffhanger: bots never delivered; the graph could not be read in
the editor from python, the server prints it with  getall UTPathNode Paths|POIs, getall UTReachSpec_HighJump JumpStart|JumpEnd|RequiredJumpZ|OriginalGravityZ|GravityVolume,
getall UTReachSpec_Lift Lift|LiftCenter|LiftExitLoc, getall UTReachSpec_JumpPad JumpPad, getall UTReachSpec_Team Arbiter).
graph = {"map", "source", "nodes": N, "specs": [{"kind", "spec", "node", "start", "end", "reqz", "grav", "obj", "center", "exit"}], "paths": [{"node", "end", "spec"}]}
kind = HighJump | JumpPad | Lift | Team | other (the class name without UTReachSpec_).  Usage: graph_read.py author <Map>-actors.json | log <getall.log>  (prints the counts)."""
import json, re, sys, math, collections

def _xyz(v):
    if isinstance(v, dict) and "X" in v: return [round(float(v["X"]), 1), round(float(v.get("Y", 0)), 1), round(float(v.get("Z", 0)), 1)]
    return None

def _name(ref):
    if isinstance(ref, dict): ref = ref.get("ObjectName", "")
    s = str(ref or "")
    s = re.sub(r"'$", "", s)
    return re.split(r"[.:]", s)[-1] if s else ""

def author_graph(ex, mapname=""):
    nodes = [e for e in ex if e.get("Type") == "UTPathNode"]
    specs, paths = [], []
    for e in ex:
        t = e.get("Type") or ""
        if not t.startswith("UTReachSpec_"): continue
        P = e.get("Properties") or {}
        specs.append({"kind": t[len("UTReachSpec_"):], "spec": e.get("Name"), "node": e.get("Outer"), "start": _xyz(P.get("JumpStart")), "end": _xyz(P.get("JumpEnd")),
                      "reqz": P.get("RequiredJumpZ"), "grav": P.get("OriginalGravityZ"), "obj": _name(P.get("GravityVolume") or P.get("Lift") or P.get("JumpPad") or P.get("Arbiter")),
                      "center": _xyz(P.get("LiftCenter")), "exit": _xyz(P.get("LiftExitLoc"))})
    for n in nodes:
        for p in (n.get("Properties") or {}).get("Paths") or []:
            paths.append({"node": n.get("Name"), "end": _name(p.get("End")), "spec": _name(p.get("Spec"))})
    return {"map": mapname, "source": "author-dump", "nodes": len(nodes), "specs": specs, "paths": paths}

_FIELD = re.compile(r"\.(UTPathNode_\d+)\.(UTReachSpec_(\w+?)_\d+)\.(\w+) = (.*)$")
_VEC = re.compile(r"\(X=([-\d.]+),Y=([-\d.]+),Z=([-\d.]+)\)")
_PATH = re.compile(r"\(Start=\"[^\"]*\.(UTPathNode_\d+)'\",.*?End=\"[^\"]*\.(UTPathNode_\d+)'\"(?:,.*?Spec=\"[^\"]*?\.(UTReachSpec_\w+?_\d+)'\")?")

def ours_graph(lines, mapname=""):
    """a server log with the getall output -> graph.  A spec is keyed by (node, spec object)."""
    S = {}; nodes = set(); paths = []
    for l in lines:
        if "CsvExecCommand" in l or "LogCsvProfiler" in l: continue
        m = _FIELD.search(l)
        if m:
            node, spec, kind, field, val = m.groups()
            d = S.setdefault((node, spec), {"kind": kind, "spec": spec, "node": node, "start": None, "end": None, "reqz": None, "grav": None, "obj": "", "center": None, "exit": None})
            v = _VEC.search(val)
            val = val.strip()
            if field == "JumpStart" and v: d["start"] = [round(float(x), 1) for x in v.groups()]
            elif field == "JumpEnd" and v: d["end"] = [round(float(x), 1) for x in v.groups()]
            elif field == "LiftCenter" and v: d["center"] = [round(float(x), 1) for x in v.groups()]
            elif field == "LiftExitLoc" and v: d["exit"] = [round(float(x), 1) for x in v.groups()]
            elif field == "RequiredJumpZ":
                try: d["reqz"] = float(val)
                except ValueError: pass
            elif field == "OriginalGravityZ":
                try: d["grav"] = float(val)
                except ValueError: pass
            elif field in ("GravityVolume", "Lift", "JumpPad", "Arbiter"): d["obj"] = _name(val.split("'")[-2] if "'" in val else val)
            nodes.add(node)
            continue
        m = _PATH.search(l)
        if m:
            a, b, sp = m.groups(); nodes.add(a); nodes.add(b)
            paths.append({"node": a, "end": b, "spec": sp or ""})
            if sp:
                kind = re.match(r"UTReachSpec_(\w+?)_\d+$", sp).group(1)
                S.setdefault((a, sp), {"kind": kind, "spec": sp, "node": a, "start": None, "end": None, "reqz": None, "grav": None, "obj": "", "center": None, "exit": None})
    return {"map": mapname, "source": "server-getall", "nodes": len(nodes), "specs": list(S.values()), "paths": paths}

def counts(g):
    c = collections.Counter(s["kind"] for s in g["specs"]); c["nodes"] = g["nodes"]
    return dict(c)

def compare(author, ours, tol=0.5):
    """-> list of findings (strings).  A kind with fewer than `tol` of the author's count is a finding; so is a lift of the author without any link of ours (by LiftCenter x,y
    within 150 uu; if our lifts have no position only the number of lifts with links is compared)."""
    out = []
    ca, co = counts(author), counts(ours)
    for k in sorted(set(ca) | set(co)):
        a, o = ca.get(k, 0), co.get(k, 0)
        if k == "nodes": 
            if a and o < tol * a: out.append("nodes: ours %d, the author's %d" % (o, a))
            continue
        if a and o < tol * a: out.append("%s links: ours %d, the author's %d" % (k, o, a))
        if k in ("Lift", "Team", "JumpPad") and a and o == 0: out.append("%s: the author has %d, ours none" % (k, a))
    al = {}
    for s in author["specs"]:
        if s["kind"] == "Lift": al.setdefault(s["obj"], s["center"])
    ol = [s for s in ours["specs"] if s["kind"] == "Lift"]
    pos = [s["center"] for s in ol if s["center"]]
    if al:
        if pos:
            for nm, c in sorted(al.items()):
                if c and not any(math.dist(c[:2], p[:2]) < 150 for p in pos): out.append("lift %s at (%.0f,%.0f): no link in ours" % (nm, c[0], c[1]))
        else:
            n_ours = len({s["obj"] for s in ol})
            if n_ours < len(al): out.append("lifts with links: ours %d, the author's %d (no positions in ours: lift names differ)" % (n_ours, len(al)))
    return out

def near(g, p, r=300.0, kinds=("HighJump",)):
    """specs of the graph whose start or end lies within r (2D) of p"""
    out = []
    for s in g["specs"]:
        if s["kind"] not in kinds: continue
        for q in (s["start"], s["end"]):
            if q and math.dist(q[:2], p[:2]) < r: out.append(s); break
    return out

if __name__ == "__main__":
    if len(sys.argv) < 3: sys.exit(__doc__)
    g = author_graph(json.load(open(sys.argv[2]))) if sys.argv[1] == "author" else ours_graph(open(sys.argv[2], errors="replace"))
    print(json.dumps(counts(g)))
