#!/usr/bin/env python3
"""cc_check: a body of convex hulls has the hulls' triangles as nav geometry (2V-4 per hull), fewer than the render triangles is no loss then."""
import os, sys
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(R, "collision"), os.path.join(R, "cook"), os.path.join(R, "lib")]
import cc_check

def s(nav, ren, verts):
    return dict(status="convex", nav_tris=nav, render_tris=ren, meshes=[], hulls=[[(i, i * i, 0) for i in range(v)] for v in verts])

assert cc_check.judge(s(56, 58, [30]))[1] == "ok"          # whole hull (2*30-4 = 56), render has two more
assert cc_check.judge(s(54, 58, [30]))[1] == "REDUCED"     # less than the hull surface
assert cc_check.judge(s(40, 60, [12, 12]))[1] == "ok"      # two hulls: 20 + 20
assert cc_check.judge(s(20, 60, [12, 12]))[1] == "REDUCED" # one hull lost
assert cc_check.judge(s(0, 60, [12]))[1] == "EMPTY"
assert cc_check.judge(s(12, 12, [30]))[1] == "ok"
print("cc_check hull nav: ok")
