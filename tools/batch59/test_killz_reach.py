"""Regression for killz_reach.py: synthetic mapsrc, no game data.  python3 -I -m unittest test_killz_reach  (from tools/batch59)"""
import gzip, json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import killz_reach as k


def comp(i, loc):
    return {"id": i, "class": "/Script/Engine.SceneComponent", "props": {"RelativeLocation": dict(zip("XYZ", loc))}}


def actor(cls, name, loc):
    return {"class": cls, "name": name, "props": {"RootComponent": {"$ref": name + ".C"}}, "sub": [comp(name + ".C", loc)]}


def quad(z, size=400.0):
    P = [(0, 0), (size, 0), (size, size), (0, size)]
    return [{"Position": {"X": x, "Y": y, "Z": z}} for x, y in P]


def build(root, author=None, floors=(), nodes=((0, 0, 100),), extra=(), start_z=100.0):
    os.makedirs(os.path.join(root, "mapsrc")); os.makedirs(os.path.join(root, "bundle", "level"))
    ws = {"class": "/Script/UnrealTournament.UTWorldSettings", "name": "UTWorldSettings", "props": {}}
    if author is not None:
        ws["props"]["KillZ"] = author
    acts = [ws, actor("/Script/UnrealTournament.UTTeamPlayerStart", "S1", (0, 0, start_z))] + list(extra)
    for fn, obj in (("map.json", {"actors": acts}), ("landscape.json", {"components": []})):
        with open(os.path.join(root, "mapsrc", fn), "w") as f:
            json.dump(obj, f)
    V, N = [], []
    for z in floors:
        N.append({"NumVertices": 4, "iVertexIndex": len(V), "iSurf": 0, "Plane": {"Z": 1.0}}); V += quad(z)
    model = {"class": "/Script/Engine.Model", "data": {"VertexBuffer": {"Vertices": V}, "Nodes": N, "Surfs": [{"PolyFlags": 0}]}}
    with gzip.open(os.path.join(root, "bundle", "level", "bsp.json.gz"), "wt") as f:
        json.dump({"objects": [model]}, f)
    spec = [{"props": {"JumpStart": {"X": a, "Y": b, "Z": c}, "JumpEnd": {"X": a + 50, "Y": b, "Z": c}}} for a, b, c in nodes]
    with gzip.open(os.path.join(root, "bundle", "level", "nav.json.gz"), "wt") as f:
        json.dump({"objects": [{"sub": [{"sub": spec}]}]}, f)


class T(unittest.TestCase):
    def run_case(self, ours, **kw):
        with tempfile.TemporaryDirectory() as d:
            build(d, **kw)
            return k.check(d, ours)

    def test_floor_in_band_fails(self):
        r = self.run_case(-500, author=-3000, floors=(0, -1200))
        self.assertEqual(r["verdict"], "FAIL"); self.assertEqual(r["hits"][0][0], "bsp")

    def test_floor_above_ours_ok(self):
        self.assertEqual(self.run_case(-500, author=-3000, floors=(0, -300))["verdict"], "OK")

    def test_floor_below_author_ok(self):
        self.assertEqual(self.run_case(-500, author=-1000, floors=(0, -1200))["verdict"], "OK")

    def test_ours_not_above_author_ok(self):
        self.assertEqual(self.run_case(-500, author=-500, floors=(-600,))["verdict"], "OK")

    def test_default_author_is_unbounded_below(self):
        self.assertEqual(self.run_case(-500, floors=(0, -1200))["verdict"], "FAIL")

    def test_start_below_ours_fails(self):
        r = self.run_case(500, author=-3000, floors=(0,), start_z=100)
        self.assertEqual(r["verdict"], "FAIL")

    def test_sky_shell_far_below_ignored(self):
        r = self.run_case(-500, author=-10000, floors=(0, -6000))
        self.assertEqual(r["verdict"], "OK"); self.assertEqual(r["ignored_far"], 1)

    def test_stray_pickup_flagged(self):
        p = actor("/Game/X/Health_Medium.Health_Medium_C", "H1", (90000, 0, -1200))
        r = self.run_case(-500, author=-3000, floors=(0,), extra=[p])
        self.assertEqual(r["verdict"], "FAIL"); self.assertIn("(stray)", r["hits"][0][0])

    def test_unreadable_is_fail(self):
        with tempfile.TemporaryDirectory() as d:
            build(d, author=-3000, floors=(0,))
            os.remove(os.path.join(d, "bundle", "level", "nav.json.gz"))
            self.assertEqual(k.check(d, -500)["verdict"], "FAIL")
            self.assertEqual(k.check(d, None)["verdict"], "FAIL")
        self.assertEqual(k.check("/nonexistent-dir", -500)["verdict"], "FAIL")

    def test_liquid_volume_in_band_fails(self):
        v = actor("/Script/UnrealTournament.UTWaterVolume", "W1", (0, 0, -1500))
        v["props"]["BrushComponent"] = {"$ref": "W1.B"}
        v["sub"].append({"id": "W1.B", "class": "/Script/Engine.BrushComponent", "props": {"RelativeLocation": {"X": 0, "Y": 0, "Z": -1500}},
                         "sub": [{"props": {"AggGeom": {"ConvexElems": [{"VertexData": [
                             {"X": x, "Y": y, "Z": z} for x in (-100, 100) for y in (-100, 100) for z in (-100, 100)]}]}}}]})
        r = self.run_case(-500, author=-3000, floors=(0,), extra=[v])
        self.assertEqual(r["verdict"], "FAIL"); self.assertTrue(r["hits"][0][0].startswith("volume"))

    def mesh(self, loc):
        a = actor("/Script/Engine.StaticMeshActor", "M1", loc)
        a["sub"][0]["class"] = "/Script/Engine.StaticMeshComponent"
        a["sub"][0]["props"]["StaticMesh"] = {"$path": "/Game/Some/SM_Rock"}
        return a

    def test_unmeasured_mesh_in_play_box_is_unsure(self):
        r = self.run_case(-500, author=-3000, floors=(0,), extra=[self.mesh((450, -450, -1500))])
        self.assertEqual(r["verdict"], "UNSURE")

    def test_unmeasured_mesh_under_floor_is_ok(self):
        # a floor above the kill height within reach of the mesh covers it
        self.assertEqual(self.run_case(-500, author=-3000, floors=(0, -300), extra=[self.mesh((50, 50, -1500))])["verdict"], "OK")

    def test_unmeasured_mesh_outside_play_box_ok(self):
        r = self.run_case(-500, author=-3000, floors=(0,), extra=[self.mesh((90000, 90000, -1500))])
        self.assertEqual(r["verdict"], "OK")

    def test_gate_accepts_ok_for_exactly_this_sha(self):
        with tempfile.TemporaryDirectory() as d:
            build(os.path.join(d, "FR-T"), author=-3000, floors=(0, -300))
            sha = "a" * 64
            ok, note, line = k.gate(d, None, "FR-T", sha, "", ours=-500)
            self.assertTrue(ok); self.assertTrue(line.startswith("FR-T\t" + sha + "\tKILLZ-REACH OK"))
            self.assertFalse(k.gate(d, None, "FR-T", "", "", ours=-500)[0])          # no sha = no verdict

    def test_gate_refuses_fail_and_unsure(self):
        with tempfile.TemporaryDirectory() as d:
            build(os.path.join(d, "FR-F"), author=-3000, floors=(0, -1200))
            build(os.path.join(d, "FR-U"), author=-3000, floors=(0,), extra=[self.mesh((450, -450, -1500))])
            sha = "b" * 64
            for m, word in (("FR-F", "FAIL"), ("FR-U", "UNSURE")):
                ok, note, line = k.gate(d, None, m, sha, "", ours=-500)
                self.assertFalse(ok); self.assertTrue(line.startswith("KILLZ-REACH %s\t%s" % (word, m)))
            self.assertFalse(k.gate(d, None, "FR-F", sha, "", ours=None)[0])          # no measured kill height
            self.assertFalse(k.gate(d, None, "FR-Missing", sha, "", ours=-500)[0])    # unreadable

    def test_gate_reviewed_acceptance_only_for_same_sha(self):
        with tempfile.TemporaryDirectory() as d:
            build(os.path.join(d, "FR-F"), author=-3000, floors=(0, -1200))
            sha = "c" * 64
            line = "FR-F\t%s\tKILLZ-REACH ACCEPTED reviewer 2026-12-26: pit is closed by a wall\n" % sha
            self.assertTrue(k.gate(d, None, "FR-F", sha, line, ours=-500)[0])
            self.assertFalse(k.gate(d, None, "FR-F", "d" * 64, line, ours=-500)[0])
            self.assertFalse(k.gate(d, None, "FR-F", sha, "FR-F\t%s\tKILLZ-REACH OK x\n" % sha, ours=-500)[0])   # an OK line is not an acceptance of a FAIL

    def test_png_filters(self):
        import struct, zlib
        w, h = 3, 2
        raw = b"".join(bytes([f]) + bytes(range(1, 2 * w + 1)) for f in (0, 1))
        def ch(t, b): return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b))
        png = b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 16, 0, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.png")
            with open(p, "wb") as f:
                f.write(png)
            W, H, g = k.read_png16(p)
            self.assertEqual((W, H), (3, 2)); self.assertEqual(g[0], [0x0102, 0x0304, 0x0506])
            self.assertEqual(g[1][0], 0x0102)


if __name__ == "__main__":
    unittest.main()
