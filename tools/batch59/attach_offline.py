#!/usr/bin/env python3
"""attach_offline.py <Map-actors.json> [<Map>-built.json]   (editor-free, read-only)
Source actors whose root component is attached to ANOTHER actor: recorded (parent-relative) location, source world
location (attach chain composed, xform_chain.py), parent actor and its class.  With a built-actor dump
(noactor/built_dump.py) also where the actor sits in the built map and how far that is from the source position.
Last line: ATTACH-OFFLINE attached=N parents={class: n} [built=B at_source=A at_relative=R elsewhere=E missing=M]."""
import json, sys, os, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import xform_chain as xc
ex = json.load(open(sys.argv[1], encoding="utf-8"))
built = {}
if len(sys.argv) > 2:
    for r in json.load(open(sys.argv[2])):
        built.setdefault(r.get("label"), r)
lvl = next(i for i, e in enumerate(ex) if e.get("Type") == "Level" and e.get("Name") == "PersistentLevel")
rows, par_cls, st = [], collections.Counter(), collections.Counter()
for ai, e in enumerate(ex):
    if e.get("OuterIdx") != lvl or not isinstance(e.get("Properties"), dict):
        continue
    ri = xc.ref_index(e["Properties"].get("RootComponent"), len(ex))
    if ri is None:
        continue
    pa = xc.attach_parent_actor(ex, ri)
    if pa is None:
        continue
    pcls = (ex[pa[0]].get("ClassPath") or ex[pa[0]].get("Type") or "?").rsplit(".", 1)[-1]
    par_cls[pcls] += 1
    rel = xc.rel_of(ex[ri].get("Properties"))[0]
    loc, rot, sc = xc.world_of(ex, ri)
    line = "%-34s %-18s parent=%s(%s) rel=(%.0f %.0f %.0f) world=(%.0f %.0f %.0f)" % (
        e["Name"], (e.get("Type") or "")[:18], ex[pa[0]]["Name"], pcls, rel[0], rel[1], rel[2], loc[0], loc[1], loc[2])
    if built:
        b = next((built[k] for k in (e["Name"], "RESTORED_" + e["Name"]) if k in built), None)
        if b is None or "loc" not in b:
            st["missing"] += 1; line += " built=MISSING"
        else:
            d = lambda p: sum((a - c) ** 2 for a, c in zip(b["loc"], p)) ** 0.5
            dw, dr = d(loc), d(rel)
            k = "at_source" if dw <= 2.0 else ("at_relative" if dr <= 2.0 else "elsewhere")
            st[k] += 1; st["built"] += 1
            line += " built=(%.0f %.0f %.0f) off_source=%.0f %s" % (b["loc"][0], b["loc"][1], b["loc"][2], dw, k)
    rows.append(line)
print("\n".join(rows))
print("ATTACH-OFFLINE attached=%d parents=%s%s" % (len(rows), dict(par_cls), (" built=%d at_source=%d at_relative=%d elsewhere=%d missing=%d" % (
    st["built"], st["at_source"], st["at_relative"], st["elsewhere"], st["missing"])) if built else ""))
