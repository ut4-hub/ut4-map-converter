# bsp_tri_loss.py <workdir>: per built map, the triangles the BSP leg dropped = triangles of the dump level model (finite) - the leg's "total tris" (<Map>_bsptex.txt). Offline, read-only.
import json,sys,os,glob,re,math
W=sys.argv[1]
def fin(p): return all(math.isfinite(c) and abs(c)<=1e6 for c in p)
for st in sorted(glob.glob(W+"/*_bsptex.txt")):
    M=os.path.basename(st)[:-len("_bsptex.txt")]
    t=open(st,errors="replace").read()
    mt=re.search(r"total tris=(\d+)",t); ms=re.search(r"STAIR-DECONFLICT slices=(\d+)",t); two="twosided=True" in t
    if not mt: print(M,"NO-TOTAL",sep="\t"); continue
    aj=W+"/"+M+"-actors.json"
    if not os.path.exists(aj): print(M,"NO-JSON",sep="\t"); continue
    try:
        J=json.load(open(aj,encoding="utf-8"))
    except Exception as ex: print(M,"JSON-ERR",sep="\t"); continue
    ms_=[e for e in J if e.get("Type")=="Model" and (e.get("VertexBuffer") or {}).get("Vertices")]
    if not ms_: print(M,"NO-MODEL",sep="\t"); continue
    wm=max(ms_,key=lambda e:len(e["VertexBuffer"]["Vertices"]))
    V=wm["VertexBuffer"]["Vertices"]; off=0; exp=0; nan=0; misal=0; flat=0
    for nd in wm["Nodes"]:
        n=nd["NumVertices"]
        if nd.get("iVertexIndex",off)!=off: misal+=1
        if n>=3:
            ps=[(V[off+k]["Position"]["X"],V[off+k]["Position"]["Y"],V[off+k]["Position"]["Z"]) for k in range(n)] if off+n<=len(V) else None
            if ps is None or not all(fin(p) for p in ps): nan+=n-2
            else: exp+=n-2
        off+=n
    tot=int(mt.group(1)); 
    if two: tot//=2
    print(M,"slices=%s"%(ms.group(1) if ms else "NA"),"dump_tris=%d"%exp,"built_tris=%d"%tot,"lost=%d"%(exp-tot),"nonfinite_tris=%d"%nan,"models_with_verts=%d"%len(ms_),"sumNumVerts=%d verts=%d"%(off,len(V)),"ivtx_mismatch=%d"%misal,"mtime=%s"%__import__("time").strftime("%m-%dT%H:%M",__import__("time").gmtime(os.path.getmtime(st))),sep="\t")
    sys.stdout.flush()
