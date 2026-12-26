import json,math
d=json.load(open((__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json"))
by_name={}
for e in d: by_name.setdefault(e.get("Name"),[]).append(e)
bv=set(a["Name"] for a in d if a.get("Type")=="BlockingVolume")
# corridor: right-side stair route to door22
BOX=(1000,4700,-5000,1000,-60,2200)
def rot_pt(pitch,yaw,roll,x,y,z):
    if not (pitch or yaw or roll): return x,y,z
    yaw=math.radians(yaw);pitch=math.radians(pitch);roll=math.radians(roll)
    cy,sy=math.cos(yaw),math.sin(yaw);cp,sp=math.cos(pitch),math.sin(pitch);cr,sr=math.cos(roll),math.sin(roll)
    x1,y1,z1=x, y*cr-z*sr, y*sr+z*cr
    x2,z2=x1*cp+z1*sp, -x1*sp+z1*cp
    return x2*cy-y1*sy, x2*sy+y1*cy, z2
def aabbs(bs,P):
    L=P.get("RelativeLocation",{}) or {};S=P.get("RelativeScale3D",{}) or {};R=P.get("RelativeRotation",{}) or {}
    out=[]
    ag=(bs.get("Properties") or {}).get("AggGeom") or {}
    for ce in (ag.get("ConvexElems") or []):
        vs=ce.get("VertexData") or []
        if not vs: continue
        w=[]
        for v in vs:
            x,y,z=v["X"]*S.get("X",1),v["Y"]*S.get("Y",1),v["Z"]*S.get("Z",1)
            x,y,z=rot_pt(R.get("Pitch",0),R.get("Yaw",0),R.get("Roll",0),x,y,z)
            w.append((x+L.get("X",0),y+L.get("Y",0),z+L.get("Z",0)))
        xs=[p[0] for p in w];ys=[p[1] for p in w];zs=[p[2] for p in w]
        out.append((min(xs),max(xs),min(ys),max(ys),min(zs),max(zs)))
    return out
def hits(bb):
    x0,x1,y0,y1,z0,z1=bb
    return x1>BOX[0] and x0<BOX[1] and y1>BOX[2] and y0<BOX[3] and z1>BOX[4] and z0<BOX[5]
for a in d:
    if a.get("Type")!="BrushComponent" or a.get("Outer") not in bv: continue
    P=a.get("Properties",{}) or {}
    ref=(P.get("BrushBodySetup") or {})
    if not ref.get("ObjectPath"): continue
    idx=int(ref["ObjectPath"].rsplit(".",1)[1])
    bsname=ref.get("ObjectName","").split(".")[-1].rstrip("\x27")
    first=(by_name.get(bsname) or [None])[0]
    correct=d[idx]
    wrong_bbs=[b for b in aabbs(first,P) if hits(b)]
    right_bbs=[b for b in aabbs(correct,P) if hits(b)]
    if wrong_bbs or right_bbs:
        tag="MISMATCH" if first is not correct else "ok"
        print("== %s %s"%(a.get("Outer"),tag))
        for b in wrong_bbs: print("  SHIPPED X[%7.0f,%7.0f] Y[%8.0f,%8.0f] Z[%6.0f,%6.0f]"%b)
        for b in right_bbs: print("  BAKED   X[%7.0f,%7.0f] Y[%8.0f,%8.0f] Z[%6.0f,%6.0f]"%b)
