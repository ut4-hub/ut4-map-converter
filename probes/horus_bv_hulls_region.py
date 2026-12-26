import json,math
d=json.load(open((__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json"))
byname={}
for a in d: byname.setdefault(a.get("Name",""),[]).append(a)
def get_comp(bvname,typ):
    for c in d:
        if c.get("Outer")==bvname and c.get("Type")==typ: return c
def hulls_of(bvname):
    bc=get_comp(bvname,"BrushComponent")
    if not bc: return None,None,None
    p=bc.get("Properties",{})
    loc=p.get("RelativeLocation",{"X":0,"Y":0,"Z":0})
    rot=p.get("RelativeRotation",{"Pitch":0,"Yaw":0,"Roll":0})
    scl=p.get("RelativeScale3D",{"X":1,"Y":1,"Z":1})
    bs_ref=p.get("BrushBodySetup",{}).get("ObjectName","")
    bsname=bs_ref.split(".")[-1].rstrip("\x27")
    bs=None
    for c in d:
        if c.get("Type")=="BodySetup" and c.get("Name")==bsname and c.get("Outer")=="BrushComponent0":
            # ambiguous outer; match by full path in ref instead
            pass
    # find bodysetup by name + check its ObjectPath via ref index
    cands=[c for c in d if c.get("Type")=="BodySetup" and c.get("Name")==bsname]
    return loc,(rot,scl),cands
import sys
suspects=["BoxBrush49","BoxBrush50","BoxBrush749","BoxBrush48_1","BoxBrush692_12","BoxBrush760_17","BoxBrush804_5","BoxBrush802_15"]
def xform(v,loc,rot,scl):
    x,y,z=v["X"]*scl["X"],v["Y"]*scl["Y"],v["Z"]*scl["Z"]
    yaw=math.radians(rot.get("Yaw",0));pitch=math.radians(rot.get("Pitch",0));roll=math.radians(rot.get("Roll",0))
    # apply roll(X), pitch(Y), yaw(Z) UE order
    cy,sy=math.cos(yaw),math.sin(yaw)
    cp,sp=math.cos(pitch),math.sin(pitch)
    cr,sr=math.cos(roll),math.sin(roll)
    # UE rotation matrix (yaw*pitch*roll)
    x1,y1,z1=x, y*cr - z*sr, y*sr + z*cr
    x2,z2 = x1*cp + z1*sp, -x1*sp + z1*cp
    y2=y1
    x3,y3 = x2*cy - y2*sy, x2*sy + y2*cy
    return x3+loc["X"], y3+loc["Y"], z2+loc["Z"]
for s in suspects:
    loc,rs,cands=hulls_of(s)
    if not cands: print(s,"NO BODYSETUP CANDS"); continue
    rot,scl=rs
    for bs in cands:
        agg=bs.get("Properties",{}).get("AggGeom",{})
        cvx=agg.get("ConvexElems",[]) if isinstance(agg,dict) else []
        for i,ce in enumerate(cvx):
            vd=ce.get("VertexData",[])
            if not vd: print(s,bs["Name"],"hull",i,"EMPTY"); continue
            w=[xform(v,loc,rot,scl) for v in vd]
            xs=[q[0] for q in w];ys=[q[1] for q in w];zs=[q[2] for q in w]
            print("%-14s %-14s hull%d nv=%2d X[%7.0f,%7.0f] Y[%8.0f,%8.0f] Z[%6.0f,%6.0f]"%(s,bs["Name"],i,len(vd),min(xs),max(xs),min(ys),max(ys),min(zs),max(zs)))
