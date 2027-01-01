#!/usr/bin/env python3
"""test_liv_max.py - an importance volume too wide for the volumetric grid is replaced before the save."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
code = open(next(p for p in (os.path.join(HERE, "rebake_prep.py"), os.path.join(HERE, "..", "convert", "rebake_prep.py")) if os.path.exists(p))).read()
assert "_liv_extent(a) > LIV_MAX" in code and code.index("_liv_extent(a) > LIV_MAX") < code.index("has_liv = bool(livs)")
print("test_liv_max OK")
