#!/usr/bin/env python3
"""cooked_coll: a hull array with float noise for zero (-0.000105) is still a vertex array; misread bytes (denormals) are not."""
import os, struct, sys
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path[:0] = [os.path.join(R, "cook"), os.path.join(R, "lib")]
import cooked_coll as cc

pts = [(128.1, -0.000105, 832.1), (-128.1, 4e-06, 0.0), (128.1, -16.1, -0.125), (-128.1, -16.1, 832.1)]
b = b"\0" * 7 + struct.pack("<i", len(pts)) + b"".join(struct.pack("<3d", *p) for p in pts)
got = cc._vertex_arrays(b, "d", 8)
assert got and [tuple(p) for p in got[0]] == pts, got
junk = struct.pack("<i", 4) + struct.pack("<12d", *[5e-310 * (i + 1) for i in range(12)])
assert cc._vertex_arrays(junk, "d", 8) == [], "denormals are a misread"
print("cooked_coll hull noise: ok")
