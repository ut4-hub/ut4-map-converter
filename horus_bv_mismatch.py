import json,math
d=json.load(open((__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json"))
by_name={}
for e in d: by_name.setdefault(e.get("Name"),[]).append(e)
bv=set(a["Name"] for a in d if a.get("Type")=="BlockingVolume")
def hull_aabb(bs,scl,loc):
    ag=(bs.get("Properties") or {}).get("AggGeom") or {}
    out=[]
    for ce in (ag.get("ConvexElems") or []):
        vs=ce.get("VertexData") or []
        if not vs: continue
        xs=[v["X"]*scl.get("X",1)+loc.get("X",0) for v in vs]
        ys=[v["Y"]*scl.get("Y",1)+loc.get("Y",0) for v in vs]
        zs=[v["Z"]*scl.get("Z",1)+loc.get("Z",0) for v in vs]
        out.append((min(xs),max(xs),min(ys),max(ys),min(zs),max(zs)))
    return out
bad=0;tot=0
for a in d:
    if a.get("Type")!="BrushComponent" or a.get("Outer") not in bv: continue
    P=a.get("Properties",{}) or {}
    ref=(P.get("BrushBodySetup") or {}).get("ObjectPath","")
    if not ref: print("NOREF",a.get("Outer")); continue
    idx=int(ref.rsplit(".",1)[1])
    correct=d[idx]
    bsname=(P.get("BrushBodySetup") or {}).get("ObjectName","").split(".")[-1].rstrip("\x27")
    first=(by_name.get(bsname) or [None])[0]
    tot+=1
    if first is not correct:
        bad+=1
        loc=P.get("RelativeLocation",{}) or {}; scl=P.get("RelativeScale3D",{}) or {}
        wrong=hull_aabb(first,scl,loc); right=hull_aabb(correct,scl,loc)
        print("WRONG-HULL %-18s at(%6.0f,%8.0f,%6.0f) name=%s"%(a.get("Outer"),loc.get("X",0),loc.get("Y",0),loc.get("Z",0),bsname))
        for w in wrong[:3]: print("   got  X[%7.0f,%7.0f] Y[%8.0f,%8.0f] Z[%6.0f,%6.0f]"%w)
        for r in right[:3]: print("   want X[%7.0f,%7.0f] Y[%8.0f,%8.0f] Z[%6.0f,%6.0f]"%r)
print("TOTAL BV comps",tot,"WRONG",bad)
