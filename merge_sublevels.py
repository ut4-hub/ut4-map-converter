#!/usr/bin/env python3
"""merge_sublevels.py  list <actors.json>
                      merge <extract dir of one map> <map name> <sublevel map name> ...

A source world that streams sublevels (World.StreamingLevels: LevelStreamingAlwaysLoaded_0 ...) keeps part of its geometry in another .umap of
the same pak.  The dumper reads the persistent level only, so everything in the sublevel was missing from the build (FR-RuinCombat_FlagRun_Demo:
the whole arena, its BSP shell, 49 static meshes and the landscape are in FR-Ruins_Landscape.umap; the dump had nothing above z 8300 and 302 of 303
bot deaths were falls).

`list` prints the sublevel map names of a dump (nothing for a map without StreamingLevels).
`merge` reads <dir>/sub-<name>-actors.json (the dumper run on the sublevel map as a map of its own) and <dir>/sub-<name>-landheights.json and writes
them into the dump of the main map: <dir>/actors.json, <dir>/landheights.json.  The original files stay as actors.main.json / landheights.main.json.
  - the sublevel's actors become actors of the persistent level (OuterIdx = the main level), named SL<n>_<Name>, children renamed with them;
  - every reference into the sublevel's package is rewritten to the main package with the shifted export index (a reference to a dropped
    export becomes null); references to other packages stay;
  - the sublevel's level model is appended to the main level model (nodes with shifted surface index, surfaces, vertices): the BSP rebuild
    and every other reader see ONE shell;  the sublevel's Model/ModelComponent/BodySetup exports are dropped;
  - level transform of the streaming entry: none of the 415 source maps sets one (LevelTransform is absent), a LevelTransform property
    is refused rather than ignored;
  - the landscape: landheights.json of the main map has no components -> the sublevel's replace it (the root transforms come from the Landscape
    exports of the merged dump, landscape_xform.py).  Both having components is refused.
  - each LevelStreaming* export gets "MergedSublevel": "SL<n>_" so that qa_findings.py (SUBLEVEL-CHECK) knows the sublevel is in.
A map without StreamingLevels is not touched: no file changes.
"""
import json, os, re, sys

# the sublevel's own world settings and editor gizmo must not become a second WorldSettings of the map
DROP_TYPES = ("Level", "World", "UTLevelSummary", "Model", "ModelComponent", "WorldSettings", "UTWorldSettings", "LandscapeGizmoActiveActor")
SUBLEVEL_RE = re.compile(r"^(?:.*/)?([^/.]+)\.[^/.]+$")


def sublevel_names(exports):
    """map names of the LevelStreaming* exports (WorldAsset '/Game/.../FR-Ruins_Landscape.FR-Ruins_Landscape')"""
    out = []
    for e in exports:
        if str(e.get("Type", "")).startswith("LevelStreaming"):
            wa = (e.get("Properties") or {}).get("WorldAsset")
            if isinstance(wa, dict): wa = wa.get("ObjectPath") or wa.get("ObjectName")
            m = SUBLEVEL_RE.match(str(wa or ""))
            if m and m.group(1) not in out: out.append(m.group(1))
    return out


def _main_pkg(exports):
    """path part of the internal ObjectPaths of a dump ('UnrealTournament/Content/.../Map')"""
    for e in exports:
        for v in _refs(e.get("Properties")):
            if ":PersistentLevel" in v["ObjectName"]:
                return re.sub(r"\.\d+$", "", v["ObjectPath"]), v["ObjectName"].split("'")[1].split(":")[0]
    return None, None


def _is_ref(v):
    return isinstance(v, dict) and "ObjectPath" in v and "ObjectName" in v and len(v) == 2


def _refs(v):
    if isinstance(v, list):
        for x in v:
            for r in _refs(x): yield r
    elif isinstance(v, dict):
        if _is_ref(v): yield v
        else:
            for x in v.values():
                for r in _refs(x): yield r


def _level_model(exports):
    best = None
    for i, e in enumerate(exports):
        if e.get("Type") == "Model" and len(((e.get("VertexBuffer") or {}).get("Vertices")) or []) > 0:
            if best is None or len(e["VertexBuffer"]["Vertices"]) > len(exports[best]["VertexBuffer"]["Vertices"]): best = i
    return best


def merge_exports(main, subs):
    """main: export list of the main map; subs: [(sublevel map name, export list)].  Returns the merged list (main is not modified)."""
    import copy
    out = copy.deepcopy(main)
    main_level = next(i for i, e in enumerate(out) if e.get("Type") == "Level")
    main_level_name = out[main_level]["Name"]
    pkg, pkgname = _main_pkg(out)
    if pkg is None:
        raise ValueError("no internal reference in the main dump: the package path is unknown")
    for n, (sname, sub) in enumerate(subs, 1):
        prefix = "SL%d_" % n
        sub_level = next((i for i, e in enumerate(sub) if e.get("Type") == "Level"), None)
        if sub_level is None: raise ValueError("sublevel %s has no Level export" % sname)
        spkg, spkgname = _main_pkg(sub)
        sw = next((e["Name"] for e in sub if e.get("Type") == "World"), None)
        if sw is not None and sw == next((e["Name"] for e in main if e.get("Type") == "World"), None):
            raise ValueError("sublevel %s is the main map itself (the dumper falls back to the only .umap of a pak)" % sname)
        # which exports go: the drop types and everything below them
        drop = set(i for i, e in enumerate(sub) if e.get("Type") in DROP_TYPES)
        # everything below a dropped Model / ModelComponent goes with it (the Level and World hold the actors: those stay)
        gone = set(i for i in drop if sub[i].get("Type") not in ("Level", "World"))
        changed = True
        while changed:
            changed = False
            for i, e in enumerate(sub):
                if i not in drop and e.get("OuterIdx", -1) in gone:
                    drop.add(i); gone.add(i); changed = True
        base = len(out)
        newidx, k = {}, 0
        for i in range(len(sub)):
            if i in drop: continue
            newidx[i] = base + k; k += 1
        names = {}
        for i, e in enumerate(sub):
            if i in drop: continue
            o = e.get("OuterIdx", -1)
            names[i] = prefix + e["Name"] if o in (sub_level, -1, None) else e["Name"]
        top = set(sub[i]["Name"] for i in names if sub[i].get("OuterIdx", -1) == sub_level)
        renamed_top = {sub[i]["Name"]: names[i] for i in names if sub[i].get("OuterIdx", -1) == sub_level}

        def fix_ref(v):
            m = re.match(r"^(.*)\.(\d+)$", v["ObjectPath"])
            if not m or spkg is None or m.group(1) != spkg: return v
            j = int(m.group(2))
            if j not in newidx: return None
            nm = v["ObjectName"]
            if ":" not in nm and sub[j].get("OuterIdx", -1) in (-1, None):          # a package-level export: Class'Name'
                nm = re.sub(r"'[^']*'$", "'" + names[j] + "'", nm)
            if spkgname and (spkgname + ":PersistentLevel.") in nm:
                head, tail = nm.split(spkgname + ":PersistentLevel.", 1)
                first, _, rest = tail.partition(".")
                first_clean = first.rstrip("'")
                if first_clean in renamed_top:
                    tail = renamed_top[first_clean] + (first[len(first_clean):]) + ("." + rest if rest else "")
                nm = head + pkgname + ":PersistentLevel." + tail
            return {"ObjectName": nm, "ObjectPath": "%s.%d" % (pkg, newidx[j])}

        def walk(v):
            if isinstance(v, list): return [walk(x) for x in v]
            if isinstance(v, dict):
                if _is_ref(v): return fix_ref(v)
                return {kk: walk(x) for kk, x in v.items()}
            return v

        for i, e in enumerate(sub):
            if i in drop: continue
            e = copy.deepcopy(e)
            o = e.get("OuterIdx", -1)
            e["Name"] = names[i]
            if o == sub_level:
                e["OuterIdx"] = main_level; e["Outer"] = main_level_name
            elif o is None or o < 0:
                e["OuterIdx"] = -1
            else:
                e["OuterIdx"] = newidx[o]; e["Outer"] = names[o]
            if "Properties" in e: e["Properties"] = walk(e["Properties"])
            out.append(e)
        # the level model
        sm = _level_model(sub)
        if sm is not None:
            mm = _level_model(out[:base])
            if mm is None: raise ValueError("the main map has no level model to append the sublevel's BSP to")
            M, S = out[mm], sub[sm]
            nv, ns = len(M["VertexBuffer"]["Vertices"]), len(M.get("Surfs") or [])
            if sum(nd["NumVertices"] for nd in M["Nodes"]) != nv:
                raise ValueError("main level model: node vertex counts %d != vertex buffer %d" % (sum(nd["NumVertices"] for nd in M["Nodes"]), nv))
            if sum(nd["NumVertices"] for nd in S["Nodes"]) != len(S["VertexBuffer"]["Vertices"]):
                raise ValueError("sublevel model: node vertex counts do not match its vertex buffer")
            surfs = copy.deepcopy(S.get("Surfs") or [])
            M["Surfs"] = (M.get("Surfs") or []) + surfs
            for nd in S["Nodes"]:
                nd = dict(nd); nd["iSurf"] = nd["iSurf"] + ns
                for key in ("iVertPool", "iVertexIndex"):
                    if isinstance(nd.get(key), int) and nd[key] >= 0: nd[key] += nv
                M["Nodes"].append(nd)
            M["VertexBuffer"]["Vertices"] = M["VertexBuffer"]["Vertices"] + S["VertexBuffer"]["Vertices"]
        # mark the streaming entries
        for e in out[:base]:
            if str(e.get("Type", "")).startswith("LevelStreaming"):
                wa = (e.get("Properties") or {}).get("WorldAsset")
                if isinstance(wa, dict): wa = wa.get("ObjectPath") or wa.get("ObjectName")
                m = SUBLEVEL_RE.match(str(wa or ""))
                if m and m.group(1) == sname: e["MergedSublevel"] = prefix
    return out


def check_main(main):
    for e in main:
        if str(e.get("Type", "")).startswith("LevelStreaming") and "LevelTransform" in (e.get("Properties") or {}):
            raise ValueError("%s has a LevelTransform: not supported (no source map has one)" % e.get("Name"))


def main_cli(argv):
    if len(argv) >= 3 and argv[1] == "list":
        for n in sublevel_names(json.load(open(argv[2]))): print(n)
        return 0
    if len(argv) >= 5 and argv[1] == "merge":
        d, mapname, names = argv[2], argv[3], argv[4:]
        main = json.load(open(os.path.join(d, "actors.json")))
        check_main(main)
        subs = [(n, json.load(open(os.path.join(d, "sub-%s-actors.json" % n)))) for n in names]
        merged = merge_exports(main, subs)
        land = json.load(open(os.path.join(d, "landheights.json"))) if os.path.exists(os.path.join(d, "landheights.json")) else {"comps": []}
        comps = list(land.get("comps") or [])
        for n in names:
            p = os.path.join(d, "sub-%s-landheights.json" % n)
            if not os.path.exists(p): continue
            sl = json.load(open(p))
            if sl.get("comps"):
                if comps: raise ValueError("main map and sublevel %s both have landscape components: not supported" % n)
                land = sl; comps = sl["comps"]
        for src, dst in (("actors.json", "actors.main.json"), ("landheights.json", "landheights.main.json")):
            sp = os.path.join(d, src)
            if os.path.exists(sp) and not os.path.exists(os.path.join(d, dst)): os.rename(sp, os.path.join(d, dst))
        json.dump(merged, open(os.path.join(d, "actors.json"), "w"), indent=2)
        json.dump(land, open(os.path.join(d, "landheights.json"), "w"), separators=(",", ":"))
        open(os.path.join(d, "SUBLEVELS"), "w").write("".join("SL%d_ %s\n" % (i, n) for i, n in enumerate(names, 1)))
        print("merged %d sublevel(s) into %s: %d -> %d exports, %d landscape components" % (len(names), mapname, len(main), len(merged), len(comps)))
        return 0
    sys.stderr.write(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main_cli(sys.argv))
