import json, re, collections, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
types = collections.Counter(e.get("Type","") for e in d)
print("TOTAL exports:", len(d))
for t,c in types.most_common(25):
    print("  %5d  %s" % (c, t))

# static mesh package prefixes
by_actor_comp = {}
for c in d:
    o = c.get("Outer")
    if isinstance(o, dict):
        m = re.search(r"PersistentLevel\.([^.']+)'", o.get("ObjectName",""))
        if m: by_actor_comp[(m.group(1), c.get("Name",""))] = c

def comp_of(actor, sub):
    props = actor.get("Properties",{}) or {}
    for k,ref in props.items():
        if isinstance(ref,dict) and "ObjectPath" in ref and sub.lower() in ref.get("ObjectName","").lower():
            mi=re.search(r"\.(\d+)$",ref["ObjectPath"])
            if mi:
                i=int(mi.group(1))
                if 0<=i<len(d): return d[i]
    for (an,cn),c in by_actor_comp.items():
        if an==actor.get("Name") and sub.lower() in c.get("Type","").lower(): return c
    return None

pref = collections.Counter()
nmesh=0
for e in d:
    if e.get("Type")=="StaticMeshActor":
        c=comp_of(e,"StaticMeshComponent")
        if not c: pref["<no-comp>"]+=1; continue
        sm=(c.get("Properties",{}) or {}).get("StaticMesh")
        if not sm or not isinstance(sm,dict): pref["<no-mesh>"]+=1; continue
        op=re.sub(r"\.\d+$","",sm.get("ObjectPath",""))
        # top 3 path segments
        seg="/".join(op.split("/")[:4])
        pref[seg]+=1
        nmesh+=1
print("\nStaticMeshActor mesh package prefixes (top 20 of %d meshed):" % nmesh)
for p,c in pref.most_common(20):
    print("  %4d  %s" % (c,p))
