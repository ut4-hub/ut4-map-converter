#!/usr/bin/env python3
"""test_lift_stops.py - a slab lies under the platform top at every stop, and the nav build removes it before the save."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "nav")]
import lift_stops as ls
s = ls.slabs((800, -10030, 950), [(800, -10030, 950), (800, -10030, 1750)], (800, -9755, 987.5), (300, 275, 37.5))
assert s[0] == ((800, -9755, 1020.0), (600, 550, 10.0)) and s[1][0][2] == 1820.0, s
code = open(next(p for p in (os.path.join(HERE, "nav_editor_build.py"), os.path.join(HERE, "..", "nav", "nav_editor_build.py")) if os.path.exists(p))).read()
assert "lift_stops.spawn" in code and code.index("lift_stops.remove") < code.index("ok = ue.save_map")
print("test_lift_stops OK")
