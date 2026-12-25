#!/usr/bin/env python3
"""pak_guard.py <mapport base dir> [--loop SECONDS]
A record whose pak changes after its check goes back to pending until the new pak passes (coordinator, 2026-12-25): the
publish loop ships ready records, so a pak rebuilt by a proof job or a rebake without the finish scripts' own pending
write would otherwise go out unchecked over the checked one.
For every READY record: each listed pak whose file is newer than the record and whose sha256 no longer equals the
record's -> the record is rewritten pending ("pak changed after its check (<plat>): awaiting re-check") through
ready_record.py (holds and notes are handled there), and for a Linux pak the map is put into the check queue.
A missing pak file is reported, not acted on.  Log: <base>/work-mapport/batch59/pak_guard.log"""
import os, sys, json, glob, time, hashlib, subprocess
base = sys.argv[1]; loop = int(sys.argv[sys.argv.index("--loop") + 1]) if "--loop" in sys.argv else 0
W = os.path.join(base, "work-mapport"); LOG = os.path.join(W, "batch59", "pak_guard.log")
def log(s):
    with open(LOG, "a") as f: f.write("%s %s\n" % (time.strftime("%FT%TZ", time.gmtime()), s))
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def once():
    for rf in sorted(glob.glob(os.path.join(W, "ready", "*.json"))):
        try: rec = json.load(open(rf))
        except Exception: continue
        if rec.get("status") != "ready": continue
        m = rec.get("map") or os.path.basename(rf)[:-5]; rt = os.path.getmtime(rf); changed = []
        for plat, p in (rec.get("paks") or {}).items():
            path = (p or {}).get("path")
            if not path or not os.path.isfile(path):
                if path: log("NOTE %s: %s pak file missing (%s)" % (m, plat, path))
                continue
            if os.path.getmtime(path) <= rt: continue
            if sha(path) != p.get("sha256"): changed.append(plat)
            else: os.utime(rf, None)          # same bytes, newer file: touch the record so the hash is not redone every pass
        if not changed: continue
        why = "pak changed after its check (%s): awaiting re-check" % ",".join(sorted(changed))
        src = rec.get("mapsrc") or os.path.join(base, "mapsrc-out", m, "mapsrc")
        cmd = ["python3", os.path.join(base, "ut4-map-converter", "ready_record.py"), m, "--mapsrc", os.path.dirname(src) if src.endswith("/mapsrc") else src,
               "--host", rec.get("host") or "", "--origin", rec.get("origin") or "mapsrc", "--hold", why]
        r = subprocess.run(cmd, capture_output=True, text=True, env=dict(os.environ, MAPPORT_WORK=W, MAPPORT_RECOVERED=os.path.join(base, "recovered")))
        ok = r.returncode == 0 and json.load(open(rf)).get("status") == "pending"
        if ok and "linux" in changed: open(os.path.join(W, "batch59", "checkq", m), "a").close()
        log("%s %s: %s%s" % ("PENDING" if ok else "FAILED-TO-SET-PENDING", m, why, "" if ok else " :: " + (r.stderr or r.stdout)[-200:]))
while True:
    try: once()
    except Exception as e: log("ERROR %r" % (e,))
    if not loop or os.path.exists(os.path.join(W, "batch59", "PAK_GUARD_STOP")): break
    time.sleep(loop)
