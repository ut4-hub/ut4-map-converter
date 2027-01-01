#!/usr/bin/env python3
"""test_matstandin_parent.py - an instance with no parent in the author's dump is a warning; the check never ends the conversion."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "materials")]
import matstandin as ms
j = {"properties": {"Properties": {"ScalarParameterValues": [{"ParameterName": "R1", "ParameterValue": 0.7}]}}}
v, why = ms.verdict(j, b"some asset bytes")
assert v == "ok" and "PARENT-UNKNOWN" in why[0], (v, why)
assert ms.verdict(j, None)[0] == "missing"
cm = open(next(p for p in (os.path.join(HERE, "convert_map.sh"), os.path.join(HERE, "..", "convert", "convert_map.sh")) if os.path.exists(p))).read()
line = next(l for l in cm.splitlines() if 'matstandin.py check "$MSRC" "$PROJ_CONTENT" $W/${MAP}_bsptex.txt' in l)
assert "|| true" in line
print("test_matstandin_parent OK")
