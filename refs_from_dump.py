#!/usr/bin/env python3
"""refs_from_dump.py <actors.json> <out.txt>
Unique /Game package paths of every StaticMesh referenced by the dump - the
candidate set for the 4.15 authored-collision truth extraction (dumppkg)."""
import json, sys

d = json.load(open(sys.argv[1]))
pkgs = set()
for a in d:
    P = a.get("Properties", {}) or {}
    sm = P.get("StaticMesh")
    if not isinstance(sm, dict):
        continue
    p = sm.get("ObjectPath", "")
    p = p.split(".")[0]
    if p.startswith("UnrealTournament/Content/"):
        p = "/Game/" + p[len("UnrealTournament/Content/"):]
    if p.startswith("/Game/"):
        pkgs.add(p)
out = open(sys.argv[2], "w")
for p in sorted(pkgs):
    out.write(p + "\n")
print("mesh refs: %d" % len(pkgs))
