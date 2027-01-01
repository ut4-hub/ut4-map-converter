#!/usr/bin/env python3
"""test_collfix_names.py - one path, one content across maps: the copy's name holds the source; map-own changes get a map-own name."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
def src(n):
    return open(next(p for p in (os.path.join(HERE, n), os.path.join(HERE, "..", "collision", n)) if os.path.exists(p))).read()
c = src("collfix.py")
assert 'cands = ["%s_%s" % (name, h[:8])' in c and "cands = [name," not in c
w = src("winding_fix.py")
assert w.index('"%s__%s" % (pkg, MAPKEY)') < w.index("d.create_triangle") and "save_map" in w
print("test_collfix_names OK")
