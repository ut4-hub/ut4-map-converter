import re,glob,os,sys,subprocess,time
B=sys.argv[1]; W=B+"/work-mapport"; R=B+"/recovered"; H="/mnt/ut4-ddc/handoff"
sc=W+"/nav_links_check.py"
def chk(f,ck=False):
    if not f or not os.path.isfile(f): return "-"
    o=subprocess.run([sys.executable,sc,f]+(["--cooked"] if ck else []),capture_output=True,text=True).stdout
    g=lambda k:(re.search(k+r"=(\d+)",o) or [0,"?"])[1]
    p=re.search(r"reached (\d+) %",o)
    return "t%s/p%s/l%s r%s"%(g("team_links"),g("pad_links"),g("lift_links"),p[1] if p else "?")
T=lambda f: time.strftime("%d%H:%M",time.gmtime(os.path.getmtime(f))) if f and os.path.isfile(f) else "-"
for n in sorted(glob.glob(W+"/*_naved.txt")):
    t=open(n,errors="replace").read(); m=os.path.basename(n)[:-10]
    s=[l for l in t.splitlines() if l.startswith("NAV-SPECS before save")]
    if not s: continue
    s=s[-1]; g=lambda k:(re.search(k+r"=(\d+)",s) or [0,"0"])[1]
    wait="waiting" in t
    c=glob.glob("%s/%s/cooked/Linux*/UnrealTournament/Content/RecoveredMaps/%s.umap"%(R,m,m)); c=c[0] if c else ""
    h=glob.glob("%s/%s/Content/**/%s.umap"%(H,m,m),recursive=True); h=h[0] if h else ""
    r="%s/%s/%s.umap"%(R,m,m); l=B+"/Content/RecoveredMaps/%s.umap"%m
    print("\t".join([m,"wait" if wait else "nowait",T(n),"log t%s/p%s/l%s"%(g("_Team"),g("_JumpPad"),g("_Lift")),"live "+T(l)+" "+chk(l),"rec "+T(r)+" "+chk(r),"cook "+T(c)+" "+chk(c,1),"hand "+T(h)+" "+chk(h)]),flush=True)
