#!/usr/bin/env python3
"""bp_props_table.py - the per-placement Blueprint values the source carries, as one TSV for the rebuild list.
usage: bp_props_table.py bpscan.json hit.json out.tsv
bpscan.json: {"public": [...], "A": {"Class|Prop": {map: n}}, "C": {"Class|CompClass|CompName|Prop": {map: n}}} (a scan of every map.json: values the
author set on a placement that its class's construction script did not write).  Columns: map, class, property, actors, effect (play|looks|sound), public.
effect: sound for Sound/Audio properties; play for collision values and for non-cosmetic properties of lift/door/jump pad/teleporter/mover/volume/hazard classes; else looks."""
import json, sys, re
import bp_props as bp
SOUND = re.compile(r"Sound|Audio", re.I)
COLL = re.compile(r"BodyInstance|Collision|bGenerateOverlap|bUseDefaultCollision|Mobility", re.I)

def effect(cls, prop):
    if SOUND.search(prop):
        return "sound"
    if COLL.search(prop) and bp.play_class(cls):
        return "play"
    if bp.play_prop(cls, prop):
        return "play"
    return "looks"

def rows(scan, hit):
    pub = set(scan.get("public") or [])
    for key, maps in scan.get("A", {}).items():
        cls, prop = key.split("|", 1)
        for m, n in maps.items():
            yield m, cls, prop, n, effect(cls, prop), m in pub
    for key, maps in scan.get("C", {}).items():
        cls, ck, cn, prop = key.split("|", 3)
        for m, n in maps.items():
            yield m, cls, "%s.%s" % (cn, prop), n, effect(cls, prop), m in pub
    for cat, eff in (("conveyor-volume", "play"), ("added-component", "play")):
        for m, c in (hit.get(cat) or {}).items():
            for cls, n in c.items():
                yield m, cls, "(%s)" % cat, n, eff, m in pub

if __name__ == "__main__":
    scan = json.load(open(sys.argv[1])); hit = json.load(open(sys.argv[2]))
    with open(sys.argv[3], "w") as f:
        f.write("map\tclass\tproperty\tactors\teffect\tpublic\n")
        for r in sorted(rows(scan, hit), key=lambda r: (r[4] != "play", not r[5], r[0], r[1], r[2])):
            f.write("%s\t%s\t%s\t%d\t%s\t%s\n" % (r[0], r[1], r[2], r[3], r[4], "yes" if r[5] else "no"))
