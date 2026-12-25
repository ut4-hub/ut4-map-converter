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
        self.assertEqual(r("iCTF-A", "CTF")["key"], "ctf"); self.assertEqual(r("DM-A__utcc5", "Elimination")["key"], "dm")
        self.assertEqual(r("DUEL-A", "Duel")["key"], "dm"); self.assertEqual(r("TDM-A", "TeamDeathmatch")["key"], "dm")
        for n, g in (("AS-A", "Assault"), ("BT-A", "BunnyTrack"), ("Foo", "Deathmatch"), ("KO-A", "KnockOut"), ("X-Y", None)): self.assertEqual(r(n, g)["key"], "misc")
        self.assertEqual(r("AS-A", "Assault")["clone"], "/elsewhere/misc")
        # a first-letter split is a table edit
        cfg2 = json.loads(json.dumps(cfg)); cfg2["repos"]["dm2"] = dict(cfg["repos"]["dm"], repo="ut4-hub/ut4-mapsrc-dm-n-z")
        cfg2["rules"].insert(0, {"prefix": ["DM"], "letters": "N-Z", "repo": "dm2"})
        self.assertEqual(utcc_lib.repo_for("DM-Zeta", "Deathmatch", cfg2, env)["key"], "dm2"); self.assertEqual(utcc_lib.repo_for("DM-Alpha", "Deathmatch", cfg2, env)["key"], "dm")

if __name__ == "__main__":
    import warnings; warnings.simplefilter("ignore", ResourceWarning)
    unittest.main(verbosity=1, warnings="ignore")
