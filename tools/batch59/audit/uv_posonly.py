import re,glob,os,sys,collections
W=sys.argv[1]
tot=collections.Counter()
for f in sorted(glob.glob(W+"/*_meshuv.txt")):
    M=os.path.basename(f)[:-11]
    rest={}
    for l in open(f,errors="replace"):
        if l.startswith("uv-restore ") and "FAILED" not in l:
            mm=re.search(r"lightmap_index=(\d+).*corners=(\d+) by_pos_only=(\d+)",l); rest[l.split()[1]]=(int(mm.group(1)),int(mm.group(2)),int(mm.group(3)))
    ov=collections.Counter()
    try:
        for l in open(W+"/"+M+"_lightmass.log",errors="replace"):
            if "overlapping UVs" in l or "wrapping UVs" in l:
                mm=re.search(r"\.([A-Za-z0-9_\-]+) Object has",l)
                if mm: ov[re.sub(r"_N$","",mm.group(1))]+=1
    except Exception: pass
    pos={n:v for n,v in rest.items() if v[2]>0.02*v[1]}
    clean={n:v for n,v in rest.items() if n not in pos}
    o_pos=sum(ov[n] for n in pos); o_clean=sum(ov[n] for n in clean); o_all=sum(ov.values())
    tot["maps"]+=1; tot["pos"]+=len(pos); tot["opos"]+=o_pos; tot["oclean"]+=o_clean; tot["oall"]+=o_all; tot["clean"]+=len(clean)
    print("%-24s restored=%-3d by_position(>2%%)=%-3d uvwarn_all=%-4d on_by_position=%-4d on_clean_restored=%-3d %s"%(M,len(rest),len(pos),o_all,o_pos,o_clean," ".join("%s(%d/%d,w=%d)"%(n,v[2],v[1],ov[n]) for n,v in sorted(pos.items(),key=lambda x:-ov[x[0]])[:5])))
print(dict(tot))
