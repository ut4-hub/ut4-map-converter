#!/usr/bin/env python3
"""What landscape_color.plan gives every FR map's Landscape actors (offline).  usage: landscape_census.py survey.jsonl mapsrc_dir stock_paths.txt"""
import sys, os, json, glob, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
import landscape_color as lc, matcolor_landscape
tree = set(l.strip() for l in open(sys.argv[3]))
cnt = collections.Counter(); rows = []
for l in open(sys.argv[1]):
    r = json.loads(l); mp = r["map"]; mats = {}
    for f in glob.glob(os.path.join(sys.argv[2], mp, "mapsrc", "materials", "*.json")):
        j = json.load(open(f)); mats[j.get("target")] = j
    for a in r["actors"]:
        p = lc.plan(a["material"], a["comp_layers"], lambda x: mats.get(x), lambda x: x in tree, matcolor_landscape.LAYERED)
        cnt[p["kind"]] += 1
        print("%-26s %-14s comps=%-4d %-14s %s" % (mp, p["kind"], len(a["comp_layers"]), (a["material"] or "-").rsplit("/", 1)[-1][:34], p["why"][:70]))
print(dict(cnt))
