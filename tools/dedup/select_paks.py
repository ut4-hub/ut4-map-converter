#!/usr/bin/env python3
"""select_paks.py (run in the data dir)   - one 5.9 map pak per map and platform out of the paks-<host>.tsv listings
(bytes <TAB> mtime <TAB> path).  The copy with the published asset's size (rel-<plat>.tsv) wins; test copies are skipped.
Writes sel-<host>.txt."""
import glob,re,collections,json,time
rows=[]
for f in glob.glob('paks-*.tsv'):
    h=f[5:-4]
    for l in open(f):
        s,t,p=l.rstrip('\n').split('\t'); rows.append((h,int(s),float(t),p))
pub={}
for plat,key in (('linux','Linux'),('mac','Mac'),('win','Windows')):
    for l in open('rel-%s.tsv'%plat):
        n,s,d=l.rstrip('\n').split('\t')
        if n.endswith('.pak'): pub[n]=(int(s),d,key)
start=time.mktime((2026,12,24,0,0,0,0,0,0))
rx=re.compile(r'^(.+?)(-Recovered)?-(Linux|Mac|Windows)NoEditor\.pak$')
cand=collections.defaultdict(list)
for h,s,t,p in rows:
    n=p.rsplit('/',1)[1]; m=rx.match(n)
    if not m or re.match(r'(T-|FR-T\d+-|pub-|UnrealTournament-|\._|CTRL-)',n): continue
    if re.search(r'/(ue58|ue584|ut4-archive|utcc/paks|base415|pvold-in|\.old|test-mac)/|backup|graphcmp|TESTONLY|/morbias/',p): continue
    mp,rec,plat=m.groups()
    if t<start: continue
    if plat=='Windows' and not rec and not re.search(r'/(maps59|win64|handoff)',p): continue
    if re.search(r'/maps59/',p): pr=0
    elif re.search(r'/recovered/[^/]+/paks/',p) and '/view/' not in p: pr=1
    elif '/handoff/' in p: pr=2
    elif '/view/' not in p: pr=3
    else: pr=4
    isp=0 if pub.get(n,(None,))[0]==s else 1
    cand[(mp,plat)].append((isp,pr,-t,h,p,s,n))
by=collections.defaultdict(list)
for k,v in cand.items():
    best=min(v); by[best[3]].append(best[4])
for h,l in by.items(): open('sel-%s.txt'%h,'w').write('\n'.join(l)+'\n')
print({h:len(l) for h,l in by.items()})
