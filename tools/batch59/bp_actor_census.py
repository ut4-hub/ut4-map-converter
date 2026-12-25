#!/usr/bin/env python3
"""bp_actor_census.py <work dir> <mapsrc-out dir> [Map ...]   (editor-free, read-only)
Per built map (one with <Map>-faithful.json), what the two restore gaps cost:
  BP   source actors whose class the faithful leg could not load ("unresolved classes") and that have a class dump
       (bundle other/ or <Map>-bpdump): actors, mesh components, per class with its parent chain and timeline flag;
       `built` = how many of them restore_bp_actors' record (<Map>-bpactors.json) has with all meshes.
  ATT  actors whose root is attached to an actor that is not in the restoration record (Landscape ...): they sit at
       parent-relative coordinates unless the fixed faithful leg has run; distance from the source position.
TSV on stdout: map, bp_actors, bp_mesh_actors, bp_mesh_comps, bp_built, att_unbuilt_parent, att_max_offset, classes."""
import json, sys, os, glob, collections
HERE = os.path.dirname(os.path.abspath(__file__))
for p in (os.path.join(HERE, "..", ".."), HERE):
    sys.path.insert(0, p)
import bp_templates as bt, xform_chain as xc
W, MS = sys.argv[1], sys.argv[2]
maps = sys.argv[3:] or sorted(os.path.basename(f)[:-len("-faithful.json")] for f in glob.glob(os.path.join(W, "*-faithful.json")))
for M in maps:
    try:
        ex = json.load(open(os.path.join(W, M + "-actors.json"), encoding="utf-8"))
        rec = json.load(open(os.path.join(W, M + "-faithful.json")))
    except Exception as e:
        print("%s\tERR %r" % (M, e)); continue
    unres = set(k.split(" ")[0] for k in (rec.get("unresolved_classes") or {}))
    restored = rec.get("restored") or {}
    cd = bt.ClassDumps([os.path.join(W, M + "-bpdump"), os.path.join(MS, M, "bundle", "other")])
    plan = bt.plan_actors(ex, cd, lambda c: c in unres and cd.get(c) is not None)
    try: built = json.load(open(os.path.join(W, M + "-bpactors.json"))).get("built", {})
    except Exception: built = {}
    per = collections.OrderedDict(); nmesh = ncomp = nb = 0
    for a in plan:
        k = sum(1 for c in a["comps"] if c["mesh"])
        s = per.setdefault(bt.leaf(a["class"]), [0, 0, bt.leaf(a["chain"][-1]), a["timeline"]])
        s[0] += 1; s[1] += k; nmesh += 1 if k else 0; ncomp += k
        b = built.get(a["name"])
        nb += 1 if (b and b.get("mesh_built", 0) >= b.get("mesh_expected", 0)) else 0
    nodump = sorted(bt.leaf(c) for c in unres if cd.get(c) is None)
    lvl = next(i for i, e in enumerate(ex) if e.get("Type") == "Level" and e.get("Name") == "PersistentLevel")
    natt, worst = 0, 0.0
    for ai, e in enumerate(ex):
        if e.get("OuterIdx") != lvl or not isinstance(e.get("Properties"), dict): continue
        ri = xc.ref_index(e["Properties"].get("RootComponent"), len(ex))
        pa = xc.attach_parent_actor(ex, ri) if ri is not None else None
        if pa is None: continue
        # walk up: misplaced when any ancestor actor of the chain is not built
        cur, bad = pa, False
        for _ in range(16):
            if ex[cur[0]]["Name"] not in restored: bad = True; break
            r2 = xc.ref_index((ex[cur[0]].get("Properties") or {}).get("RootComponent"), len(ex))
            nxt = xc.attach_parent_actor(ex, r2) if r2 is not None else None
            if nxt is None: break
            cur = nxt
        if bad:
            natt += 1
            rel = xc.rel_of(ex[ri].get("Properties"))[0]; wl = xc.world_of(ex, ri)[0]
            worst = max(worst, sum((a - b) ** 2 for a, b in zip(rel, wl)) ** 0.5)
    print("%s\t%d\t%d\t%d\t%d\t%d\t%.0f\t%s%s" % (M, len(plan), nmesh, ncomp, nb, natt, worst,
          ", ".join("%s x%d (%d meshes; parent %s%s)" % (k, v[0], v[1], v[2], "; timeline" if v[3] else "") for k, v in per.items()),
          (" | no class dump: " + ", ".join(nodump)) if nodump else ""))
