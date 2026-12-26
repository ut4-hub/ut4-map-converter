#!/usr/bin/env python3
"""test_status_public.py - status_public.py on synthetic data with INVENTED names (assembled at run time, nothing real in this file): generic patterns without a
local host file, neutral ids with one, map names / checks / sha256 / dates unchanged, no leak left.  Level A."""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
os.environ["UT4MC_LOCAL"] = "/nonexistent"; os.environ["MAPPORT_LOCAL"] = "/nonexistent"; os.environ["HOME"] = "/nonexistent"
import status_public as sp
fails = []
def check(n, c):
    if not c: fails.append(n)
B, C, T, USR, IP, WORD = "zebranode" + "2", "zebranode" + "3", "yakbox" + "9", "zedd" + "ie", "192." + "168." + "7.9", "quaggaword"
MNT = "/m" + "nt/zz/mapport/batch/view/v1/DM-Test/report.html"
samples = ["report %s:%s" % (B, MNT), "built on %s@%s" % (USR, B), "checked with client exe:56d6281c89f9 on %s" % C, "ssh %s@%s" % (USR, IP),
           "see /ho" + "me/" + USR + "/work/x.log and C:\\Us" + "ers\\" + USR + "\\a", "paks " + MNT]
# 1. no local file: generic patterns only, nothing private left (names unknown to the generic rules are not found: that is what the file is for)
r = sp.rules(); check("no file: no source", r.source is None)
for t in samples:
    o = r.clean(t); check("generic clean: " + t[:20], not r.leaks(o) and IP not in o and "/mnt/" not in o and "/home/" not in o and "C:\\" not in o and USR + "@" not in o)
# 2. with a local file
L = tempfile.mkdtemp(); f = os.path.join(L, "hosts.local.env")
open(f, "w").write("\n".join(["ID_BATCH=zebranode" + "1", "ID_CHECK=" + B, "SSH_BATCH=%s@%s" % (USR, IP), "SSH_CHECK=%s@%s" % (USR, B), "ID_ROOTLESS=" + C,
                              "ID_TEST=" + T, "SSH_TEST=%s@%s" % (USR, T), "NAME_CHECK=%s-alias" % B, 'HOST_ALIASES="%s-alias=%s"' % (B, B),
                              'PRIVATE_USERS="%s"' % USR, 'PRIVATE_WORDS="%s"' % WORD, 'PRIVATE_PATHS="/zz/real"']) + "\n")
os.environ["UT4MC_LOCAL"] = L; r = sp.rules(); check("file found", r.source == f)
o = r.clean(samples[0]); check("host:/path -> id", o == "report host-b")
o = r.clean(samples[1]); check("user@host -> id", o == "built on host-b")
o = r.clean("checked with client exe:56d6281c89f9/manifest:7c89db55dbc5 on " + T + " and " + C); check("name -> id, hashes unchanged", o == "checked with client exe:56d6281c89f9/manifest:7c89db55dbc5 on host-c and host-d")
o = r.clean("ssh %s@%s" % (USR, IP)); check("user@ip of the batch host", o == "ssh host-a")
o = r.clean("run on %s-alias and " % B + "zebranode" + "1"); check("alias and id map", o == "run on host-b and host-a")
o = r.clean("x /zz/real/data y " + WORD + " z"); check("private path and word", "/zz/real" not in o and WORD not in o)
o = r.clean("paks " + MNT + " keep MAP-Name_1 sha256:" + "ab" * 32 + " 2026-12-25T22:53:58Z dark max/mean=0.30/0.17"); check("neutral parts kept", o == "paks [path] keep MAP-Name_1 sha256:" + "ab" * 32 + " 2026-12-25T22:53:58Z dark max/mean=0.30/0.17")
check("idempotent", all(r.clean(r.clean(t)) == r.clean(t) for t in samples))
# 3. a whole status document: structure, map names, states, checks unchanged; private keys dropped; no leak
doc = {"counts": {"cooked": 1, "pending": 1}, "engine": "5.9", "generated_utc": "2026-12-25T22:00:00Z", "maps": {
    "DM-Test": {"status": "cooked", "reason": samples[0] + "; " + samples[1], "host": USR + "@" + B, "checks": {"convert": "OK", "nav": "nav_complete", "qa_gate": None},
                "platforms": {"linux": "published+archived"}, "mapsrc_bundle": "sha256:" + "cd" * 32, "built_utc": "2026-12-24T19:54:09Z", "author": "Some Author"},
    "FR-Other": {"status": "pending", "reason": "on " + C + " " + IP, "checks": None, "platforms": {}}}}
out = sp.sanitize(doc, r)
check("map names and states unchanged", list(out["maps"]) == list(doc["maps"]) and [v["status"] for v in out["maps"].values()] == ["cooked", "pending"])
check("checks/sha/dates/author unchanged", out["maps"]["DM-Test"]["checks"] == doc["maps"]["DM-Test"]["checks"] and out["maps"]["DM-Test"]["mapsrc_bundle"] == doc["maps"]["DM-Test"]["mapsrc_bundle"]
      and out["maps"]["DM-Test"]["built_utc"] == "2026-12-24T19:54:09Z" and out["maps"]["DM-Test"]["author"] == "Some Author" and out["counts"] == doc["counts"])
check("host key dropped", "host" not in out["maps"]["DM-Test"])
check("no leak left", not sp.leaks(out, r) and all(x not in json.dumps(out) for x in (B, C, USR, IP, "/mnt/")))
# 4. CLI on a file: exit 0 when clean
open(os.path.join(L, "in.json"), "w").write(json.dumps(doc))
import subprocess
p = subprocess.run([sys.executable, os.path.join(HERE, "status_public.py"), os.path.join(L, "in.json"), os.path.join(L, "out.json")], capture_output=True, text=True, env=dict(os.environ))
check("CLI exit 0", p.returncode == 0); check("CLI output clean", B not in open(os.path.join(L, "out.json")).read())
print("FAIL: " + ", ".join(fails) if fails else "test_status_public: all ok"); sys.exit(1 if fails else 0)
