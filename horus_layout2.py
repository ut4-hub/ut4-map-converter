import json,collections
d=json.load(open((__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json"))
node_names=set(a["Name"] for a in d if a.get("Type")=="UTPathNode")
pos={}
for a in d:
    if a.get("Outer") in node_names and "Component" in str(a.get("Type","")):
        pp=(a.get("Properties") or {}).get("RelativeLocation")
        if isinstance(pp,dict) and a["Outer"] not in pos:
            pos[a["Outer"]]=(pp["X"],pp["Y"],pp["Z"])
print("nodes with pos:",len(pos))
xs=[p[0] for p in pos.values()];ys=[p[1] for p in pos.values()];zs=[p[2] for p in pos.values()]
print("X",min(xs),max(xs),"Y",min(ys),max(ys),"Z",min(zs),max(zs))
# edges
edges=[]
for a in d:
    if a.get("Type")=="UTPathNode":
        for pth in (a.get("Properties",{}).get("Paths") or []):
            s=pth["Start"]["ObjectName"].split(".")[-1].rstrip("\x27")
            e=pth["End"]["ObjectName"].split(".")[-1].rstrip("\x27")
            edges.append((s,e,pth.get("ReachFlags"),pth.get("CollisionRadius"),pth.get("CollisionHeight"),pth.get("Spec")))
print("edges:",len(edges),"specnull:",sum(1 for e in edges if e[5] is None))
import collections as C
print("reachflags:",C.Counter(e[2] for e in edges))
# right-side (X>0) nodes in the crossing band y in [-9000, 11000]
sel=[(n,p) for n,p in pos.items() if p[0]>1500 and -9000<p[1]<11000]
sel.sort(key=lambda t:-t[1][1])
print("== right-side nodes (x>1500) y desc ==")
for n,p in sel: print("%-16s %8.0f %8.0f %7.0f"%(n,*p))
