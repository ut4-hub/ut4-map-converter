import json,math,sys
d=json.load(open((__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json"))
CX,CY=2400,-10200
def near(p,r=2500):
    return p and abs(p["X"]-CX)<r and abs(p["Y"]-CY)<r
print("== SMAs near far-right door (r=2500) ==")
for a in d:
    if a.get("Type")=="StaticMeshActor":
        for c in d:
            if c.get("Outer")==a["Name"] and c.get("Type")=="StaticMeshComponent":
                p=c.get("Properties",{})
                l=p.get("RelativeLocation")
                if near(l):
                    sm=p.get("StaticMesh",{})
                    smn=sm.get("ObjectName","?").split(".")[-1].rstrip("\x27") if isinstance(sm,dict) else "?"
                    print("%-36s %-34s (%7.0f,%8.0f,%6.0f) rot=%s scale=%s"%(a["Name"],smn,l["X"],l["Y"],l["Z"],p.get("RelativeRotation",{}).get("Yaw",0),p.get("RelativeScale3D","")))
print("== BlockingVolumes near (r=3000) ==")
for a in d:
    if a.get("Type")=="BlockingVolume":
        for c in d:
            if c.get("Outer")==a["Name"] and c.get("Type")=="BrushComponent":
                l=c.get("Properties",{}).get("RelativeLocation") or {"X":0,"Y":0,"Z":0}
                if abs(l["X"]-CX)<3000 and abs(l["Y"]-CY)<3000:
                    print(a["Name"],l)
