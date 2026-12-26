#!/usr/bin/env python3
"""ready_record.py <Map> [--mapsrc <map dir with mapsrc/ + bundle tar>] [--host user@ip] [--origin mapsrc|upgrade-5.8|uncooked-source]
                   [--fail "<reason>"]

Write $MAPPORT_WORK/ready/<Map>.json: everything a publisher needs for one
built map - per-OS pak paths + sha256, check results, mapsrc dir, bundle
tarball + sha256, viewpoints - or, for a failed map, the reason and no paks.
publish_ready.sh (run by whoever holds the publishing authority) drains these.
Pure python; run on the build host after rebake / build_from_mapsrc.
"""
import os, sys, json, glob, hashlib, re, argparse, time, socket, getpass
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
ap = argparse.ArgumentParser(); ap.add_argument("map"); ap.add_argument("--mapsrc"); ap.add_argument("--host")
ap.add_argument("--from-checker", action="store_true", help="the client check passed: the only caller that may turn a pending/failed record ready")
ap.add_argument("--release", help="reason: explicitly turn a pending/failed record ready without a check")
ap.add_argument("--origin", default="mapsrc"); ap.add_argument("--fail"); ap.add_argument("--note", help="a note published with a ready record (e.g. a known client gap)"); ap.add_argument("--accept-dark", dest="accept_dark", help="reviewed: the map is dark as authored; bypasses ONLY the client check's dark rule, the reason is published with the record"); ap.add_argument("--hold", help="not drainable YET (status pending): awaiting a check or a decision; --fail is for real failures"); ap.add_argument("--checked", default="", help="comma list of platforms whose pak was run in a client (linux,mac,win)"); ap.add_argument("--pak", action="append", default=[], help="extra pak path (e.g. a Windows/Mac pak in a hand-off dir); platform from its name"); ap.add_argument("--base-sha", dest="base_sha", help="sha256 of the base-pak list a --pak was built against"); ap.add_argument("--suffix", default="", help="record name suffix, e.g. .mac, so several hosts can each write one record per map"); a = ap.parse_args()
ENG_ENV = os.environ.get("MAPPORT_UE_VERSION", "")
_D = os.environ.get("MAPPORT_DATA", "/path/to/data")
W = os.environ.get("MAPPORT_WORK", os.path.join(_D, "work-mapport")); REC = os.environ.get("MAPPORT_RECOVERED", os.path.join(_D, "recovered"))
if not ENG_ENV:
    try: ENG_ENV = "%(MajorVersion)s.%(MinorVersion)s" % json.load(open(os.path.join(os.environ.get("MAPPORT_UE", ""), "Engine/Build/Build.version")))
    except Exception: pass
ENG = ENG_ENV
M = a.map; D = os.path.join(REC, M)
def grab(rx, f):
    try:
        m = re.findall(rx, open(f, errors="replace").read()); return m[-1] if m else None
    except OSError: return None
st = os.path.join(W, "%s_rebake.status" % M)
rec = {"map": M, "engine": ENG, "origin": a.origin, "host": a.host or "%s@%s" % (getpass.getuser(), socket.gethostname()),
       "built_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
       "checks": {"convert": "OK" if os.path.exists(os.path.join(D, M + ".umap")) or os.path.exists(os.path.join(D, "viewpoints.json")) else None,
                  "qa_gate": grab(r"QA-GATE: ([A-Z]+)", os.path.join(W, "%s_qa.txt" % M)),
                  "collision": grab(r"QA-COLLISION: ([A-Z]+)", os.path.join(W, "%s_cqa.txt" % M)),
                  "self_audit": grab(r"SELF-AUDIT: ([A-Z-]+)", os.path.join(W, "%s-selfaudit.txt" % M)),
                  "lighting": grab(r"LIGHTING (OK|FAILED)", st), "lightmap_uv_warnings": grab(r"UV-WARNINGS (wrapping=\d+ overlapping=\d+)", st), "nav": (open(os.path.join(W, "%s_navstatus.txt" % M)).read().strip() if os.path.exists(os.path.join(W, "%s_navstatus.txt" % M)) else None)},
       "public_name": M, "source_name": M, "utcc_id": None,
       "paks": {}, "mapsrc": None, "bundle": None, "viewpoints": None, "status": "ready", "reason": None}
# a map whose source is published under another name (map_aliases.json): the catalogue matches the pak to that entry
_alias_err = None
try: _al = json.load(open(os.path.join(os.path.dirname(os.path.realpath(__file__)), "map_aliases.json")))["aliases"].get(M)
except Exception as ex: _al = None; print("map_aliases.json not readable: %r" % ex)
if _al: rec["source_name"] = _al["source_name"]; rec["utcc_id"] = _al["utcc_id"]; rec["superseded_sources"] = _al["superseded"]
def level_author(d):
    """the author written in the map itself (UTLevelSummary); provenance 'author' may be the site's uploader"""
    import gzip
    for f, o in (("map.json", open), ("map.json.gz", gzip.open)):
        p = os.path.join(d, f)
        if os.path.exists(p):
            with o(p, "rt", encoding="utf-8") as h:
                for l in h:
                    if "UnrealTournament.UTLevelSummary" in l and l.lstrip().startswith("{"):
                        return (json.loads(l.strip().rstrip(",")).get("props") or {}).get("Author")
    return None
# A Mac/Windows pak cooked BEFORE the current Linux pak belongs to an earlier build of the map (the Linux pak was rebuilt
# since): it is set aside as <pak>.stale and left out of the record, so the Mac pass sees "no Mac pak" and cooks again
# (Windows recooks from the re-staged hand-off).  Without this the publisher kept the old Mac pak beside the new Linux one.
_lin = [q for q in glob.glob(os.path.join(D, "paks", "*-LinuxNoEditor.pak"))]
_lin_t = max((os.path.getmtime(q) for q in _lin), default=None)
def _helper(n):
    """a helper script beside this one (checkout), else in the work dir: on the batch host this file runs from the clone and the helpers are installed in ../work-mapport"""
    d = os.path.dirname(os.path.abspath(__file__))
    return next((os.path.join(x, n) for x in (d, os.path.join(d, "..", "work"), os.path.join(d, "..", "work-mapport")) if os.path.isfile(os.path.join(x, n))), os.path.join(d, n))


def level_of(p):
    """the level checksum beside a pak (<pak>.level_sha256, level_sha.sh), '' for a pak without one (older ones)"""
    try: return open(p + ".level_sha256").readline().strip()
    except OSError: return ""
_lin_lv = next((level_of(q) for q in _lin if level_of(q)), "")
stale = []
for p in sorted(glob.glob(os.path.join(D, "paks", "*.pak"))):
    if p.endswith("-LinuxNoEditor.pak"): continue
    # the level checksum decides when both paks have one (a pak-only rebuild of the Linux pak is newer than a right Mac pak: DM-Mik14b 2026-12-26); else the time rule as before
    pl = level_of(p)
    old = (pl != _lin_lv) if (pl and _lin_lv) else (_lin_t is not None and os.path.getmtime(p) < _lin_t)
    if old:
        for q in (p, p + ".base_sha256", p + ".level_sha256", p + ".status"):
            if os.path.exists(q): os.replace(q, q + ".stale")
        stale.append(os.path.basename(p))
if stale: print("stale paks set aside (not the level of the Linux pak, or older than it): %s" % ", ".join(stale))
for p in sorted(glob.glob(os.path.join(D, "paks", "*.pak"))) + a.pak:
    mm = re.search(r"-(Linux|Windows|Mac)NoEditor\.pak$", os.path.basename(p))
    if not mm or "-" not in os.path.basename(p): continue
    plat = {"Linux": "linux", "Windows": "win", "Mac": "mac"}[mm.group(1)]
    ok = grab(r"PAK %s (OK|FAILED)" % mm.group(1), st)
    rec["paks"][plat] = {"path": p, "sha256": sha(p), "size": os.path.getsize(p), "level_sha256": level_of(p) or None, "cook": grab(r"COOK %s (OK|FAILED)" % mm.group(1), st), "pak": ok or ("OK" if (p in a.pak or os.path.exists(p + ".base_sha256")) else None),
                         # which client base-pak file list the pak was packed against (a pak is only right for that client)
                         "base_sha256": (open(p + ".base_sha256").read().strip() if os.path.exists(p + ".base_sha256") else None) or (a.base_sha if p in a.pak else None) or grab(r"PAK %s base=\S+ files=\d+ base_sha256=([0-9a-f]{64})" % mm.group(1), st)}
# cook and pak status of a pak come from the run that MADE this checksum, not from the newest status file (2026-12-26 FudgeFactory: a repair killed later wrote COOK FAILED into
# <Map>_rebake.status; the record of the complete pak 97a59a2f... said cook=FAILED and the map was never uploaded).  Sources, best first: the pak's own sidecar <pak>.status
# (written by the build that made it), the previous record of the SAME checksum when it says OK; the newest status file only for a pak nobody has recorded.
def _own_status(p, plat):
    try: t = open(p + ".status").read()
    except OSError: return None, None
    return grab_text(r"COOK %s (OK|FAILED)" % plat, t), grab_text(r"PAK %s (OK|FAILED)" % plat, t)
def grab_text(rx, t):
    m = re.findall(rx, t); return m[-1] if m else None
try: _prev0 = json.load(open(os.path.join(W, "ready", "%s%s.json" % (M, a.suffix))))
except Exception: _prev0 = {}
for _plat, _e in rec["paks"].items():
    _mm = {"linux": "Linux", "win": "Windows", "mac": "Mac"}[_plat]
    _c, _k = _own_status(_e["path"], _mm)
    _pp = ((_prev0.get("paks") or {}).get(_plat) or {})
    if _c is None and _pp.get("sha256") == _e["sha256"] and _pp.get("cook") == "OK" and _pp.get("pak") == "OK": _c, _k = "OK", "OK"
    if _c: _e["cook"] = _c
    if _k: _e["pak"] = _k
    # a record without the client base list of this pak (2026-12-26 FudgeFactory: the sidecar was gone after a killed repair, the status file back; the publisher refuses a pak without it):
    # taken from the previous record of the SAME checksum, else from the pak's own <pak>.status, and only when that status names this very pak (its md5=...); a value that is there is never replaced
    if not _e.get("base_sha256"):
        if _pp.get("sha256") == _e["sha256"] and _pp.get("base_sha256"): _e["base_sha256"] = _pp["base_sha256"]
        else:
            try:
                _t = open(_e["path"] + ".status", errors="replace").read(); _md5 = hashlib.md5(open(_e["path"], "rb").read()).hexdigest()
                _bl = re.findall(r"PAK %s base=\S+ files=\d+ base_sha256=([0-9a-f]{64})" % _mm, _t); _mm5 = re.findall(r"PAK %s OK .*md5=([0-9a-f]{32})" % _mm, _t)
                if _bl and _mm5 and _mm5[-1] == _md5: _e["base_sha256"] = _bl[-1]
            except OSError: pass
vp = os.path.join(D, "viewpoints.json")
if os.path.exists(vp): rec["viewpoints"] = vp
# the stand-in share of the BSP as a note (never a hold): the release tool prints it and wants the sentence in the release text from 5 percent
try:
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import qa_findings as _qf
    _ss = _qf.standin_share(W, M)
    if _ss: rec["standin_share"] = _ss
except Exception: pass
# a call without --mapsrc / --checked (--release, --hold by hand) keeps what the record knew: the source bundle, and the client
# check of every pak whose bytes are still the checked ones (2026-12-25: five released maps lost their bundle and the mark)
try: _prev = json.load(open(os.path.join(W, "ready", "%s%s.json" % (M, a.suffix))))
except Exception: _prev = {}
if not a.mapsrc and a.origin == "mapsrc":
    for _d in (os.path.dirname(_prev.get("mapsrc") or ""), os.path.join(_D, "mapsrc-out", M)):
        if _d and os.path.isdir(os.path.join(_d, "mapsrc")): a.mapsrc = _d; break
if a.mapsrc and os.path.isdir(os.path.join(a.mapsrc, "mapsrc")):
    rec["mapsrc"] = os.path.join(os.path.abspath(a.mapsrc), "mapsrc")
    try:
        bj = os.path.join(a.mapsrc, "mapsrc", "bundle.json")
        b = json.load(open(bj))
        # ONE package, per-map tags (MAPSRC-v1.md): ghcr.io/ut4-hub/mapsrc:<tag>.  The ref is
        # derived from the map name here, never trusted from an old export: early exports wrote
        # a per-map package (ghcr.io/ut4-hub/mapsrc/<map>:v1), which GitHub would create private.
        want = "ghcr.io/ut4-hub/mapsrc:" + re.sub(r"[^a-z0-9._-]+", "-", rec["source_name"].lower()) + "-v%d" % int(b.get("mapsrc_version") or 1)
        # a published tag is never overwritten (published.tsv of the sources repo, MAPSRC_PUBLISHED_TSV): same content keeps its tag, other content gets the next free -vN;
        # without that file an existing -vN ref of this map stays as it is
        _same = None
        try:
            import mapsrc as _ms
            _pt = os.environ.get("MAPSRC_PUBLISHED_TSV") or ""
            if _pt and os.path.exists(_pt):
                _rows = _ms.read_published(_pt); want, _st = _ms.next_ref(rec["source_name"], b["sha256"], _rows, int(b.get("mapsrc_version") or 1))
                if _st == "same": _same = next(x for x in _rows if x[1] == want and x[3] == b["sha256"])
            elif re.fullmatch(re.escape("ghcr.io/ut4-hub/mapsrc:") + re.escape(re.sub(r"[^a-z0-9._-]+", "-", rec["source_name"].lower())) + r"-v\d+", b["oci"].get("ref") or ""): want = b["oci"]["ref"]
        except Exception as _e: print("tag choice not made (%r): ref as before" % (_e,))
        if b["oci"].get("ref") != want or (_same and not b["oci"].get("published")):
            print("fixing stale bundle ref %s -> %s" % (b["oci"].get("ref"), want))
            b["oci"] = {"ref": want, "digest": _same[2], "published": True} if _same else {"ref": want, "digest": None, "published": False}
            json.dump(b, open(bj, "w"), sort_keys=True, ensure_ascii=False, indent=1); open(bj, "a").write("\n")
        t = os.path.join(os.path.abspath(a.mapsrc), b["file"])
        rec["bundle"] = {"path": t if os.path.exists(t) else None, "sha256": b["sha256"], "ref": b["oci"]["ref"], "published": bool(b["oci"].get("published"))}
        pv = json.load(open(os.path.join(a.mapsrc, "mapsrc", "provenance.json")))
        if pv.get("renamed_from") and pv["renamed_from"] != rec["source_name"]:
            _alias_err = "source renamed from %s but map_aliases.json says %s" % (pv["renamed_from"], rec["source_name"])
        try: rec["level_author"] = level_author(os.path.join(a.mapsrc, "mapsrc"))
        except Exception as ex: rec["level_author"] = None; print("level author not readable: %r" % ex)
        rec["utcc_url"] = pv.get("source_url"); rec["author"] = pv.get("author"); rec["roundtrip_lossless"] = (pv.get("audit") or {}).get("roundtrip_lossless")
    except Exception as ex:
        rec["bundle_error"] = str(ex)
_chk = set(x for x in a.checked.split(",") if x)
for _p, _v in rec["paks"].items():
    _q = (_prev.get("paks") or {}).get(_p) or {}
    _v["client_checked"] = _p in _chk or bool(_q.get("client_checked") and _q.get("sha256") == _v["sha256"])
if a.fail:
    rec["status"] = "failed"; rec["reason"] = a.fail; rec["paks"] = {}
elif a.hold and a.checked and _prev.get("status") == "ready" and "released:" in (_prev.get("reason") or "") \
        and (_prev.get("paks") or {}).get("linux", {}).get("sha256") == (rec["paks"].get("linux") or {}).get("sha256") \
        and (_prev.get("paks") or {}).get("linux", {}).get("level_sha256") == (rec["paks"].get("linux") or {}).get("level_sha256"):
    # 2026-12-26 FR-Fortress-V5: a check run that began before the reviewer's release wrote its "look passed, waits for ..." hold afterwards and the released record was pending again.  A hold
    # from a check run (--checked given) never takes back a release of exactly this Linux pak and level; an explicit hold file (claims/<Map>/hold) and a hold by hand (no --checked) still do.
    rec["reason"] = _prev.get("reason")
    for _k in ("notes", "accepted_dark"):
        if _prev.get(_k) and not rec.get(_k): rec[_k] = _prev[_k]
    print("HOLD-KEPT-OFF: the record is released for this Linux pak and level; the check run's hold is not applied: %s" % a.hold[:120])
elif a.hold:
    rec["status"] = "pending"; rec["reason"] = a.hold
elif a.pak and not rec["paks"]:
    rec["status"] = "failed"; rec["reason"] = "--pak given but no usable <Map>-...-(Linux|Windows|Mac)NoEditor.pak"
elif not rec["paks"] and not rec["mapsrc"]:
    rec["status"] = "failed"; rec["reason"] = "nothing publishable (no pak, no mapsrc)"
# an explicit hold (batch59/claims/<Map>/hold = reason) keeps the record pending whoever writes it (checker, Mac/Windows
# pak legs): only removing the file releases the map
try:
    _hold = open(os.path.join(W, "batch59", "claims", M, "hold")).readline().strip()
except Exception:
    _hold = ""
if _hold and rec["status"] == "ready":
    rec["status"] = "pending"; rec["reason"] = "HOLD: " + _hold
# only the checker's passing verdict (--from-checker) or an explicit --release turns a pending/failed record ready: any other
# caller (the Mac/Windows pak legs add their pak with a plain call) keeps the status and reason the record has
if rec["status"] == "ready" and not a.from_checker and not a.release:
    try: _old = json.load(open(os.path.join(W, "ready", "%s%s.json" % (M, a.suffix))))
    except Exception: _old = None
    if _old is None:
        # no record yet and no explicit release: a plain call only recalculates, it never makes a map ready (2026-12-26: a plain call flipped a held map to ready)
        rec["status"] = "pending"; rec["reason"] = "not released: ready only with --from-checker or --release"
    elif _old and _old.get("status") in ("pending", "failed"):
        rec["status"] = _old["status"]; rec["reason"] = _old.get("reason")
        for _k in ("notes", "accepted_dark"):
            if _old.get(_k) and not rec.get(_k): rec[_k] = _old[_k]
    elif _old and _old.get("status") == "ready" and not a.note and not a.accept_dark and not a.hold and not a.fail:
        # a plain write over a ready record (a pak leg adding its platform) keeps the checker's reason and notes: the
        # catalogue shows them and they carry the review decisions
        for _k in ("reason", "notes", "accepted_dark"):
            if _old.get(_k) and not rec.get(_k): rec[_k] = _old[_k]
if a.release and rec["status"] == "ready": a.note = ((a.note + "; ") if a.note else "") + "released: " + a.release
# a reviewed "dark as authored" acceptance stays with the record across reruns (Mac/Windows paks are added later by other hosts)
_out = os.path.join(W, "ready", "%s%s.json" % (M, a.suffix))
if a.accept_dark == "none": a.accept_dark = None          # a fresh check that needs no acceptance clears an old one
elif not a.accept_dark:
    try: a.accept_dark = json.load(open(_out)).get("accepted_dark")
    except Exception: pass
if a.accept_dark and rec["status"] == "ready":
    rec["accepted_dark"] = a.accept_dark; rec["reason"] = "dark scene accepted: " + a.accept_dark
if a.note:
    rec["notes"] = a.note
    if rec["status"] == "ready": rec["reason"] = (rec["reason"] + "; " if rec.get("reason") else "") + a.note
# STAIR GATE (2026-12-25: FR-Lucalis lost 6 triangles and had two holes, and shipped).  A pak from a convert with the old
# stair rule (before 9b0f43d) is never ready, not even with --from-checker or --release, unless batch59/stair_ok.tsv has a
# line for it: <map> TAB <sha256 of the linux pak, or * for "0 triangles lost"> TAB <evidence: drop run at the lost pieces>.
def stair_gate():
    lin = (rec["paks"].get("linux") or {}); old = None
    b = os.path.join(W, "%s_bsptex.txt" % M); bsp = glob.glob(os.path.join(D, "SM_*_BSP_*.uasset"))
    try: t = open(b, errors="replace").read()
    except OSError: t = None
    x = re.search(r"STAIR-DECONFLICT slices=(\d+)( drop=False)?", t or "")
    if t is None: old = "no BSP leg status for this build" if bsp and rec["paks"] else None
    elif x and x.group(1) != "0":
        if not x.group(2): old = "built with the old stair rule (%s stair boxes)" % x.group(1)
        elif lin and os.path.exists(lin["path"]) and os.path.getmtime(b) > os.path.getmtime(lin["path"]): old = "the pak is older than the last convert"
    if not old: return None
    try:
        for l in open(os.path.join(W, "batch59", "stair_ok.tsv"), encoding="utf-8"):
            f = l.rstrip("\n").split("\t")
            if len(f) >= 3 and f[0] == M and (f[1] == "*" or (lin and f[1] == lin.get("sha256"))): return None
    except OSError: pass
    return "STAIR: %s; needs a passed drop test at the lost floor pieces (batch59/stair_ok.tsv) or a new convert" % old
if rec["status"] == "ready" and rec["paks"]:
    _st = stair_gate()
    if _st: rec["status"] = "pending"; rec["reason"] = _st
# VOLUME GATE (2026-12-25): volumes imported through T3D have no body until the convert's volume step ran; blocking, team-safe,
# kill and zone volumes then do nothing in the game.  A map from an extract is never ready without that step's result
# (<Map>_rebuildvols.txt: VOLUME-BODIES OK or INFO, older than the linux pak), not even with --from-checker / --release, unless
# batch59/volumes_ok.tsv has <map> TAB <sha256 of the linux pak> TAB <reason>.  The client side of it is volume_client.py.
def volume_gate():
    lin = (rec["paks"].get("linux") or {}); f = os.path.join(W, "%s_rebuildvols.txt" % M); why = None
    try: t = open(f, errors="replace").read()
    except OSError: t = ""
    x = re.findall(r"^VOLUME-BODIES (\w+)", t, re.M)
    if not x: why = "the volume step did not run for this build"
    elif x[-1] not in ("OK", "INFO"): why = "the volume step says %s" % x[-1]
    elif lin and os.path.exists(lin["path"]) and os.path.getmtime(f) > os.path.getmtime(lin["path"]): why = "the pak is older than the volume step"
    if not why: return None
    try:
        for l in open(os.path.join(W, "batch59", "volumes_ok.tsv"), encoding="utf-8"):
            g = l.rstrip("\n").split("\t")
            if len(g) >= 3 and g[0] == M and lin and g[1] == lin.get("sha256"): return None
    except OSError: pass
    return "VOLUMES: %s; blocking, team-safe and kill volumes may do nothing in the game (needs a rebuild with the volume step)" % why
# KILLZ GATE (2026-12-25): 11 published maps killed players on walkable floor (kill height above the author's path nodes).  A map from an
# extract needs a KILLZ-CHECK OK line of auto_killz.py in <Map>_killz.txt, or a line in batch59/killz_ok.tsv (as volumes_ok.tsv).
def killz_gate():
    lin = (rec["paks"].get("linux") or {}); f = os.path.join(W, "%s_killz.txt" % M)
    try: t = open(f, errors="replace").read()
    except OSError: t = ""
    x = re.findall(r"^KILLZ-CHECK (\w+)(.*)", t, re.M); why = None
    if not x: why = "no kill height check for this build"
    elif x[-1][0] != "OK": why = "kill height above walkable floor:%s" % x[-1][1][:160]
    elif "DRYRUN" in t or not re.search(r"^map saved ok=True", t, re.M): why = "the checked kill height was not saved into the map"
    elif lin and os.path.exists(lin["path"]) and os.path.getmtime(f) > os.path.getmtime(lin["path"]): why = "the pak is older than the kill height step"
    if not why: return None
    try:
        for l in open(os.path.join(W, "batch59", "killz_ok.tsv"), encoding="utf-8"):
            g = l.rstrip("\n").split("\t")
            if len(g) >= 3 and g[0] == M and lin and g[1] == lin.get("sha256"): return None
    except OSError: pass
    return "KILLZ: %s" % why
# KILLZ-PAK GATE (2026-12-26): FR-CWLv9d (-552 for -8050), FR-Megapheus-v01 (2230 for 0) and FR-Emberstorm (-711 for -1000) were published with a kill height of
# their own: the leg that sets the author's value (auto_killz.py, rule=source) had not run on that level (converted by an older rule; a rebuild re-cooks the level and
# never re-ran it).  The log of the leg proves nothing about the pak.  What the SERVER read from the WorldSettings of exactly this pak (batch59/headless.tsv,
# column killz, row of this pak's sha256) must equal the author's KillZ when the source has one (killz_rule.pak_gate).  Not measured = no verdict here;
# a reviewed acceptance is a line in batch59/killz_ok.tsv: <map> TAB <sha256 of the linux pak> TAB <reason>.
def killz_pak_gate():
    lin = (rec["paks"].get("linux") or {})
    if not lin.get("sha256"): return None
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import killz_rule
        ex = json.load(open(os.path.join(W, "%s-actors.json" % M), encoding="utf-8")); akz, authored = killz_rule.source_killz(ex); del ex
    except Exception: return None
    meas = None
    try:
        rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(W, "batch59", "headless.tsv"), encoding="utf-8", errors="replace")]
        h = rows[0]; im, isha, ik = h.index("map"), h.index("sha256"), h.index("killz")
        try: rows += [l.rstrip("\n").split("\t") for l in open(os.path.join(W, "batch59", "auto", "pull", "remote_headless.tsv"), encoding="utf-8", errors="replace")]      # same columns, matches of the other hosts
        except OSError: pass
        for g in rows[1:]:
            if len(g) > ik and g[im] == M and g[isha] == lin["sha256"]:
                try: meas = float(g[ik])
                except ValueError: pass
    except (OSError, ValueError, IndexError): return None
    why = killz_rule.pak_gate(authored, akz, meas)
    if not why: return None
    try:
        for l in open(os.path.join(W, "batch59", "killz_ok.tsv"), encoding="utf-8"):
            g = l.rstrip("\n").split("\t")
            if len(g) >= 3 and g[0] == M and g[1] == lin["sha256"]: return None
    except OSError: pass
    return "KILLZ-PAK: %s" % why
if rec["status"] == "ready" and rec["paks"] and rec.get("origin") == "mapsrc":
    _kt = killz_gate() or killz_pak_gate()
    if _kt: rec["status"] = "pending"; rec["reason"] = _kt
if rec["status"] == "ready" and rec["paks"] and rec.get("origin") == "mapsrc":
    _vt = volume_gate()
    if _vt: rec["status"] = "pending"; rec["reason"] = _vt
# HAND-OFF GATE (2026-12-26: 15 hand-offs older than their Linux pak; FR-Station's Mac and Windows paks were cooked from the old level and published).  A map that has a hand-off folder is never
# ready while its level is not the one of the Linux pak (handoff_fresh.sh: level checksums, else the staging time): not by --from-checker, not by --release.  No folder = no Windows/Mac cook planned.
def handoff_gate():
    H = os.path.join(os.environ.get("MAPPORT_HANDOFF", "/mnt/ut4-ddc/handoff"), M)
    if not os.path.isdir(H) or not _lin: return None
    import subprocess
    try:
        r = subprocess.run(["bash", _helper("handoff_fresh.sh"), H, _lin_lv or "-", str(int(_lin_t)) if _lin_t else "-"], capture_output=True, text=True, timeout=60)
    except Exception: return None
    return ("HANDOFF: " + r.stdout.strip().replace("REFUSE ", "", 1)) if r.returncode == 1 else None
if rec["status"] == "ready" and rec["paks"]:
    _ht = handoff_gate()
    if _ht: rec["status"] = "pending"; rec["reason"] = _ht
# a FAILED in the pak block is never ready, not by --from-checker, not by --release; the reason names the field (2026-12-26 FudgeFactory: ready for an hour, never uploaded)
_failed = ["paks.%s.%s" % (_pl, _f) for _pl, _e in sorted(rec["paks"].items()) for _f in ("cook", "pak") if _e.get(_f) == "FAILED"]
if rec["status"] == "ready" and _failed:
    rec["status"] = "pending"; rec["reason"] = "FAILED: " + ", ".join(_failed) + " is FAILED in this record"
if _alias_err and rec["status"] == "ready": rec["status"] = "pending"; rec["reason"] = "ALIAS: " + _alias_err
os.makedirs(os.path.join(W, "ready"), exist_ok=True)
out = os.path.join(W, "ready", M + a.suffix + ".json"); json.dump(rec, open(out, "w"), indent=1)
print("ready record %s: status=%s paks=%s mapsrc=%s" % (out, rec["status"], sorted(rec["paks"]), bool(rec["mapsrc"])))
