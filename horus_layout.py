import json,sys,math,collections
d=json.load(open((__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-actors.json"))
byname=collections.defaultdict(list)
for a in d: byname[a.get("Name","")].append(a)
def comps_of(actor_name):
    return [a for a in d if a.get("Outer")==actor_name]
def rootloc(actor_name):
    # find any component outered to actor with RelativeLocation
    best=None
    for c in comps_of(actor_name):
        p=c.get("Properties",{})
        if "RelativeLocation" in p:
            # prefer capsule/scene root names
            if c.get("Name") in ("CollisionCapsule","Capsule","SceneRoot","Root","StaticMeshComponent0","BrushComponent0","CollisionCylinder"):
                return p["RelativeLocation"], c
            if best is None: best=(p["RelativeLocation"],c)
    return best if best else (None,None)

print("== PLAYER STARTS ==")
for a in d:
    if a.get("Type")=="UTTeamPlayerStart":
        l,c=rootloc(a["Name"])
        rot=c.get("Properties",{}).get("RelativeRotation") if c else None
        print(a["Name"], "team",a.get("Properties",{}).get("TeamNum"), l, rot)
print("== FLAG BASES ==")
for n in ("UTBlueFlagBase3","UTRedFlagBase3"):
    l,c=rootloc(n); print(n,l)
print("== GAME VOLUMES ==")
for a in d:
    if a.get("Type")=="UTGameVolume":
        l,c=rootloc(a["Name"])
        print(a["Name"], a.get("Properties",{}).get("VolumeName"), l)
print("== PATHNODE BBOX ==")
xs=[];ys=[];zs=[];nodes=[]
for a in d:
    if a.get("Type")=="UTPathNode":
        l,c=rootloc(a["Name"])
        if l: nodes.append((a["Name"],l)); xs.append(l["X"]);ys.append(l["Y"]);zs.append(l["Z"])
print(len(nodes),"nodes; X",min(xs),max(xs),"Y",min(ys),max(ys),"Z",min(zs),max(zs))
print("== STAIR MESH ACTORS ==")
for a in d:
    if a.get("Type")=="StaticMeshActor":
        for c in comps_of(a["Name"]):
            p=c.get("Properties",{})
            sm=str(p.get("StaticMesh",{}).get("ObjectName","")) if isinstance(p.get("StaticMesh"),dict) else ""
            if "Stair" in sm or "Ramp" in sm or "Step" in sm:
                print(a["Name"], sm.split(".")[-1].rstrip("\x27"), p.get("RelativeLocation"), p.get("RelativeRotation"), p.get("RelativeScale3D"))
