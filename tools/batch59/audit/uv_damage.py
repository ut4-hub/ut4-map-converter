import re,glob,os,sys,json,hashlib
W,roots,C,SNAP,only=sys.argv[1],sys.argv[2].split(":"),sys.argv[3],sys.argv[4],sys.argv[5:]
def sha(p):
    try: return hashlib.sha1(open(p,"rb").read()).hexdigest()[:12]
    except Exception: return "-"
seen={}
for f in sorted(glob.glob(W+"/*_meshuv.txt")):
    M=os.path.basename(f)[:-11]
    md=None
    for r in roots:
        if glob.glob(r+"/"+M+"/bundle/meshes/*.json"): md=r+"/"+M+"/bundle/meshes"; break
    if not md: continue
    tg={}
    for jf in glob.glob(md+"/*.json"):
        try: j=json.load(open(jf)); tg[j["target"].rsplit("/",1)[-1]]=j["target"]
        except Exception: pass
    for l in open(f,errors="replace"):
        if l.startswith("uv-restore ") and "FAILED" not in l:
            mm=re.search(r"corners=(\d+) by_pos_only=(\d+)",l); n=l.split()[1]
            if int(mm.group(2))>0.02*int(mm.group(1)) and n in tg:
                seen.setdefault(tg[n],[]).append(M)
for t,ms in sorted(seen.items()):
    rel=t[6:]+".uasset"; print("%s\t%s\t%s\t%s\t%s"%(t,",".join(ms),sha(C+"/"+rel),sha(SNAP+"/"+rel) if SNAP!="-" else "?",os.path.exists(C+"/"+rel[:-7]+"_N.uasset")))
