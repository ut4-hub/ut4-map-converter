import json,glob,os,sys,re,collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
import mapsrc
roots=sys.argv[1:]
seen={}
for r in roots:
    for f in glob.glob(r+"/*/map.json")+glob.glob(r+"/*/mapsrc/map.json"):
        m=f.split("/")[-2] if not f.endswith("/mapsrc/map.json") else f.split("/")[-3]
        seen.setdefault(m,f)
print("MAPS",len(seen))
tot=collections.Counter()
for m,f in sorted(seen.items()):
    try: j, acts = mapsrc.level_actors(os.path.dirname(f), warn=False)     # all three buckets: a heavy MatineeActor is in bsp.json.gz
    except Exception as e: print(m,"ERR"); continue
    acts=acts or []; byid={a.get("id"):a for a in acts}
    rows=[]
    for a in acts:
        if not str(a.get("class","")).endswith("MatineeActor"): continue
        p=a.get("props",{}); s=json.dumps(a)
        tracks=sorted(set(t.replace("InterpTrack","") for t in re.findall(r"InterpTrack[A-Z][A-Za-z]+",s)) - {"s"})
        tcls=collections.Counter()
        for g in p.get("GroupActorInfos") or []:
            for x in g.get("Actors") or []:
                if not x: continue
                t=byid.get(x.get("$ref")); c=str(t.get("class","?")).split(".")[-1] if t else "?"+str(x.get("$name","")).split("'")[0]
                tcls[c]+=1
        cam=all(c.startswith("CameraActor") or c in("CineCameraActor",) for c in tcls) and tcls
        kind="camera" if cam else ("unbound" if not tcls else "actors")
        mode=("loop " if p.get("bLooping") else "")+("onload" if p.get("bPlayOnLevelLoad") else "triggered")
        rows.append((kind,a.get("name"),dict(tcls),tracks,mode)); tot[kind]+=1
    if rows:
        print(m, len(rows))
        for r in rows:
            if r[0]!="camera": print("   ",r)
        nc=sum(1 for r in rows if r[0]=="camera")
        if nc: print("    camera-only x%d"%nc)
print("TOTAL",dict(tot))
