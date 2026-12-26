#!/usr/bin/env python3
"""test_nav_bounds_guard.py - nav_bounds_guard.py on a dump cut to the shape of a real one (a NavMeshBoundsVolume with its BrushComponent and
BodySetup hull) and on the numbers of FR-Decimatus-Beta005W (arena box, 6754 nodes against the author's 451)."""
import os, sys, json, gzip, tempfile, unittest, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import nav_bounds_guard as g


def hull(hx, hy, hz):
    return [{"X": sx * hx, "Y": sy * hy, "Z": sz * hz} for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]


def dump(boxes):
    """export list: [vol, brush component, body setup] per box, the component points at the body setup by export index"""
    ex = []
    for i, h in enumerate(boxes):
        ex.append({"Type": "NavMeshBoundsVolume", "Name": "NavMeshBoundsVolume_%d" % i})
        ex.append({"Type": "BodySetup", "Name": "BodySetup_%d" % i, "Properties": {"AggGeom": {"ConvexElems": [{"VertexData": hull(*h)}]}}})
        ex.append({"Type": "BrushComponent", "Outer": "NavMeshBoundsVolume_%d" % i,
                   "Properties": {"BrushBodySetup": {"ObjectPath": "Pkg.%d" % (len(ex) - 1)}, "RelativeScale3D": {"X": 1, "Y": 1, "Z": 1}}})
    return ex


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def write(self, name, obj):
        p = os.path.join(self.d, name); json.dump(obj, open(p, "w")); return p

    def test_source_volumes_read(self):
        h = g.source_volumes(self.write("a.json", dump([(14525, 6301, 2315)])))
        self.assertEqual(len(h), 1); self.assertEqual([round(x) for x in h[0]], [14525, 6301, 2315])

    def test_arena_box_with_author_volumes_fails(self):
        v = g.bounds_verdict(["NavMeshBounds_Arena"], g.source_volumes(self.write("a.json", dump([(14525, 6301, 2315)]))))
        self.assertTrue(v.startswith("NAV-BOUNDS-CHECK FAIL"), v); self.assertIn("14525", v)

    def test_author_volume_in_level_ok(self):
        v = g.bounds_verdict(["NavMeshBounds_Src0_NavMeshBoundsVolume_3"], g.source_volumes(self.write("a.json", dump([(14525, 6301, 2315)]))))
        self.assertTrue(v.startswith("NAV-BOUNDS-CHECK OK"), v)
        v = g.bounds_verdict(["NavMeshBoundsVolume_3"], [(1.0, 1.0, 1.0)])           # the author's own volume came with the level
        self.assertTrue(v.startswith("NAV-BOUNDS-CHECK OK"), v)

    def test_arena_box_without_author_volumes_is_na(self):          # nothing better to build on: no FAIL
        self.assertTrue(g.bounds_verdict(["NavMeshBounds_Arena"], g.source_volumes(self.write("b.json", dump([]))))
                        .startswith("NAV-BOUNDS-CHECK NA"))
        self.assertTrue(g.bounds_verdict(["NavMeshBounds_Arena"], g.source_volumes(os.path.join(self.d, "missing.json"))).startswith("NAV-BOUNDS-CHECK NA"))

    def test_no_volume_in_level_is_na(self):
        self.assertTrue(g.bounds_verdict([], [(1, 1, 1)]).startswith("NAV-BOUNDS-CHECK NA"))

    def test_degenerate_source_volume_is_ignored(self):             # a 1-uu sliver or a 300 km box is not a usable volume (build_navmesh.py skips them too)
        self.assertEqual(g.source_volumes(self.write("c.json", dump([(0.2, 5, 5), (300000, 5, 5)]))), [])

    def test_node_count_rule(self):
        self.assertTrue(g.count_verdict(6754, 451).startswith("NAV-NODES-CHECK WARN"))        # Decimatus
        self.assertIn("ours=6754 author=451", g.count_verdict(6754, 451))
        self.assertTrue(g.count_verdict(613, 619).startswith("NAV-NODES-CHECK OK"))           # Ceres
        self.assertTrue(g.count_verdict(1787, 1120).startswith("NAV-NODES-CHECK OK"))         # Basilica-v2, 1.6
        self.assertTrue(g.count_verdict(100, 300).startswith("NAV-NODES-CHECK WARN"))
        self.assertTrue(g.count_verdict(2 * 451, 451).startswith("NAV-NODES-CHECK OK"))       # 2.0 itself is inside
        self.assertTrue(g.count_verdict(0, 451).startswith("NAV-NODES-CHECK NA"))
        self.assertTrue(g.count_verdict(5, None).startswith("NAV-NODES-CHECK NA"))

    def test_author_nodes_and_cli(self):
        nav = {"objects": [{"class": "/Script/Engine.AbstractNavData", "props": {}},
                           {"class": "/Script/UnrealTournament.UTRecastNavMesh", "props": {"PathNodes": [{"$ref": "n%d" % i} for i in range(451)]}}]}
        p = os.path.join(self.d, "nav.json.gz"); gzip.open(p, "wt").write(json.dumps(nav))
        self.assertEqual(g.author_nodes(p), 451)
        self.assertIsNone(g.author_nodes(os.path.join(self.d, "none.gz")))
        o = subprocess.run([sys.executable, os.path.join(HERE, "nav_bounds_guard.py"), "nodes", "6754", p], capture_output=True, text=True).stdout
        self.assertTrue(o.startswith("NAV-NODES-CHECK WARN"), o)
        o = subprocess.run([sys.executable, os.path.join(HERE, "nav_bounds_guard.py"), "bounds", self.write("a.json", dump([(100, 100, 100)])), "NavMeshBounds_Arena"],
                           capture_output=True, text=True).stdout
        self.assertTrue(o.startswith("NAV-BOUNDS-CHECK FAIL"), o)


if __name__ == "__main__":
    unittest.main()
