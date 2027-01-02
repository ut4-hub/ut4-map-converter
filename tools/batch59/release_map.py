#!/usr/bin/env python3
"""release_map.py <Map> [--do] [--looked "<verdict on the build findings / darkness>"] [--drop-ok "<why a failed drop is fine>"]

One place for "client check + drop passed -> hold off, record ready".  It refuses unless, for the pak that is on disk NOW:
  - the newest check row (either loop) is PASS or WARN, missing=0, and was written after the pak;
  - dropq.log has a run of this very pak with VOLUME-CLIENT OK and every pawn alive and in place at the three lowest author nodes;
  - a bot match of this very pak exists (headless.tsv, the rows pulled from the other hosts, or the client's botmatch file); no usable navigation always blocks, any other
    failure needs --bots "<why it is no map fault>" (2026-12-25: Theatre was released over FAIL, Diesel without any match);
  - build findings (buildwarn, a WARN verdict) were looked at: --looked says what was found.
A stair_ok.tsv line bound to an older pak is renewed when the level kept its geometry (repair: the status file says so).
Without --do it only prints the verdict.  ready_record.py's own gates still apply afterwards.
"""
import sys, os, re, json, glob, hashlib, subprocess, time, argparse
ap = argparse.ArgumentParser(); ap.add_argument("map"); ap.add_argument("--do", action="store_true"); ap.add_argument("--nav-ok", help="why an unfinished path graph is fine (e.g. the original has none either)"); ap.add_argument("--rows", action="store_true", help="stdin has the check rows of the other loop"); ap.add_argument("--bots", help="why a bot match that is not OK is no map fault (never accepted for no-route)"); ap.add_argument("--looked"); ap.add_argument("--drop-ok", dest="drop_ok"); ap.add_argument("--walk-ok", dest="walk_ok"); ap.add_argument("--met")
ap.add_argument("--exception", help="reason for the written publish exception (only for a pak named in exception_named.tsv)"); ap.add_argument("--killz-ok", help="why a kill-height check that is UNSURE is fine for exactly this pak (written to killz_ok.tsv as KILLZ-REACH ACCEPTED with the pak sha; never covers FAIL)"); ap.add_argument("--text", help="the release text that goes out (its sentences)"); ap.add_argument("--nologic-ok", dest="nologic_ok", help="why actors that stand without their function (accounting.json built_without_logic) need no sentence"); ap.add_argument("--standin-ok", help="why no stand-in sentence is needed although the share is 5 percent or more (the look decides)"); ap.add_argument("--gate-ok", action="append", default=[], help='one waived gate with its written reason, e.g. "G7=author\'s own volume, 100 percent both ways" (repeatable; only a gate that is not PASS)'); a = ap.parse_args(); M = a.map; D = os.environ.get("MAPPORT_DATA", "/mnt/nvme/ut4/mapport"); W = D + "/work-mapport"; B = W + "/batch59"
P = "%s/recovered/%s/paks/%s-Recovered-LinuxNoEditor.pak" % (D, M, M); raw = open(P, "rb").read(); sha = hashlib.sha256(raw).hexdigest(); md5 = hashlib.md5(raw).hexdigest(); del raw
rec = json.load(open("%s/ready/%s.json" % (W, M))); bad = []; note = []
def rd(p):
    try: return open(p, encoding="utf-8", errors="replace").read()
    except OSError: return ""
if ((rec.get("paks") or {}).get("linux") or {}).get("sha256") != sha: bad.append("the record is about another pak")
if os.path.exists(P + ".collision-not-judged"): bad.append("the collision guard could not judge this pak (marker %s.collision-not-judged)" % os.path.basename(P))
# version_gate.tsv: "<from, utc>\t<why>\t<Map,Map freed>": nothing built after that moment goes out while the converter version is unproven
for g in (l.split("\t") for l in rd(B + "/version_gate.tsv").splitlines() if l.strip() and l[0] != "#"):
    if time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(os.path.getmtime(P))) >= g[0] and M not in (g[2].split(",") if len(g) > 2 else []): bad.append("version gate: " + (g[1] if len(g) > 1 else "converter version not proven"))
N3 = set(rd(D + "/batch59check-n3/results.tsv").splitlines()); l_n3 = lambda r: "\t".join(r) in N3
rows = [l.split("\t") for l in rd(D + "/batch59check-n3/results.tsv").splitlines() if l.startswith(M + "\t")]
if a.rows: rows += [l.split("\t") for l in sys.stdin.read().splitlines() if l.startswith(M + "\t")]          # the other loop's rows
# the other loop's results.tsv, as the batch host keeps a copy of it (p3stats.cache, pushed by that host's watch.sh): a look done there is seen without the caller piping the rows in
for cf in glob.glob(B + "/auto/p3stats.cache/*.tsv"): rows += [l.split("\t") for l in rd(cf).splitlines() if l.startswith(M + "\t") and l not in N3]
# only the rows of a CLIENT CHECK (verdict PASS/WARN/FAIL...) count here: a bot match row (status "botmatch", "-" in the verdict columns) neither passes nor blocks nor hides an older client check (FR-NightCity 2026-12-26)
rows = [r for r in rows if len(r) > 8 and r[1] != "-" and r[7] != "botmatch"]; rows.sort(key=lambda r: r[8]); pt = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(os.path.getmtime(P)))
r = rows[-1] if rows else None
if r: note.append("client check of %s on %s, pictures %s" % (r[8], r[11] if len(r) > 11 else "?", "batch59check%s/%s/view/" % ("-n3" if l_n3(r) else "", M)))
if not r or r[8] < pt: bad.append("no client check since the pak (%s)" % pt)
elif r[1] in ("PASS", "WARN") and r[3] not in ("0", "-") and any(x[:3] == [M, sha, r[3]] for x in (l.split("\t") for l in rd(B + "/missing_ok.tsv").splitlines()) if len(x) > 3 and x[3].strip()): note.append("missing=%s accepted for this pak (missing_ok.tsv)" % r[3])
elif r[1] not in ("PASS", "WARN") or r[3] not in ("0", "-"): bad.append("client check: %s missing=%s" % (r[1], r[3]))
bw = re.sub(r"HOLD: [^;]*(;|$)", "", rd("%s/claims/%s/buildwarn" % (B, M)).replace("\n", "; ")).strip("; ")
# the checker adds findings of its own (unhandled actor classes, default materials, darkness): they stand in the record's reason
x = re.search(r"build: (.*?)(?:; client exe|$)", str(rec.get("reason") or ""), re.S)
if x:
    _x = re.sub(r"HOLD: .*?(?=; [A-Za-z ]+(?:CHECK|HARD|material|gap)|$)", "", x[1], flags=re.S).strip("; ")
    bw = "; ".join(y for y in (bw, _x if _x and _x not in bw else "") if y)     # the claim's buildwarn stays (it was dropped: 'y not in bw' is false for bw itself; FR-Megapheus-v01 VOLUME-SET-CHECK FAIL was not shown)
# a HANDOFF text (the job's own staging failed once: an old script copy) is settled only when the hand-off folder is the level of exactly THIS pak (handoff_fresh.sh, which reads STAGED
# and LEVEL_SHA256); a really missing or older hand-off keeps the text and so blocks.  Both places: the claim's buildwarn and the record's own build findings (both are in bw).
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import handoff_clear
    _lv = rd(P + ".level_sha256").strip()[:64] or "-"
    _hf = os.path.join(os.environ.get("MAPPORT_HANDOFF", "/mnt/ut4-ddc/handoff"), M); _here = os.path.dirname(os.path.abspath(__file__))
    _fresh = next((q for q in (os.path.join(_here, "handoff_fresh.sh"), D + "/ut4-map-converter/handoff_fresh.sh", os.path.join(_here, "..", "..", "batch", "handoff_fresh.sh")) if os.path.exists(q)), "")
    # no release without the hand-off of exactly this pak: a failed staging leaves no text behind when the map already has a hold (15 maps released with none, 2027-01-02)
    _h = subprocess.run(["bash", _fresh, _hf, _lv, str(int(os.path.getmtime(P)))], capture_output=True, text=True, timeout=60) if _fresh else None
    if _h is None or _h.returncode != 0: bad.append("no current hand-off for Windows/Mac: " + (_h.stdout.strip()[:200] if _h else "handoff_fresh.sh not found"))
    bw, _hn = handoff_clear.clear(bw, _hf, _lv, os.path.getmtime(P),
                                  _fresh)
    if _hn: note.append(_hn)
    if len(_lv) != 64: bad.append("no level checksum beside this pak (%s.level_sha256): the Windows build takes its level from the record; write it from the build's level first" % os.path.basename(P))
except ImportError: pass
if ((r and r[1] == "WARN") or bw) and not a.looked: bad.append("needs a look: %s %s" % (r[1] if r else "", bw[:300]))
blk = [b for b in re.split(r"(?m)^(?=== )", rd(D + "/verify59-n3/floor3/dropq.log")) if (" %s " % M) in b.split("\n")[0] and "pak=" + md5[:12] in b.split("\n")[0]]
if not blk: bad.append("no drop run of this pak")
else:
    # ALL blocks of this checksum together (City 01987dde6448: the point runs came in parts - extra-nodes17-parta/b/c - and the newest block alone held a third of them): a low point with
    # samples in ANY block counts, a real death in ANY block still blocks, the volume line must be OK in one block and FAIL in none
    b = blk[-1]; run = ",".join(x.split("\n")[0].split()[3] for x in blk); d = []; dead = []; lows = set()
    for x in blk:
        pts = re.split(r"(?m)^-- ", x)[1:]; d += [l for l in x.split("\n") if "pose=" in l]
        dead += ["%s (%s)" % (p.split("\n")[0], x.split("\n")[0].split()[3]) for p in pts if p.startswith("low") and ("NO-UTCharacter" in p or re.search(r"=-\d", p) or "MOVE_None" in p)]
        lows |= {p.split("\n")[0].strip() for p in pts if p.startswith("low") and "pose=" in p}
    vl = [re.findall(r"VOLUME-CLIENT.*", x) or ["no line"] for x in blk]
    if any(v[0].startswith("VOLUME-CLIENT FAIL") for v in vl) or not any(v[0].startswith("VOLUME-CLIENT OK") for v in vl): bad.append("volumes: " + next((v[0] for v in vl if v[0].startswith("VOLUME-CLIENT FAIL")), vl[-1][0]))
    if (dead or len(d) < 6 or not {"low1", "low2", "low3"} <= lows) and not a.drop_ok: bad.append("drop %s: died or vanished at %s (%d samples, low points with samples %s)" % (run, dead, len(d), sorted(lows)))
    note.append("drop %s%s, %s" % (run, " (host %s)" % re.search(r"host=(\S+)", b)[1] if "host=" in b.split("\n")[0] else "", (re.findall(r"KillZ = \S+", b) or ["KillZ ?"])[0]))
# walks at places where the published pak killed players (volrisk/specs), repeated on THIS pak by dropq.sh
if os.path.exists(D + "/verify59-n3/volrisk/specs/%s.json" % M):
    w = [b for b in re.split(r"(?m)^(?=== )", rd(D + "/verify59-n3/floor3/walkq.log")) if (" %s " % M) in b.split("\n")[0] and "pak=" + md5[:12] in b.split("\n")[0]]
    if not w: bad.append("no repeat of the walks (volrisk/specs) with this pak")
    else:
        note.append("walks " + w[-1].split("\n")[0].split()[3])
        if "WALK-CHECK OK" not in w[-1] and not a.walk_ok: bad.append("walks: " + "; ".join(l for l in w[-1].split("\n") if l.startswith(("DIED", "FELL", "NOTJ", "WALK-CHECK"))))
else:          # no walk list: only valid if the floor check TABLE of this pak's build run was read and had nothing to walk (2026-12-26: a hand 'nowalk' block without any table released H21 with a plug point unwalked)
    _tx, _ts = "%s/%s_floorcheck.txt" % (W, M), "%s/%s_floorcheck.tsv" % (W, M)
    if not (os.path.exists(_tx) and os.path.exists(_ts) and abs(os.path.getmtime(_ts) - os.path.getmtime(_tx)) <= 600):
        if not a.walk_ok: bad.append("no walk list and no floor check table of this pak's build run (%s_floorcheck.tsv missing or not from the run of its _floorcheck.txt): a 'nothing to walk' block without it is not accepted" % M)
# FR- (Blitz) maps: the newest gate result must be for exactly this pak (level checksum written by the gates step) and PASS; a waiver needs a written reason per gate
if M.startswith("FR-"):
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import gate_check
        _g = json.loads(rd("%s/%s-blitz_gates.json" % (os.environ.get("MAPPORT_GATE_RESULTS_DIR") or W, M)) or "null")
        _gb, _gn = gate_check.check(_g, rd(P + ".level_sha256").strip()[:64], sha, gate_check.parse_overrides(a.gate_ok))
        bad += _gb; note += _gn
    except ValueError as _e: bad.append("gate result unreadable: %s" % _e)
# the stand-in share (note of the record, ready_record.py / qa_findings.standin_share): from 5 percent the release text must say so, unless the look says otherwise
_ss = rec.get("standin_share") or {}
if _ss:
    note.append("stand-in share %.1f%% (%d fallback + %d stand-in-content of %d BSP polys, by polys)" % (_ss.get("pct", 0), _ss.get("fallback_polys", 0), _ss.get("stand_in_content_polys", 0), _ss.get("polys", 0)))
    if _ss.get("pct", 0) >= 5.0 and "stand-in material" not in (a.text or "") and not a.standin_ok:
        bad.append("stand-in share %.1f%% and the release text has no stand-in sentence (--text must contain: %s) or give --standin-ok \"why\"" % (_ss["pct"], _ss.get("sentence") or "some walls and floors show a stand-in material."))
# actors that stand without their function (a trebuchet that never fires): the release text names them, or a reason is given (nologic_check.py)
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import nologic_check
    _acc = json.loads(rd("%s/%s-accounting.json" % (W, M)) or "{}")
    for _l in nologic_check.lines(_acc): note.append("without function: " + _l)
    _nl = nologic_check.refusal(_acc, a.text, a.nologic_ok)
    if _nl: bad.append(_nl)
except ValueError: pass
# the bot match of THIS pak
rows_b = sorted((l.split("\t") for f in ("/headless.tsv", "/auto/pull/remote_headless.tsv") for l in rd(B + f).splitlines() if l.startswith("%s\t%s\t" % (M, sha)) and l.count("\t") > 14), key=lambda x: x[15])
bm = [(x[13], x[14]) for x in rows_b if x[13] not in ("NOTJUDGED", "CRASH")]          # a server crash or a cut-short match says nothing about the bots
split_b = sorted({x for x, y in bm})
bm = bm[-1:]          # the newest judged row of exactly this pak counts, whichever host played it; rows that disagree release nothing
if not bm:
    bm = [(("FAIL" if "FAIL" in l else "NOTJUDGED" if "NOTJUDGED" in l else "PASS"), l.split("\t")[-1]) for l in rd("%s/botmatch/%s" % (B, M)).splitlines() if "\t%s\t" % sha in l]
    bm = [x for x in bm if x[0] not in ("NOTJUDGED", "CRASH")]
if len(split_b) > 1: bad.append("bot matches of this pak disagree: " + ", ".join(split_b))
if not bm: bad.append("no judged bot match of this pak")
# no usable navigation blocks for good, with one way out (main, 2026-12-26, FR-Thatcher_003): exactly this pak stands in exception_named.tsv and --exception gives the reason; then it is a note
elif any("no route" in y or "route=no" in y or "nobody moves" in y for x, y in bm):
    if any(l.split("\t")[:2] == [M, sha] and l.count("\t") >= 3 for l in rd(B + "/exception_named.tsv").splitlines()) and len((a.exception or "").strip()) >= 20: note.append("bots have no usable navigation (%s): accepted for this named pak: %s" % (bm[-1][1][:80], " ".join(a.exception.split())))
    else: bad.append("bots have no usable navigation: " + bm[-1][1][:160])
elif not any(x == "PASS" for x, y in bm) and not a.bots: bad.append("bot match %s: %s" % (bm[-1][0], bm[-1][1][:160]))
else: note.append("bots %s%s" % ("PASS" if any(x == "PASS" for x, y in bm) else bm[-1][0], " (%s)" % a.bots if a.bots else ""))
# the publish gate decides at the upload by the bot verdict or by a written exception (publish_exceptions.tsv); a release it would refuse is said here, not "ready" that never goes up
# (FR-FFwip7 2026-12-26).  --exception writes that line with the release, and only for a pak that exception_named.tsv (map TAB sha256 TAB who TAB date) names
xw = None
try:
    sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."), D + "/ut4-map-converter", W]; import publish_gate
    _pok, _pwhy = publish_gate.decide(M, sha, B + "/headless.tsv," + B + "/auto/pull/remote_headless.tsv", B + "/publish_exceptions.tsv")
except ImportError: _pok, _pwhy = False, "publish_gate.py not found beside the converter"
if not _pok:
    _nm = [l.split("\t") for l in rd(B + "/exception_named.tsv").splitlines() if l.split("\t")[:2] == [M, sha] and l.count("\t") >= 3]
    if _nm and len((a.exception or "").strip()) >= 20: xw = "\t".join([M, sha, _nm[-1][2], _nm[-1][3], " ".join(a.exception.split())]) + "\n"; note.append("publish exception will be written")
    else: bad.append("publish gate would refuse this pak: %s; %s" % (_pwhy[:140], "named: give --exception \"<reason, 20 characters or more>\"" if _nm else "no line in publish_exceptions.tsv and not named in exception_named.tsv"))
# kill height: KILLZ-REACH (killz_reach.py, source data) of exactly this pak, for a map from an extract (origin mapsrc) as in ready_record.py.
# OK = accepted in place of a killz_ok line; FAIL / UNSURE / unreadable = refused unless killz_ok.tsv has a reviewed "KILLZ-REACH ACCEPTED" line for this map and sha256.
kv = None
if rec.get("origin") == "mapsrc":
    try:
        import importlib.util
        kp = next(q for q in (os.environ.get("MAPPORT_KILLZ_REACH"), D + "/ut4-map-converter/tools/batch59/killz_reach.py", os.path.join(os.path.dirname(os.path.abspath(__file__)), "killz_reach.py")) if q and os.path.exists(q))
        sp = importlib.util.spec_from_file_location("killz_reach", kp); kr = importlib.util.module_from_spec(sp); sp.loader.exec_module(kr)
        _bd = D + "/mapsrc-out/%s" % M          # a source that is only an archive has no bundle/level/bsp.json.gz to judge from: unpack it
        if not os.path.isdir(_bd + "/bundle") and os.path.isfile("%s/%s.mapsrc-bundle.tar.gz" % (_bd, M)):
            import shutil, tarfile
            _tmp = _bd + "/bundle.tmp-%d" % os.getpid()
            try:
                with tarfile.open("%s/%s.mapsrc-bundle.tar.gz" % (_bd, M)) as _tf: _tf.extractall(_tmp, filter="data")
                os.rename(_tmp, _bd + "/bundle")
            except Exception: shutil.rmtree(_tmp, ignore_errors=True)
        kv = kr.gate(D + "/mapsrc-out", B, M, sha, rd(B + "/killz_ok.tsv"))
    except Exception as e: kv = (False, "killz-reach: UNREADABLE tool: %s: %s" % (type(e).__name__, e), None)
    if kv[0]: note.append(kv[1])
    elif a.killz_ok and a.killz_ok.strip() and "KILLZ-REACH UNSURE" in kv[1]:
        note.append("kill height accepted for this pak: " + a.killz_ok.strip())
        if a.do and not any(l.split("\t")[:2] == [M, sha] and l.split("\t")[2:3] and l.split("\t")[2].startswith("KILLZ-REACH ACCEPTED") for l in rd(B + "/killz_ok.tsv").splitlines()):
            with open(B + "/killz_ok.tsv", "a") as f: f.write("%s\t%s\tKILLZ-REACH ACCEPTED %s\n" % (M, sha, a.killz_ok.strip().replace("\t", " ").replace("\n", " ")))
    else: bad.append(kv[1])
# an open condition written down for this map (claims/<Map>/require): --met says how it was met
req = rd("%s/claims/%s/require" % (B, M)).strip()
# the path graph of the level this pak was cooked from: the record's "nav_complete" only says that a graph was built and saved, not that it was finished
# (FR-Crescendo ac00b057: 39 % of the jump pass, no link for any door, pad or lift, "nav_complete", bots PASS)
nl = (subprocess.run([sys.executable, W + "/nav_links_check.py", "%s/recovered/%s/%s.umap" % (D, M, M)], capture_output=True, text=True).stdout.strip().splitlines() or ["no answer"])[-1]
# and of what the game loads: the cooked level in the kept closure (the saved level only says "present", not how many)
cu = glob.glob("%s/recovered/%s/cooked/Linux*/UnrealTournament/Content/RecoveredMaps/%s.umap" % (D, glob.escape(M), glob.escape(M)))
if cu:
    ncl = (subprocess.run([sys.executable, W + "/nav_links_check.py", cu[0], "--cooked"], capture_output=True, text=True).stdout.strip().splitlines() or ["no answer"])[-1]
    if not re.match(r"NAV-LINKS-CHECK (OK|INFO)", ncl) and not a.nav_ok: bad.append("path graph in the cooked level: " + ncl[:200])
if not re.match(r"NAV-LINKS-CHECK (OK|INFO)", nl) and not a.nav_ok: bad.append("path graph: " + nl[:200])
if req and not a.met: bad.append("condition: " + req)
print("%s pak=%s check=%s %s" % (M, sha[:12], r[1] if r else "-", "; ".join(note)))
for x in bad: print("  NOT READY: " + x)
if bad: sys.exit(1)
if not a.do: print("  evidence complete"); sys.exit(0)
so = B + "/stair_ok.tsv"; L = [l.split("\t") for l in rd(so).splitlines() if l.startswith(M + "\t")]
if L and not any(l[1] in ("*", sha) for l in L) and "repair without a bake" in rd("%s/%s_rebake.status" % (W, M)):
    open(so, "a").write("%s\t%s\tsame geometry (repair without convert) as the pak tested before: %s\n" % (M, sha, L[-1][2]))
if req: os.rename("%s/claims/%s/require" % (B, M), "%s/claims/%s/require.met-%s" % (B, M, time.strftime("%H%MZ", time.gmtime())))
h = "%s/claims/%s/hold" % (B, M)
h2 = h + ".released-" + time.strftime("%H%MZ", time.gmtime())
if os.path.exists(h): os.rename(h, h2)
why = "client check %s %s; %s; volumes 0 dead%s%s" % (r[1], r[8], "; ".join(note), "; looked at: " + a.looked if a.looked else "", "; drop: " + a.drop_ok if a.drop_ok else "") + ("; walks: " + a.walk_ok if a.walk_ok else "") + ("; condition met: " + a.met if a.met else "")
if kv and kv[0] and kv[1] == "killz-reach OK" and not any(l.split("\t")[:2] == [M, sha] and l.split("\t")[2:3] and l.split("\t")[2].startswith("KILLZ-REACH OK") for l in rd(B + "/killz_ok.tsv").splitlines()):
    with open(B + "/killz_ok.tsv", "a") as f: f.write(kv[2] + "\n")          # the line ready_record.py reads as killz_ok: Map TAB sha256 TAB KILLZ-REACH OK ...
env = dict(os.environ, MAPPORT_DATA=D, MAPPORT_WORK=W, MAPPORT_RECOVERED=D + "/recovered")
rc = subprocess.call([sys.executable, D + "/ut4-map-converter/ready_record.py", M, "--checked", "linux", "--release", why], cwd=D, env=env)
if rc and os.path.exists(h2) and not os.path.exists(h): os.rename(h2, h)          # not released: the hold comes back
if not rc and xw:
    with open(B + "/publish_exceptions.tsv", "a") as f: f.write(xw)
sys.exit(rc)
