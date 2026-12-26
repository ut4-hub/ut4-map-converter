#!/usr/bin/env python3
"""burndown.py: one row per Flag Run map, generated from the records (run through burndown.sh, on the batch host).

stdin: JSON {"state": the publisher's ~/.ut4-publish-59.json, "queues": {"<host/slot>": {"running": text, "queue": text}}}
Reads  work-mapport/{ready,batch59/{claims,checkq,list.txt,results.tsv,blitz_next.tsv}}, the per-map status files, maps59/.
Writes work-mapport/batch59/burndown.tsv (map, state, next step, host, blocker, evidence missing) and prints the counts.

blitz_next.tsv (kept by hand): <map> TAB <next step> TAB <host/owner> TAB <blocker>; for steps no queue knows (a review, a
parked map).  It only fills the next step of a map that has none; a map with neither is printed as NO NEXT STEP.
"""
import sys, os, re, json, glob, collections, time
D = os.environ.get("MAPPORT_DATA", "/mnt/nvme/ut4/mapport"); W = D + "/work-mapport"; B = W + "/batch59"; PUB = "/mnt/nvme/ut4/maps59"
TEST_ONLY = {"FR-Blackstone-stock"}                 # a stock map converted as a test, never released
inp = json.load(sys.stdin); st = inp["state"]
def rd(p):
    try: return open(p, encoding="utf-8", errors="replace").read()
    except OSError: return ""
maps = sorted(d for d in os.listdir(D + "/mapsrc-out") if d.startswith("FR-"))
q = {}                                              # map -> (host, position (0 = running), kind)
for host, v in inp["queues"].items():
    for i, l in enumerate([v.get("running") or ""] + (v.get("queue") or "").splitlines()):
        if l.lstrip().startswith("#"): continue
        x = re.search(r"(?:reconvert_map\.sh |^\S*Z START )(FR-[^ >\n]+)", l)
        if x: q.setdefault(x[1], (host, i, "repair" if "MODE=repair" in l else "check legs" if "MODE=finish" in l else "rebuild"))
listed = rd(B + "/list.txt").split(); built = {l.split("\t")[0] for l in rd(B + "/results.tsv").splitlines()}
hand = {}
for l in rd(B + "/blitz_next.tsv").splitlines():
    f = l.split("\t")
    if len(f) >= 3 and not l.startswith("#"): hand[f[0]] = (f[1], f[2], f[3] if len(f) > 3 else "")
arch = {o: {re.sub(r"-Recovered.*", "", f) for f in os.listdir("%s/%s" % (PUB, o))} for o in ("linux", "mac", "win") if os.path.isdir("%s/%s" % (PUB, o))}
rows, cnt, est = [], collections.Counter(), collections.Counter()
for m in maps:
    try: r = json.load(open("%s/ready/%s.json" % (W, m)))
    except Exception: r = None
    hold = rd("%s/claims/%s/hold" % (B, m)).split("\n")[0]; s = (r or {}).get("status"); why = str((r or {}).get("reason") or "")
    pub = [o for o in ("linux", "mac", "win") if m in arch.get(o, ())]; lin = ((r or {}).get("paks") or {}).get("linux") or {}
    same = st.get("pak:%s:linux" % m) == lin.get("sha256") and bool(lin)
    miss = []                                       # evidence the record gates will ask for
    if r and s != "failed":
        x = re.findall(r"^KILLZ-CHECK (\w+)", rd("%s/%s_killz.txt" % (W, m)), re.M); miss += [] if x and x[-1] == "OK" else ["killz"]
        x = re.findall(r"^VOLUME-BODIES (\w+)", rd("%s/%s_rebuildvols.txt" % (W, m)), re.M); miss += [] if x and x[-1] in ("OK", "INFO") else ["volumes"]
        x = re.search(r"STAIR-DECONFLICT slices=(\d+)( drop=False)?", rd("%s/%s_bsptex.txt" % (W, m))); miss += ["stairs"] if x and x[1] != "0" and not x[2] else []
        for k, f in (("killz", "killz_ok"), ("volumes", "volumes_ok"), ("stairs", "stair_ok")):
            if k in miss and any(l.startswith(m + "\t") and l.split("\t")[1] in ("*", lin.get("sha256")) for l in rd("%s/%s.tsv" % (B, f)).splitlines()): miss.remove(k)
        if "unhandled actor class" in rd("%s/claims/%s/buildwarn" % (B, m)): miss.append("actors")
    if m in TEST_ONLY: state, nxt, host, blk = "not for release", "-", "-", "stock map, converter test"
    else:
        blk = hold
        if len(pub) == 3 and s == "ready" and same and not hold: state = "DONE"
        elif s == "ready" and not hold: state = "ready, publishing" + ("" if same else " (new pak)")
        elif pub and hold.startswith("WAIT"): state = "published, being repaired"
        elif pub and s == "ready": state = "published, held"
        elif s == "failed": state = "failed"
        elif s == "pending": state = "pending" + (" (held)" if hold else "")
        elif os.path.isdir("%s/claims/%s" % (B, m)): state = "building"
        else: state = "not started"
        if state == "DONE": nxt, host = "-", "-"
        elif state.startswith("ready"): nxt, host = "publish " + "/".join(o for o in ("linux", "mac", "win") if o not in pub or not same), "publisher"
        elif m in q: h, i, k = q[m]; nxt, host = k + (" (running)" if i == 0 else ""), "%s #%d" % (h, i)
        elif os.path.exists("%s/checkq/%s" % (B, m)): nxt, host = "client check", "check loops"
        elif state == "building": nxt, host = "first build (running)", rd("%s/claims/%s/owner" % (B, m)).split("\n")[0][:40]
        elif state == "not started" and m in listed: nxt, host = "first build", "batch workers"
        elif m in hand: nxt, host, blk = hand[m][0], hand[m][1], hand[m][2] or hold
        else: nxt, host = "NO NEXT STEP", "-"
        if not blk and s in ("pending", "failed"): blk = why[:160]
    rows.append((m, state, nxt, host, re.sub(r"\s+", " ", blk)[:200], ",".join(miss))); cnt[state] += 1; est[re.sub(r" #.*", "", nxt)] += 1
with open(B + "/burndown.tsv.tmp", "w", encoding="utf-8") as f:
    f.write("# generated %s by burndown.py\n# map\tstate\tnext step\thost\tblocker\tevidence missing\n" % time.strftime("%FT%TZ", time.gmtime()))
    for x in rows: f.write("\t".join(x) + "\n")
os.replace(B + "/burndown.tsv.tmp", B + "/burndown.tsv")
print("maps %d" % len(rows)); print("state:", ", ".join("%s %d" % x for x in cnt.most_common())); print("next:", ", ".join("%s %d" % x for x in est.most_common()))
for x in rows:
    if x[2] == "NO NEXT STEP": print("NO NEXT STEP  %-28s %-22s missing=%-24s %s" % (x[0], x[1], x[5], x[4][:110]))
