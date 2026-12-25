#!/usr/bin/env python3
"""python3 tools/utcc/test_utcc.py   unit tests of the UTCC publish prep (no network, no engine, temp dirs only)"""
import os, sys, json, gzip, hashlib, shutil, subprocess, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO); sys.path.insert(0, HERE)
import mapsrc, gametypes, utcc_lib

def tiny_dump():
    """a dump-shaped export list small enough to read: world, level, two actors, one component"""
    P = "UnrealTournament/Content/Maps/DM-Tiny"
    ref = lambda i, name, cls: {"ObjectName": "%s'DM-Tiny:PersistentLevel.%s'" % (cls, name), "ObjectPath": "%s.%d" % (P, i)}
    return [
        {"Type": "World", "Name": "DM-Tiny", "Class": "UScriptClass'World'", "ClassPath": "/Script/Engine.World", "Outer": None, "OuterIdx": -1,
         "Properties": {"PersistentLevel": {"ObjectName": "Level'DM-Tiny:PersistentLevel'", "ObjectPath": P + ".1"}}},
        {"Type": "Level", "Name": "PersistentLevel", "Class": "UScriptClass'Level'", "ClassPath": "/Script/Engine.Level", "Outer": "DM-Tiny", "OuterIdx": 0, "Properties": {}},
        {"Type": "PlayerStart", "Name": "PlayerStart_0", "Class": "UScriptClass'PlayerStart'", "ClassPath": "/Script/Engine.PlayerStart", "Outer": "PersistentLevel", "OuterIdx": 1,
         "Properties": {"Tag": "a" * 64, "RootComponent": ref(4, "PlayerStart_0.CollisionCapsule", "CapsuleComponent")}},
        {"Type": "PointLight", "Name": "PointLight_1", "Class": "UScriptClass'PointLight'", "ClassPath": "/Script/Engine.PointLight", "Outer": "PersistentLevel", "OuterIdx": 1,
         "Properties": {"Intensity": 5000.0}},
        {"Type": "CapsuleComponent", "Name": "CollisionCapsule", "Class": "UScriptClass'CapsuleComponent'", "ClassPath": "/Script/Engine.CapsuleComponent", "Outer": "PlayerStart_0", "OuterIdx": 2,
         "Properties": {"CapsuleHalfHeight": 92.0}},
    ]

class Gz(unittest.TestCase):
    def setUp(self): self.d = tempfile.mkdtemp(prefix="utcc_test_")
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)
    def test_deterministic_and_headerless(self):
        p = os.path.join(self.d, "map.json"); open(p, "w").write(json.dumps({"k": list(range(5000))}))
        mapsrc.gzip_det(p, p + ".1"); os.utime(p, (1, 1)); q = os.path.join(self.d, "other_name.json"); shutil.copy(p, q)
        mapsrc.gzip_det(q, p + ".2")
        a, b = open(p + ".1", "rb").read(), open(p + ".2", "rb").read()
        self.assertEqual(a, b)                                   # same content, other name + mtime: same bytes
        self.assertEqual(a[3] & 0x08, 0)                         # FLG.FNAME clear: no file name in the header
        self.assertEqual(a[4:8], b"\0\0\0\0")                    # MTIME 0
        self.assertEqual(gzip.decompress(a), open(p, "rb").read())
    def test_gz_large_only_over_limit_and_transparent_read(self):
        S = os.path.join(self.d, "mapsrc"); os.makedirs(os.path.join(S, "materials"))
        big = {"name": "X", "actors": ["é" * 10] * 300}; small = {"a": 1}
        json.dump(big, open(os.path.join(S, "map.json"), "w", encoding="utf-8"), ensure_ascii=False)
        json.dump(small, open(os.path.join(S, "bundle.json"), "w")); json.dump(big, open(os.path.join(S, "materials", "M.json"), "w"))
        plain = open(os.path.join(S, "map.json"), "rb").read()
        done = mapsrc.gz_large(S, over=1000)
        self.assertEqual([d[0] for d in done], ["map.json", os.path.join("materials", "M.json")])
        self.assertEqual(done[0][2], hashlib.sha256(plain).hexdigest())      # the recorded sha256 is of the PLAIN bytes
        self.assertFalse(os.path.exists(os.path.join(S, "map.json"))); self.assertTrue(os.path.exists(os.path.join(S, "map.json.gz")))
        self.assertTrue(os.path.exists(os.path.join(S, "bundle.json")))      # under the limit: untouched
        self.assertEqual(mapsrc.load_src(os.path.join(S, "map.json")), big)  # read through the .gz twin
        self.assertEqual(mapsrc.load_src(os.path.join(S, "bundle.json")), small)
        mapsrc.copy_src(os.path.join(S, "map.json"), os.path.join(self.d, "out.json"))
        self.assertEqual(open(os.path.join(self.d, "out.json"), "rb").read(), plain)
        self.assertEqual(mapsrc.gz_large(S, over=1000), [])                  # idempotent
    def test_roundtrip_verify_reads_gz(self):
        """export a tiny dump, gzip its map.json, verify + restore still read it (LOSSLESS)"""
        X = os.path.join(self.d, "extract", "DM-Tiny"); os.makedirs(X); out = os.path.join(self.d, "out")
        json.dump(tiny_dump(), open(os.path.join(X, "actors.json"), "w"))
        py = [sys.executable, os.path.join(REPO, "mapsrc.py")]
        r = subprocess.run(py + ["export", X, out, "--gametype", "Deathmatch"], capture_output=True, text=True)
        if r.returncode != 0: self.skipTest("tiny dump is not exportable by this mapsrc.py: " + (r.stderr or r.stdout)[-200:])
        O = os.path.join(out, "DM-Tiny"); tar = os.path.join(O, "DM-Tiny.mapsrc-bundle.tar.gz")
        v1 = subprocess.run(py + ["verify", os.path.join(X, "actors.json"), O, tar], capture_output=True, text=True)
        subprocess.run(py + ["gz", O, "--over-mb", "0.00001"], check=True, capture_output=True)
        self.assertTrue(os.path.exists(os.path.join(O, "mapsrc", "map.json.gz"))); self.assertFalse(os.path.exists(os.path.join(O, "mapsrc", "map.json")))
        v2 = subprocess.run(py + ["verify", os.path.join(X, "actors.json"), O, tar], capture_output=True, text=True)
        self.assertEqual(v1.stdout, v2.stdout); self.assertIn("LOSSLESS", v2.stdout, v2.stdout + v2.stderr)
        w = os.path.join(self.d, "work"); os.makedirs(w)
        r = subprocess.run(py + ["restore", O, tar, w], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(os.path.exists(os.path.join(w, "DM-Tiny-actors.json")))

class CheckActors(unittest.TestCase):
    """tools/utcc/check_actors.py: all three buckets, heavy actors included; a lost actor is found"""
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="utcc_test_"); self.X = os.path.join(self.d, "extract", "DM-Tiny"); os.makedirs(self.X)
        json.dump(tiny_dump(), open(os.path.join(self.X, "actors.json"), "w")); self.out = os.path.join(self.d, "out")
        r = subprocess.run([sys.executable, os.path.join(REPO, "mapsrc.py"), "export", self.X, self.out, "--gametype", "Deathmatch"], capture_output=True, text=True)
        if r.returncode != 0: self.skipTest("tiny dump is not exportable: " + (r.stderr or r.stdout)[-200:])
        self.O = os.path.join(self.out, "DM-Tiny"); self.aj = os.path.join(self.X, "actors.json")
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)
    def _heavy(self):
        """what mapsrc does to a level actor over HEAVY_BYTES: it leaves map.json for bundle/level/bsp.json.gz"""
        mp = os.path.join(self.O, "mapsrc", "map.json"); m = json.load(open(mp)); a = next(o for o in m["actors"] if o["class"].endswith("PointLight"))
        m["actors"].remove(a); json.dump(m, open(mp, "w"))
        bp = os.path.join(self.O, "bundle", "level", "bsp.json.gz"); b = json.loads(gzip.open(bp).read().decode()); b["objects"].append(a)
        with gzip.GzipFile(bp, "wb", mtime=0) as f: f.write(json.dumps(b).encode())
        return a
    def test_ok_and_heavy_actor_in_bsp_bucket(self):
        import check_actors
        p, info = check_actors.check(self.aj, self.O); self.assertEqual(p, [], p); n = info["objects"]; sha = info["idsha"]
        self._heavy()
        p, info = check_actors.check(self.aj, self.O); self.assertEqual(p, [], p)          # moved, not lost
        self.assertEqual((info["objects"], info["idsha"]), (n, sha))                        # the three-bucket id list is the same
        self.assertNotIn("PointLight_1", [o["id"] for o in json.load(open(os.path.join(self.O, "mapsrc", "map.json")))["actors"]])
    def test_lost_actor_and_tarball_only(self):
        import check_actors
        mp = os.path.join(self.O, "mapsrc", "map.json"); m = json.load(open(mp)); m["actors"] = [o for o in m["actors"] if not o["class"].endswith("PlayerStart")]
        json.dump(m, open(mp, "w")); p, _ = check_actors.check(self.aj, self.O)
        self.assertTrue(any("PlayerStart" in x for x in p), p); self.assertTrue(any("objects in the three buckets" in x for x in p), p)
        shutil.rmtree(os.path.join(self.O, "bundle"))                                      # tarball only (no bundle/ dir): same answer
        p2, _ = check_actors.check(self.aj, self.O); self.assertEqual(p, p2)
        # the dumper itself dropped an actor: the export agrees with actors.json, the dumper's own count does not
        open(os.path.join(self.X, "extract.log"), "w").write("Exports: %d\n" % (len(tiny_dump()) + 1))
        self.assertEqual(subprocess.run([sys.executable, os.path.join(HERE, "check_actors.py"), self.X, self.O], capture_output=True).returncode, 1)

class Readers(unittest.TestCase):
    """readers of an export must see the level actors of ALL THREE buckets (a heavy actor is in bundle/level/bsp.json.gz, not map.json)"""
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="utcc_test_"); X = os.path.join(self.d, "extract", "DM-Tiny"); os.makedirs(X)
        json.dump(tiny_dump(), open(os.path.join(X, "actors.json"), "w")); self.out = os.path.join(self.d, "out")
        r = subprocess.run([sys.executable, os.path.join(REPO, "mapsrc.py"), "export", X, self.out, "--gametype", "Deathmatch"], capture_output=True, text=True)
        if r.returncode != 0: self.skipTest("tiny dump is not exportable: " + (r.stderr or r.stdout)[-200:])
        self.O = os.path.join(self.out, "DM-Tiny")
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)
    def heavy(self, cls_suffix):
        """move (or add, for a class the tiny map lacks) one level actor into the bsp bucket"""
        mp = os.path.join(self.O, "mapsrc", "map.json"); m = json.load(open(mp))
        a = next((o for o in m["actors"] if o["class"].endswith(cls_suffix)), None)
        if a is None: a = {"$root": "level", "class": "/Script/Engine." + cls_suffix, "id": cls_suffix + "_9", "name": cls_suffix + "_9", "flags": 8, "props": {}}
        else: m["actors"].remove(a); json.dump(m, open(mp, "w"))
        bp = os.path.join(self.O, "bundle", "level", "bsp.json.gz"); b = json.loads(gzip.open(bp).read().decode()); b["objects"].append(a)
        with gzip.GzipFile(bp, "wb", mtime=0) as f: f.write(json.dumps(b).encode())
    def run_py(self, *args):
        r = subprocess.run([sys.executable] + list(args), capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr[-400:]); return r.stdout
    def test_level_actors_helper(self):
        n = len(mapsrc.level_actors(self.O)[1]); self.heavy("PointLight")
        self.assertEqual(len(mapsrc.level_actors(self.O)[1]), n)                        # moved, still seen
        self.assertEqual(len(mapsrc.load_all_buckets(self.O)[0]["actors"]), n - 0 - 1)  # ... although map.json has one actor less
    def test_level_actors_from_tarball(self):
        n = len(mapsrc.level_actors(self.O)[1]); shutil.rmtree(os.path.join(self.O, "bundle"))     # tarball only
        self.assertEqual(len(mapsrc.level_actors(self.O)[1]), n)
    def test_viewpoints(self):
        o1 = os.path.join(self.d, "v1.json"); o2 = os.path.join(self.d, "v2.json")
        self.run_py(os.path.join(REPO, "viewpoints.py"), self.O, o1); self.heavy("PlayerStart")
        self.run_py(os.path.join(REPO, "viewpoints.py"), self.O, o2)
        a, b = json.load(open(o1))["viewpoints"], json.load(open(o2))["viewpoints"]
        self.assertTrue(any(v["kind"] == "player_start" for v in a)); self.assertEqual(a, b)   # a heavy PlayerStart still gives its viewpoint
    def test_mapsrc_compare(self):
        self.heavy("PointLight"); out = self.run_py(os.path.join(REPO, "mapsrc_compare.py"), self.O, self.O)
        self.assertIn("2 actors", out.splitlines()[0], out)                              # both actors counted, one of them from bsp.json.gz
    def test_umap_actor_order_counts_bundle_actors(self):
        sys.path.insert(0, os.path.join(REPO, "tools")); import umap_actor_order; self.heavy("PointLight")
        import io, contextlib; buf = io.StringIO()
        with contextlib.redirect_stdout(buf): umap_actor_order.apply(["PointLight_1", "PlayerStart_0"], os.path.join(self.O, "mapsrc"))
        self.assertIn("bsp/nav bucket (not reordered here): 1, 1 of them listed", buf.getvalue())
    def test_matinee_size(self):
        self.heavy("MatineeActor")
        out = self.run_py(os.path.join(REPO, "tools", "batch59", "audit", "matinee_size.py"), self.out)
        self.assertIn("DM-Tiny 1", out)

class DumperNames(unittest.TestCase):
    """tools/utcc/dumper_names_check.py: the same-short-name rule of the dumper"""
    def mk(self, d, entries):
        os.makedirs(os.path.join(d, "materials")); man = []
        for path, f in entries:
            open(os.path.join(d, f), "w").write(path); man.append({"path": path, "kind": "material", "file": f, "name": "M_Glass"})
        json.dump(man, open(os.path.join(d, "manifest.json"), "w"))
    def test_rule(self):
        import dumper_names_check as c
        d = tempfile.mkdtemp(prefix="utcc_test_")
        try:
            a, b = "/Game/A/M_Glass", "/Game/B/M_Glass"; suf = hashlib.sha1(b.encode()).hexdigest()[:8]
            self.mk(os.path.join(d, "ok"), [(a, "materials/M_Glass.json"), (b, "materials/M_Glass__%s.json" % suf)])
            self.assertEqual(c.manifest_problems(os.path.join(d, "ok")), ([], 1))
            self.mk(os.path.join(d, "old"), [(a, "materials/M_Glass.json"), (b, "materials/M_Glass.json")])   # what the old dumper wrote
            self.assertTrue(any("holds 2 package paths" in x for x in c.manifest_problems(os.path.join(d, "old"))[0]))
            self.mk(os.path.join(d, "bad"), [(a, "materials/M_Glass.json"), (b, "materials/M_Glass__deadbeef.json")])
            self.assertTrue(any("suffix" in x for x in c.manifest_problems(os.path.join(d, "bad"))[0]))
            self.assertEqual(c.tree_diff(os.path.join(d, "ok"), os.path.join(d, "ok")), [])
            self.assertIn("manifest.json", c.tree_diff(os.path.join(d, "ok"), os.path.join(d, "old")))
        finally: shutil.rmtree(d, ignore_errors=True)

class Gametype(unittest.TestCase):
    def test_table(self):
        c = gametypes.canonical
        for name, man, want in [("DM-A", "TDM,DM", "Deathmatch"), ("DM-A", "ELI,TDM,DM", "Deathmatch"), ("Foo", "TDM,DM", "TeamDeathmatch"),
                                ("CTF-A", "CTF,iCTF,SB", "CTF"), ("CTF-A", "iCTF", "CTF"), ("AS-A-2021", "AS2", "Assault"), ("Meltdown", "AS", "Assault"),
                                ("BT-A", "BT", "BunnyTrack"), ("BR-A", "BR", "BombingRun"), ("CL-A", "CL", "Clutch"), ("KO-AW-A-v8", "DM", "KnockOut"),
                                ("DM-A", "ELI", "Elimination"), ("DM-A", "DUEL", "Duel"), ("DM-A", "TDM", "TeamDeathmatch"), ("DOM-A", "DOM", "Domination"),
                                ("U1-01-A", "U1", "Misc"), ("Foo", "", "Misc"), ("CTF-A", "", "CTF"), ("Foo", "XYZ,DM", "Misc"), ("DM-A__utcc12", "DM,TDM", "Deathmatch")]:
            self.assertEqual(c(name, man), want, (name, man))
        for v in set(gametypes.GT.values()): self.assertRegex(v, r"^[A-Za-z0-9]+$")

class Names(unittest.TestCase):
    def test_pub_names_and_tags(self):
        self.assertEqual(utcc_lib.pub_name("DM-Mythic", "1579"), "DM-Mythic__utcc1579")
        self.assertEqual(utcc_lib.pub_name("CTF-Utulek-WindowsNoEditor (1)", "1108"), "CTF-Utulek__utcc1108")
        self.assertEqual(utcc_lib.split_name("DM-Mythic__utcc1579"), ("DM-Mythic", "1579")); self.assertEqual(utcc_lib.split_name("DM-Mythic"), ("DM-Mythic", None))
        t = utcc_lib.oci_tag("DM-Mythic__utcc1579"); self.assertEqual(t, "dm-mythic__utcc1579-v1"); self.assertRegex(t, r"^[a-z0-9][a-z0-9._-]*-v[0-9]+$")
        self.assertEqual(t, mapsrc.oci_tag("DM-Mythic__utcc1579")); self.assertTrue(utcc_lib.CLEAN.match("DM-Mythic__utcc1579"))
    def test_repo_table(self):
        cfg = utcc_lib.load_config(); env = {"UTCC_REPOS_DIR": "/r", "UTCC_REPO_MISC": "/elsewhere/misc"}
        r = lambda n, g: utcc_lib.repo_for(n, g, cfg, env)
        self.assertEqual((r("CTF-A", "CTF")["repo"], r("CTF-A", "CTF")["path"], r("CTF-A", "CTF")["clone"]), ("ut4-hub/ut4-mapsrc-ctf", "CTF/CTF-A", "/r/ut4-mapsrc-ctf"))
        # routing is by the record's GAMETYPE (= the top folder), never by the name prefix
        for n, g, k in (("iCTF-A", "CTF", "ctf"), ("DM-NamedButCTF", "CTF", "ctf"), ("NoPrefix", "CTF", "ctf"), ("DM-A__utcc5", "Elimination", "dm"),
                        ("DUEL-A", "Duel", "dm"), ("TDM-A", "TeamDeathmatch", "dm"), ("Foo", "Deathmatch", "dm"), ("X", "Showdown", "dm"),
                        ("DM-NamedButDom", "Domination", "misc"), ("CTF-NamedButFR", "FlagRun", "misc"), ("AS-A", "Assault", "misc"),
                        ("BT-A", "BunnyTrack", "misc"), ("BR-A", "BombingRun", "misc"), ("CL-A", "Clutch", "misc"), ("KO-A", "KnockOut", "misc"),
                        ("S-A", "Siege", "misc"), ("U1-A", "Misc", "misc"), ("X-Y", None, "misc")):
            self.assertEqual(r(n, g)["key"], k, (n, g))
        # every gametype of the fixed table lands in exactly one repo, and a repo's folders are disjoint from the others'
        owner = {g: r("Any-Name", g)["key"] for g in gametypes.KNOWN}
        self.assertEqual(sorted(g for g, k in owner.items() if k == "ctf"), ["CTF"])
        self.assertEqual(sorted(g for g, k in owner.items() if k == "dm"), ["Deathmatch", "Duel", "Elimination", "Showdown", "TeamDeathmatch"])
        self.assertEqual(r("DM-A", "CTF")["path"], "CTF/DM-A")
        self.assertEqual(r("AS-A", "Assault")["clone"], "/elsewhere/misc")
        # a first-letter split is a table edit
        cfg2 = json.loads(json.dumps(cfg)); cfg2["repos"]["dm2"] = dict(cfg["repos"]["dm"], repo="ut4-hub/ut4-mapsrc-dm-n-z")
        cfg2["rules"].insert(0, {"gametype": ["Deathmatch"], "letters": "N-Z", "repo": "dm2"})
        self.assertEqual(utcc_lib.repo_for("DM-Zeta", "Deathmatch", cfg2, env)["key"], "dm2"); self.assertEqual(utcc_lib.repo_for("DM-Alpha", "Deathmatch", cfg2, env)["key"], "dm")

class PublishDry(unittest.TestCase):
    """publish_utcc.sh in its default (dry) mode against local fixtures: the lines it prints, and proof that it can
    not publish - git, oras and gh on PATH are stubs that log every call; clones, state and remotes stay untouched"""
    def setUp(self):
        self.d = d = tempfile.mkdtemp(prefix="utcc_pub_"); self.out = os.path.join(d, "out"); self.ready = os.path.join(d, "ready"); os.makedirs(self.ready)
        self.bin = os.path.join(d, "bin"); os.makedirs(self.bin); self.calls = os.path.join(d, "calls.log")
        for t in ("git", "oras", "gh", "ssh"):
            open(os.path.join(self.bin, t), "w").write("#!/bin/sh\necho \"%s $*\" >> '%s'\nexit 0\n" % (t, self.calls)); os.chmod(os.path.join(self.bin, t), 0o755)
        self.clones = os.path.join(d, "clones"); os.makedirs(os.path.join(self.clones, "ut4-mapsrc-dm", "keep")); open(os.path.join(self.clones, "ut4-mapsrc-dm", "keep", "f"), "w").write("x")
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)
    def make(self, name, gametype="Deathmatch", status="ready", rtype="mapsrc-only", big=False, **over):
        X = os.path.join(self.d, "extract", name); os.makedirs(X)
        dump = tiny_dump()
        if big: dump[2]["Properties"]["Tag"] = "".join(hashlib.sha256(str(i).encode()).hexdigest() for i in range(2000))
        json.dump(dump, open(os.path.join(X, "actors.json"), "w")); py = [sys.executable, os.path.join(REPO, "mapsrc.py")]
        subprocess.run(py + ["export", X, self.out, "--gametype", gametype, "--utcc", "https://utcustomcontent.com/version/1/file"], check=True, capture_output=True)
        O = os.path.join(self.out, name); tar = os.path.join(O, name + ".mapsrc-bundle.tar.gz")
        subprocess.run(py + ["verify", os.path.join(X, "actors.json"), O, tar, "--record"], check=True, capture_output=True)
        b = json.load(open(os.path.join(O, "mapsrc", "bundle.json")))
        rec = {"map": name, "status": status, "record_type": rtype, "host": "local", "paks": {}, "mapsrc": os.path.join(O, "mapsrc"), "origin": "utcc-extract",
               "bundle": {"path": tar, "sha256": b["sha256"], "size": b["size"], "ref": b["oci"]["ref"]}, "gametype": gametype, "roundtrip_lossless": True,
               "mapsrc_text_sha256": utcc_lib.text_sha(os.path.join(O, "mapsrc")), "mapsrc_assets_sha256": "a" * 64, "dump_version": 2, "author": "A",
               "utcc_url": "https://utcustomcontent.com/version/1/file", "utcc_ids": ["1"], "source_pak": {"name": name + "-WindowsNoEditor.pak"}}
        rec.update(over); json.dump(rec, open(os.path.join(self.ready, name + ".json"), "w")); return rec
    def run_pub(self, *args, state=None, cfg=None):
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"], STAGE=os.path.join(self.d, "stage"), STATE=state or os.path.join(self.d, "state.json"),
                   UTCC_REPOS_DIR=self.clones, MAPSRC_REPO=os.path.join(self.clones, "no-such-index-clone"), HOME=os.path.join(self.d, "home"), KEEP_STAGE="1")
        if cfg: env["UTCC_REPOS_CONFIG"] = cfg
        return subprocess.run(["bash", os.path.join(REPO, "publish_utcc.sh")] + list(args) + [self.ready], env=env, capture_output=True, text=True)
    def snapshot(self):
        return sorted((os.path.relpath(os.path.join(rt, f), self.d)) for rt, _d, fs in os.walk(self.d) for f in fs
                      if not os.path.relpath(rt, self.d).startswith(("stage", "extract", "out", "ready", "bin")))
    def test_dry_lines_and_no_publish(self):
        self.make("DM-Tiny"); self.make("CTF-Tiny__utcc7", gametype="CTF"); self.make("AS-Held", gametype="Assault", status="pending")
        self.make("FR-Playable", gametype="FlagRun", rtype=None); self.make("DM-BadRef"); self.make("BT-Raw", gametype="BT")
        r = json.load(open(os.path.join(self.ready, "DM-BadRef.json"))); r["bundle"]["ref"] = "ghcr.io/ut4-hub/mapsrc/dm-badref:v1"; json.dump(r, open(os.path.join(self.ready, "DM-BadRef.json"), "w"))
        before = self.snapshot(); p = self.run_pub(); o = p.stdout
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertRegex(o, r"DRY bundle DM-Tiny -> ghcr\.io/ut4-hub/mapsrc:dm-tiny-v1 sha256=")
        self.assertRegex(o, r"DRY mapsrc DM-Tiny -> ut4-hub/ut4-mapsrc-dm:main Deathmatch/DM-Tiny/mapsrc files=\d+ bytes=\d+ \[new\]")
        self.assertRegex(o, r"DRY index  DM-Tiny -> ut4-hub/ut4-map-sources:mapsrc-59 Deathmatch/DM-Tiny/index\.json \[new\]")
        self.assertRegex(o, r"DRY bundle CTF-Tiny__utcc7 -> ghcr\.io/ut4-hub/mapsrc:ctf-tiny__utcc7-v1 ")
        self.assertRegex(o, r"DRY mapsrc CTF-Tiny__utcc7 -> ut4-hub/ut4-mapsrc-ctf:main CTF/CTF-Tiny__utcc7/mapsrc ")
        self.assertRegex(o, r"REFUSE DM-BadRef: bundle ref"); self.assertRegex(o, r"REFUSE BT-Raw: gametype 'BT' is not in the fixed table"); self.assertNotIn("AS-Held ->", o); self.assertNotIn("FR-Playable ->", o)
        self.assertRegex(o, r"done: records=6 bundles=2 mapsrc=2 mapsrc-unchanged=0 index=2 refused=2 failed=0 pending-records=1 not-mapsrc-only=1 dry=1")
        # nothing that could publish was even called, nothing was written outside $STAGE, no state file appeared
        self.assertFalse(os.path.exists(self.calls), open(self.calls).read() if os.path.exists(self.calls) else "")
        self.assertEqual(before, self.snapshot()); self.assertFalse(os.path.exists(os.path.join(self.d, "state.json")))
        e = json.load(open(os.path.join(self.d, "stage", "index", "CTF", "CTF-Tiny__utcc7", "index.json")))
        self.assertEqual((e["map"], e["pak_map_name"], e["source"]["repo"], e["source"]["path"], e["bundle"]["ref"]),
                         ("CTF-Tiny__utcc7", "CTF-Tiny", "ut4-hub/ut4-mapsrc-ctf", "CTF/CTF-Tiny__utcc7/mapsrc", "ghcr.io/ut4-hub/mapsrc:ctf-tiny__utcc7-v1"))
    def test_dry_guard_refuses_git_oras_gh(self):
        """the guard itself: with DRY=1 the functions the script defines refuse push/commit/clone and every oras/gh call"""
        src = open(os.path.join(REPO, "publish_utcc.sh")).read(); i = src.index("if [ $DRY = 1 ]; then"); j = src.index("else P=\"\"; fi", i)
        sh = "DRY=1\n" + src[i:j] + "fi\nfor c in 'git push origin main' 'git -C /x commit -m m' 'git clone u d' 'git -C /x add -A' 'git -C /x fetch origin' 'oras push r f' 'oras login ghcr.io' 'gh auth token'; do $c >/dev/null 2>&1; echo \"$c -> $?\"; done\n"
        p = subprocess.run(["bash", "-c", sh], env=dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"]), capture_output=True, text=True)
        self.assertEqual(p.stdout.count("-> 99"), 8, p.stdout + p.stderr); self.assertFalse(os.path.exists(self.calls))
    def test_gz_rule_changed_text_and_replacement(self):
        cfg = json.load(open(os.path.join(HERE, "utcc_repos.json"))); cfg["gz_over_mb"] = 0.05; cp = os.path.join(self.d, "cfg.json"); json.dump(cfg, open(cp, "w"))
        rec = self.make("DM-Big", big=True)
        # the repo already holds the first version of the text; the state says a first bundle was published
        first = os.path.join(self.clones, "ut4-mapsrc-dm", "Deathmatch", "DM-Big", "mapsrc"); shutil.copytree(rec["mapsrc"], first); open(os.path.join(first, "index.json"), "a").write(" ")
        st = os.path.join(self.d, "st.json"); json.dump({"bundle:DM-Big": "0" * 64, "digest:DM-Big": "sha256:" + "1" * 64}, open(st, "w")); st0 = open(st).read()
        o = self.run_pub(state=st, cfg=cp).stdout
        self.assertRegex(o, r"DRY bundle DM-Big -> .*\(replaces 000000000000 under the same tag; dump_version 2\)")
        self.assertRegex(o, r"DRY mapsrc DM-Big -> .* gz\[map\.json 0->0 MB\] \[changed\]"); self.assertEqual(st0, open(st).read())
        S = os.path.join(self.d, "stage", "mapsrc", "DM-Big"); self.assertTrue(os.path.exists(os.path.join(S, "map.json.gz"))); self.assertFalse(os.path.exists(os.path.join(S, "map.json")))
        # the staged tree (as it would be committed) still verifies LOSSLESS against the dump
        v = subprocess.run([sys.executable, os.path.join(REPO, "mapsrc.py"), "verify", os.path.join(self.d, "extract", "DM-Big", "actors.json"), S, rec["bundle"]["path"]], capture_output=True, text=True)
        self.assertIn("LOSSLESS", v.stdout, v.stdout + v.stderr)
        # a record whose text changed after it was written is refused
        open(os.path.join(rec["mapsrc"], "index.json"), "a").write("\n")
        self.assertRegex(self.run_pub(state=st, cfg=cp).stdout, r"REFUSE mapsrc DM-Big: text differs from the record")

class Migrate(unittest.TestCase):
    """utcc_migrate_repos.py: the plan read from the clones, the index / state retargeting, and a dry run that changes nothing"""
    def setUp(self):
        self.d = d = tempfile.mkdtemp(prefix="utcc_mig_"); self.env = {"UTCC_REPOS_DIR": d}
        for repo, paths in (("ut4-mapsrc-ctf", ["CTF/CTF-A"]), ("ut4-mapsrc-dm", ["Deathmatch/DM-A", "CTF/DM-ButCTF", "Domination/DM-Dom"]),
                            ("ut4-mapsrc-misc", ["Assault/AS-A", "Deathmatch/NoPrefix", "Elimination/X", "CTF/Y", "FlagRun/Blockout"])):
            for p in paths:
                os.makedirs(os.path.join(d, repo, p, "mapsrc")); open(os.path.join(d, repo, p, "mapsrc", "bundle.json"), "w").write("{}")
    def tearDown(self): shutil.rmtree(self.d, ignore_errors=True)
    def test_plan_index_state(self):
        import utcc_migrate_repos as mg
        cfg = utcc_lib.load_config(); mv = mg.plan_moves(cfg, self.env)
        self.assertEqual(sorted(mv), sorted([("DM-ButCTF", "CTF/DM-ButCTF", "dm", "ctf"), ("DM-Dom", "Domination/DM-Dom", "dm", "misc"),
                                             ("NoPrefix", "Deathmatch/NoPrefix", "misc", "dm"), ("X", "Elimination/X", "misc", "dm"), ("Y", "CTF/Y", "misc", "ctf")]))
        ip = os.path.join(self.d, "index.json")
        json.dump({"map": "Y", "source": {"repo": "ut4-hub/ut4-mapsrc-misc", "branch": "main", "path": "CTF/Y/mapsrc", "url": "https://github.com/ut4-hub/ut4-mapsrc-misc/tree/main/CTF/Y/mapsrc", "files": 3}}, open(ip, "w"))
        new = dict(cfg["repos"]["ctf"], path="CTF/Y")
        self.assertTrue(mg.retarget_index(ip, new)); e = json.load(open(ip))
        self.assertEqual(e["source"], {"repo": "ut4-hub/ut4-mapsrc-ctf", "branch": "main", "path": "CTF/Y/mapsrc", "url": "https://github.com/ut4-hub/ut4-mapsrc-ctf/tree/main/CTF/Y/mapsrc", "files": 3})
        self.assertFalse(mg.retarget_index(ip, new))             # idempotent
        st = {"mapsrc:Y": "t|ut4-hub/ut4-mapsrc-misc|CTF/Y|sha256:d", "path:Y": "ut4-hub/ut4-mapsrc-misc|CTF/Y", "index:Y": "t|b|sha256:d|ut4-hub/ut4-mapsrc-misc|CTF/Y",
              "bundle:Y": "b", "mapsrc:AS-A": "t|ut4-hub/ut4-mapsrc-misc|Assault/AS-A|d"}
        self.assertEqual(mg.retarget_state(st, mv, cfg), 3)
        self.assertEqual((st["mapsrc:Y"], st["path:Y"], st["index:Y"]), ("t|ut4-hub/ut4-mapsrc-ctf|CTF/Y|sha256:d", "ut4-hub/ut4-mapsrc-ctf|CTF/Y", "t|b|sha256:d|ut4-hub/ut4-mapsrc-ctf|CTF/Y"))
        self.assertEqual(st["mapsrc:AS-A"], "t|ut4-hub/ut4-mapsrc-misc|Assault/AS-A|d"); self.assertEqual(mg.retarget_state(st, mv, cfg), 0)
    def test_dry_run_changes_nothing(self):
        snap = lambda: sorted(os.path.relpath(os.path.join(rt, f), self.d) for rt, _d, fs in os.walk(self.d) for f in fs)
        before = snap(); b = os.path.join(self.d, "bin"); os.makedirs(b); log = os.path.join(self.d, "calls.log")
        open(os.path.join(b, "git"), "w").write("#!/bin/sh\necho \"git $*\" >> '%s'\nexit 0\n" % log); os.chmod(os.path.join(b, "git"), 0o755)
        p = subprocess.run([sys.executable, os.path.join(HERE, "utcc_migrate_repos.py"), "--state", os.path.join(self.d, "no-state.json")],
                           env=dict(os.environ, PATH=b + os.pathsep + os.environ["PATH"], UTCC_REPOS_DIR=self.d, MAPSRC_REPO=os.path.join(self.d, "no-index")), capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr); self.assertIn("COUNT ut4-hub/ut4-mapsrc-misc -> ut4-hub/ut4-mapsrc-dm: 2", p.stdout)
        self.assertIn("COUNT ut4-hub/ut4-mapsrc-dm -> ut4-hub/ut4-mapsrc-ctf: 1", p.stdout); self.assertIn("TOTAL maps to move: 5", p.stdout)
        self.assertFalse(os.path.exists(log)); self.assertEqual(before, [x for x in snap() if x != os.path.join("bin", "git")])

if __name__ == "__main__":
    import warnings; warnings.simplefilter("ignore", ResourceWarning)
    unittest.main(verbosity=1, warnings="ignore")
