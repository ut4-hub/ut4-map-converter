#!/usr/bin/env python3
"""COMPLETENESS CENSUS for the UT4 map-reconstruction pipeline (offline, no editor).

The "nothing silently lost" accounting: every bit the original map could draw
from - on BOTH sides - is enumerated and classified against what the
reconstruction actually did with it.

  1. ORIGINAL MAP PAK side: every package inside the community pak (from the
     dumper `census` mode: export inventory + package imports), classified:
       reconstructed-map / builtdata-skip / recovered / resolves-from-tree /
       shipped-via-closure / orphan-unreferenced / MISSING-FROM-RECONSTRUCTION
  2. ORIGINAL BASE side: every external reference the original map graph makes
     into the base game (BFS through the archived 4.15 client pak), classified:
       in-shipped-base / shipped-via-closure / substituted (CollFix/MatFix/
       recovered) / in-tree-not-shipped / phantom-original / MISSING-BASE
  3. ACTOR side: every PersistentLevel actor in the CUE4Parse dump, classified
     via class_registry.json + the gameplay leg's per-actor spawned/skipped
     record:  handled / substituted / gameplay-spawned / gameplay-skipped /
     editor-only / known-gap(severity) / UNHANDLED-CLASS (hard flag).

Inputs (all already produced by convert_map.sh legs, plus the dumper census):
  <MAP>-actors.json            CUE4Parse actor dump               [leg 1]
  <MAP>-census.json            dumper `census` output             [leg 15.7]
  <MAP>-closure.txt            editor dependency closure          [leg 14]
  <MAP>-recovered-created.txt  recovered asset packages           [leg 2.5]
  <MAP>-collfix-created.txt    collision-localize clones          [leg 11.6]
  <MAP>-material-modified.txt  matfix substitutes                 [leg 11.8]
  <MAP>_gameplay.txt           per-actor spawned/skipped          [leg 4]
  <MAP>.waivers                documented accepted losses (optional)
  basepak-mac.list             OUR shipped base client pak listing
  class_registry.json          actor-class dispositions

Output: <MAP>-accounting.json + human summary on stdout.
Exit 0 always (self_audit.py owns the verdict); the JSON carries
hard_flags / soft_flags.
"""
import json, os, re, sys, collections

W = os.environ.get("MAPPORT_WORKDIR", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport"))


def read_lines(path):
    if not path or not os.path.exists(path):
        return []
    out = []
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def norm_pkg(p):
    """normalize any reference form to a /Game// /Engine package path (no ext)"""
    p = re.sub(r"\.(uasset|umap|uexp|ubulk)$", "", p.strip())
    if p.startswith("UnrealTournament/Content/"):
        p = "/Game/" + p[len("UnrealTournament/Content/"):]
    elif p.startswith("Engine/Content/"):
        p = "/Engine/" + p[len("Engine/Content/"):]
    return p


def dump_actors(dump):
    """PersistentLevel actors from the CUE4Parse dump (both Outer forms)."""
    acts = []
    for x in dump:
        o = x.get("Outer")
        if isinstance(o, str) and o == "PersistentLevel":
            acts.append(x)
        elif isinstance(o, dict) and o.get("ObjectName", "").rstrip("'").endswith("PersistentLevel"):
            acts.append(x)
    return acts


def matinee_only_cameras(a, by_name):
    """True when every actor the Matinee's groups drive is a CameraActor (a camera move: looks only).  A Matinee with a group that drives anything else (door, mover, light), or with an
    actor that cannot be resolved, is not."""
    try:
        infos = (a.get("Properties") or {}).get("GroupActorInfos") or []
        n = 0
        for g in infos:
            for r in g.get("Actors") or []:
                nm = str((r or {}).get("ObjectName", "")).rsplit(".", 1)[-1].rstrip("'")
                t = by_name.get(nm)
                if t is None or t != "CameraActor":
                    return False
                n += 1
        return n > 0
    except Exception:
        return False


def base_name(n):
    n = re.sub(r"_\d+$", "", n)
    n = re.sub(r"\d+$", "", n)
    return n.rstrip("_")


# export-class kinds whose loss is a DOCUMENTED known-gap system (mirrors the
# known_gap actor classes in class_registry.json): the pipeline has no
# sound/particle/reflection legs yet, so such assets soft-flag, never hard-fail
_GAP_KIND_PREFIXES = ("Sound", "Particle", "Distribution", "ReverbEffect",
                      "AnimSequence", "AnimMontage", "SkeletalMesh", "Skeleton",
                      "PhysicsAsset", "ReflectionCapture")


def _is_gap_kind(cls):
    return str(cls).startswith(_GAP_KIND_PREFIXES)


def bp_logic(class_path, map_name, workdir):
    """what a map-local Blueprint class does that a plain rebuilt actor does not: names from the author's class dump
    ('' when no dump is found or the class has no graph)"""
    pkg = class_path.split(".", 1)[0]
    if not pkg.startswith("/Game/"):
        return ""
    fn = "Game_" + pkg[len("/Game/"):].replace("/", "_") + ".json"
    dirs = [os.path.join(workdir, "%s-bpdump" % map_name),
            os.path.join(os.environ.get("MAPPORT_DATA", ""), "mapsrc-out", map_name, "bundle", "other")]
    for d in dirs:
        f = os.path.join(d, fn)
        if os.path.exists(f):
            try:
                ex = json.load(open(f, encoding="utf-8"))
            except Exception:
                return ""
            names = {str(e.get("Name", "")) for e in ex if isinstance(e, dict)}
            types = {str(e.get("Type", "")) for e in ex if isinstance(e, dict)}
            what = []
            if "TimelineTemplate" in types: what.append("timeline movement")
            if any(n.startswith("BndEvt__") and "Overlap" in n for n in names): what.append("overlap trigger")
            if any(n.startswith("BndEvt__") and "Hit" in n for n in names): what.append("hit event")
            if "ReceiveTick" in names: what.append("tick")
            if "ReceiveBeginPlay" in names: what.append("begin-play script")
            if any(n.startswith("OnRep_") for n in names): what.append("replicated state")
            if "ActivatingBP" in names: what.append("rally activation")
            return ", ".join(what)
    return ""


def rebuilt_classes(map_name, workdir):
    """Blueprint classes of the map that the bp-actors leg rebuilt COMPLETELY and that the saved level still holds: as
    many actors in <Map>-levellabels.json as the author placed (the leg's record only supplies which class an actor was
    built from).  A short class (mesh or light missing, a planned actor not built) is not in the set.  Without the level
    proof the record alone is used.  -> (set of class paths, level_proof: bool)"""
    try:
        rec = json.load(open(os.path.join(workdir, "%s-bpactors.json" % map_name)))
    except Exception:
        return set(), False
    labels = None
    try:
        labels = set(json.load(open(os.path.join(workdir, "%s-levellabels.json" % map_name))).get("labels") or [])
    except Exception:
        pass
    out = set()
    for cp, st in (rec.get("classes") or {}).items():
        if st.get("built", 0) < st.get("n", 1) or st.get("got", 0) < st.get("exp", 0) or st.get("lgot", 0) < st.get("lexp", 0) \
                or st.get("off", 0) > 5.0 or st.get("assets_missing"):
            continue
        names = [n for n, b in (rec.get("built") or {}).items() if b.get("class") == cp]
        if labels is not None:
            names = [n for n in names if n in labels]
        if len(names) >= st.get("n", 1):
            out.add(cp)
    return out, labels is not None


def parse_gameplay_status(path):
    """per-actor spawned names + class-level spawned/skipped dicts"""
    spawned_actors, spawned_by_class, skipped_by_class = set(), {}, {}
    for line in read_lines(path):
        m = re.match(r"spawned (\S+) \((\S+)\)", line)
        if m:
            spawned_actors.add(m.group(1))
        if line.startswith("SPAWNED by class:"):
            try:
                spawned_by_class = json.loads(line.split(":", 1)[1])
            except Exception:
                pass
        if line.startswith("SKIPPED (no class):"):
            try:
                skipped_by_class = json.loads(line.split(":", 1)[1])
            except Exception:
                pass
    return spawned_actors, spawned_by_class, skipped_by_class


def build_accounting(map_name, workdir=W, content_dir=None, registry_path=None,
                     census_path=None, out_path=None):
    content_dir = content_dir or os.path.expanduser(
        os.environ.get("MAPPORT_CONTENT", "~/workspace/ut4editor/extracted/UnrealTournamentEditor/UnrealTournament/Content"))
    registry_path = registry_path or os.path.join(workdir, "class_registry.json")
    census_path = census_path or os.path.join(workdir, "%s-census.json" % map_name)
    out_path = out_path or os.path.join(workdir, "%s-accounting.json" % map_name)

    reg = json.load(open(registry_path))
    handled = reg.get("handled", {})
    substituted = reg.get("substituted", {})
    editor_only = set(reg.get("editor_only", []))
    known_gap = reg.get("known_gap", {})
    try:                    # classes bp_ignore.py names (evidence in its docstring): authoring helpers / cosmetic-only graphs
        import bp_ignore
        for _c, (_kind, _why) in bp_ignore.IGNORED.items():
            if _kind == "authoring":
                editor_only.add(_c)
            else:
                known_gap.setdefault(_c, {"severity": "low", "note": _why})
    except ImportError:
        pass

    hard_flags, soft_flags = [], []

    # ---------- inputs ----------
    dump_path = os.path.join(workdir, "%s-actors.json" % map_name)
    dump = json.load(open(dump_path, encoding="utf-8"))
    census = {}
    if os.path.exists(census_path):
        census = json.load(open(census_path, encoding="utf-8"))
    else:
        soft_flags.append("census-json-absent (dumper census not run; map-pak/base "
                          "accounting skipped, actor census still valid)")

    # All pak-provider paths are LOWERCASE (CUE4Parse case-insensitive mount);
    # leg artifacts are proper-case and the filesystem is case-sensitive, so
    # every membership structure here is lowercase-normalized.
    lnorm = lambda lines: {norm_pkg(l).lower() for l in lines}
    closure = lnorm(read_lines(os.path.join(workdir, "%s-closure.txt" % map_name)))
    recovered = lnorm(read_lines(os.path.join(workdir, "%s-recovered-created.txt" % map_name)))
    collfix = lnorm(read_lines(os.path.join(workdir, "%s-collfix-created.txt" % map_name)))
    matfix = lnorm(read_lines(os.path.join(workdir, "%s-material-modified.txt" % map_name)))
    waivers = lnorm(read_lines(os.path.join(workdir, "%s.waivers" % map_name)))
    shipped_base = set()
    for line in read_lines(os.path.join(workdir, "basepak-mac.list")):
        if line.endswith((".uasset", ".umap")):
            shipped_base.add(norm_pkg(line).lower())

    gp_spawned, gp_by_class, gp_skipped = parse_gameplay_status(
        os.path.join(workdir, "%s_gameplay.txt" % map_name))

    # ---------- 3. ACTOR census ----------
    actors = dump_actors(dump)
    by_class = collections.Counter(a.get("Type", "?") for a in actors)
    map_script = map_name.replace("-", "_")
    dispositions = {}
    unhandled_classes = collections.Counter()
    gap_hits = {}
    # faithful_restore's per-actor record: the actor exists in the reconstructed
    # map as its TRUE class (spawned from T3D or patched) -> handled, whatever
    # the class registry says about the class in general.
    faithful = {}
    fpath = os.path.join(workdir, "%s-faithful.json" % map_name)
    if os.path.exists(fpath):
        try:
            faithful = json.load(open(fpath)).get("restored", {})
        except Exception:
            faithful = {}
    # restore_bp_actors' record: actors of map-local Blueprint classes built as a class that exists (twin /
    # ancestor / native parent) or as a plain actor carrying every source mesh component.  Counted only when the
    # leg SAW the actor in the map with all its meshes; a plain actor without meshes is not a stand-in for anything.
    bpbuilt = {}
    try:
        bpbuilt = json.load(open(os.path.join(workdir, "%s-bpactors.json" % map_name))).get("built", {})
    except Exception:
        bpbuilt = {}
    # The saved level is the proof (floor_check.py writes <Map>-levellabels.json from the map as it will be cooked): the
    # leg's record only maps an author actor to the Blueprint class it was built from.  A later step that loses an actor
    # (a destroy, a dedupe, a re-import) leaves the record true and the level short: such an actor stays counted as lost.
    level_labels = None
    try:
        level_labels = set(json.load(open(os.path.join(workdir, "%s-levellabels.json" % map_name))).get("labels") or [])
    except Exception:
        soft_flags.append("level-labels-absent (floor_check did not write <Map>-levellabels.json: rebuilt Blueprint "
                          "actors are accepted on the bp-actors leg's own record, not on the saved level)")
    def bp_ok(name, cls):
        b = bpbuilt.get(name)
        if not b or not str(b.get("class", "")).endswith("." + cls):
            return None
        if level_labels is not None and name not in level_labels:
            return None
        if b.get("mesh_built", 0) < b.get("mesh_expected", 0):
            return None
        if b.get("kind") == "actor" and not b.get("mesh_expected", 0):
            return None
        return b
    # volumes the volume reconstruction built (UTCustomPhysicsVolume ...): credited only when the SAVED level holds them at the author's place with the author's properties
    # (volume_credit.py, <Map>-volumes.json from volume_record.py); a missing / moved / different one is a hard finding that names the volume.  No record = no credit.
    vol_credited = {}
    try:
        import volume_credit as _vc
        _vr = json.load(open(os.path.join(workdir, "%s-volumes.json" % map_name)))
        vol_credited, _vprob = _vc.credit(dump, _vr)
        for _t in _vprob:
            hard_flags.append("VOLUME-CREDIT " + _t)
    except (OSError, ValueError, ImportError):
        pass
    type_by_name = {x.get("Name"): x.get("Type") for x in actors}
    for a in actors:
        cls, name = a.get("Type", "?"), a.get("Name", "?")
        if cls == "MatineeActor" and matinee_only_cameras(a, type_by_name):
            d = {"disposition": "known-gap", "severity": "looks", "note": "Matinee drives only CameraActors (camera move lost; no gameplay effect)"}
            gap_hits.setdefault(cls, "looks")
        elif bp_ok(name, cls) and cls not in handled and name not in faithful:
            b = bp_ok(name, cls)
            d = {"disposition": "substituted", "leg": "restore_bp_actors",
                 "note": "built as %s (%s, %d mesh components%s)" % (
                     str(b.get("as", "")).rsplit(".", 1)[-1], b.get("kind"), b.get("mesh_built", 0),
                     "; graph logic lost, rests at the authored pose" if b.get("kind") == "actor" and b.get("timeline") else "")}
        elif name in faithful and cls not in handled:
            d = {"disposition": "handled", "leg": "faithful_restore",
                 "note": "restored as %s (%s)" % (faithful[name].get("class"), faithful[name].get("mode"))}
        elif name in vol_credited:
            d = {"disposition": "handled", "leg": "reconstruct_volumes", "note": "in the saved level at the author's place with the author's properties (volume_credit)"}
        elif cls in handled:
            d = {"disposition": "handled", "leg": handled[cls]}
        elif cls in substituted:
            d = {"disposition": "substituted", "leg": substituted[cls]["leg"],
                 "note": substituted[cls]["note"]}
        elif cls in editor_only:
            d = {"disposition": "editor-only"}
        elif cls in known_gap:
            d = {"disposition": "known-gap", "severity": known_gap[cls]["severity"],
                 "note": known_gap[cls]["note"]}
            gap_hits.setdefault(cls, known_gap[cls]["severity"])
        elif cls.endswith("_C") and (map_name in cls or map_script in cls):
            d = {"disposition": "editor-only", "note": "level script (logic unrecoverable ceiling)"}
        elif cls == "UObject":
            if name in gp_spawned:
                d = {"disposition": "gameplay-spawned", "leg": "import_gameplay"}
            else:
                bn = base_name(name)
                if bn in gp_by_class:
                    d = {"disposition": "gameplay-spawned", "leg": "import_gameplay"}
                elif bn in gp_skipped:
                    d = {"disposition": "gameplay-skipped",
                         "note": "BP class not in shipped base pak (custom BP logic ceiling)"}
                    gap_hits.setdefault("BP:" + bn, "gameplay")
                else:
                    d = {"disposition": "UNRESOLVED-BP",
                         "note": "UObject actor not accounted by the gameplay leg"}
                    unhandled_classes["UObject:" + bn] += 1
        else:
            d = {"disposition": "UNHANDLED-CLASS"}
            unhandled_classes[cls] += 1
        d["class"] = cls
        dispositions[name] = d

    # BUILT-WITHOUT-LOGIC: a class rebuilt as a plain actor whose author version has a graph (timeline, trigger,
    # tick, replicated state).  The actor stands (meshes, lights) but its script does not run.  Never a hard finding:
    # one soft line per class for the reviewer's sentence.
    nologic = collections.Counter()
    for name, d in dispositions.items():
        b = bpbuilt.get(name)
        if d.get("leg") == "restore_bp_actors" and b and (b.get("kind") == "actor" or str(b.get("as", "")).endswith("/Script/Engine.Actor")):
            nologic[b.get("class", "")] += 1
    without_logic = {}
    for cp, n in sorted(nologic.items()):
        what = bp_logic(cp, map_name, workdir)
        if what:
            without_logic[cp] = {"n": n, "what": what}
            soft_flags.append("BUILT-WITHOUT-LOGIC %s x%d: %s" % (cp.rsplit(".", 1)[-1], n, what))
    for cls, n in unhandled_classes.items():
        hard_flags.append("UNHANDLED actor class %s x%d - no pipeline leg claims it "
                          "(this is how landscapes/glass/gameplay-BPs were lost before)" % (cls, n))
    gap_counts = collections.Counter()
    for name, d in dispositions.items():
        if d["disposition"] == "known-gap":
            gap_counts[d["class"]] += 1
        elif d["disposition"] == "gameplay-skipped":
            gap_counts["BP:" + base_name(name)] += 1
    for cls, sev in sorted(gap_hits.items()):
        soft_flags.append("known-gap[%s] %s x%d" % (sev, cls, gap_counts.get(cls, 1)))

    disp_summary = collections.Counter(d["disposition"] for d in dispositions.values())

    # ---------- 1. MAP-PAK asset census ----------
    mappak_detail, mappak_summary = {}, collections.Counter()
    graph = census.get("graph", {})
    mappak = census.get("mappak", {})
    # reachability from the umap node
    reach = set()
    if graph:
        roots = [p for p, info in mappak.items()
                 if isinstance(info.get("exports"), list)
                 and any(e.get("cls") == "World" for e in info["exports"])]
        if not roots:
            roots = [p for p in graph if graph[p].get("source", "").startswith("mappak")
                     and p.rsplit("/", 1)[-1].lower() == map_name.lower()]
        graph_by_lower = {p.lower(): p for p in graph}
        q = [r.lower() for r in roots]
        while q:
            lp = q.pop()
            if lp in reach:
                continue
            reach.add(lp)
            for im in graph.get(graph_by_lower.get(lp, ""), {}).get("imports", []):
                if im.lower() not in reach:
                    q.append(im.lower())
    # case-insensitive content-tree index (/Game -> project Content,
    # /Engine -> engine Content) - built once, a few seconds
    engine_dir = os.environ.get(
        "MAPPORT_ENGINE_CONTENT",
        os.path.expanduser(os.path.join(os.environ.get("MAPPORT_UE", "~/workspace/ue58"), "Engine/Content")))
    tree_index = set()
    for root_pkg, base_dir in (("/Game/", content_dir), ("/Engine/", engine_dir)):
        if not os.path.isdir(base_dir):
            continue
        for dirpath, _dirs, files in os.walk(base_dir):
            rel = os.path.relpath(dirpath, base_dir)
            rel = "" if rel == "." else rel.replace(os.sep, "/") + "/"
            for fn in files:
                if fn.endswith((".uasset", ".umap")):
                    tree_index.add((root_pkg + rel + fn.rsplit(".", 1)[0]).lower())
    tree_exists = lambda pkg: pkg.lower() in tree_index

    for pkg, info in sorted(mappak.items()):
        kinds = collections.Counter(e.get("cls", "?") for e in info.get("exports", [])
                                    ) if isinstance(info.get("exports"), list) else {}
        referenced = pkg.lower() in reach
        leaf = pkg.rsplit("/", 1)[-1]
        is_world = any(e.get("cls") == "World" for e in info.get("exports", [])
                       ) if isinstance(info.get("exports"), list) else False
        lp = pkg.lower()
        disp = "reconstructed-map" if (is_world or leaf.lower() == map_name.lower()) else None
        if disp is None:
            if leaf.lower().endswith("_builtdata"):
                disp = "builtdata-skip"          # baked lighting: documented ceiling
            elif leaf.lower().endswith("_layerinfo") or "_sharedassets/" in lp:
                # landscape layer-info / shared-asset auxiliaries: the landscape
                # is rebuilt as a welded mesh, these have no role in the recon
                disp = "substituted-system-aux"
            elif lp in recovered or lp in matfix or lp in collfix:
                disp = "recovered"
            elif tree_exists(pkg):
                disp = "resolves-from-tree"      # same-path asset exists in project content
            elif lp in closure:
                disp = "shipped-via-closure"
            elif lp in waivers:
                disp = "waived"
            elif not referenced:
                disp = "orphan-unreferenced"
            elif kinds and all(_is_gap_kind(k) for k in kinds):
                # asset only serves known-gap systems (sounds/particles/...):
                # its loss is the SAME documented gap, soft not hard
                disp = "known-gap-asset"
            else:
                disp = "MISSING-FROM-RECONSTRUCTION"
        # SHIPPABILITY: the cooker refuses ALL /Game/Maps/** packages, so a
        # map-subpath asset only truly ships if a RELOCATED copy exists
        # (SS_<Map> screenshot, MatFix/relocated material) - "in tree" alone
        # is not enough for these.
        if (disp in ("resolves-from-tree", "recovered")
                and lp.startswith("/game/maps/")
                and referenced):
            leaf_l = leaf.lower()
            reloc = any(x.rsplit("/", 1)[-1].lower() in
                        (leaf_l, "ss_" + map_name.replace("-", "_").lower())
                        for x in (recovered | matfix))
            ss_asset = os.path.exists(os.path.join(
                content_dir, "RecoveredMaps",
                "SS_%s.uasset" % map_name.replace("-", "_")))
            if not (reloc or ss_asset):
                soft_flags.append("shippability: %s resolves under /Game/maps/** "
                                  "(cooker refuses the path) and no relocated "
                                  "copy is recorded" % pkg)
        mappak_detail[pkg] = {"disposition": disp, "referenced": referenced,
                              "kinds": dict(kinds)}
        mappak_summary[disp] += 1
        if disp == "MISSING-FROM-RECONSTRUCTION":
            hard_flags.append("map-pak asset %s (%s) referenced by the map but not "
                              "recovered/in-tree/in-closure" % (pkg, ",".join(sorted(kinds)) or "?"))

    if mappak_summary.get("known-gap-asset"):
        soft_flags.append("known-gap assets in map pak x%d (sound/particle/anim "
                          "systems have no reconstruction leg yet)"
                          % mappak_summary["known-gap-asset"])

    # ---------- 2. BASE-side reference census ----------
    base_detail, base_summary = {}, collections.Counter()
    for pkg, info in sorted(graph.items()):
        src = info.get("source", "?")
        if src.startswith("mappak"):
            continue
        lp = pkg.lower()
        referenced = lp in reach
        if src == "MISSING":
            disp = "self-ref" if map_name.lower() in lp else "phantom-original"
            # phantom: the ORIGINAL map's ref resolved from neither its own pak
            # nor the era base pak - it was broken/absent in 4.15 too.
        elif lp in collfix or lp in matfix or lp in recovered:
            disp = "substituted"
        elif lp in shipped_base or lp.startswith("/engine/"):
            disp = "in-shipped-base"
        elif lp in closure:
            disp = "shipped-via-closure"
        elif lp in waivers:
            disp = "waived"
        elif tree_exists(pkg):
            disp = "in-tree-not-shipped" if referenced else "in-tree-unreferenced"
        else:
            disp = "MISSING-BASE" if referenced else "unreferenced-base-loss"
        base_detail[pkg] = {"disposition": disp, "source": src, "referenced": referenced}
        base_summary[disp] += 1
        if disp == "MISSING-BASE":
            hard_flags.append("base ref %s exists in the ORIGINAL 4.15 base pak but "
                              "resolves from NOWHERE in our reconstruction "
                              "(not shipped-base/closure/tree/recovered)" % pkg)
        elif disp == "in-tree-not-shipped":
            soft_flags.append("base ref %s is in the editor tree but in neither the "
                              "shipped base pak nor this map's closure - would be "
                              "'not available' at runtime if the map really loads it" % pkg)
        elif disp == "phantom-original" and referenced:
            soft_flags.append("phantom ref %s (absent in the original era too - "
                              "authentically broken, not our loss)" % pkg)

    # ---------- write ----------
    out = {
        "map": map_name,
        "census_inputs": {"dump": dump_path, "census": census_path if census else None},
        "actors": {
            "total": len(actors),
            "by_class": dict(by_class),
            "disposition_summary": dict(disp_summary),
            "unhandled_classes": dict(unhandled_classes),
            "known_gaps_hit": gap_hits,
            "gameplay": {"spawned_by_class": gp_by_class, "skipped_by_class": gp_skipped},
            "dispositions": dispositions,
        },
        "mappak_assets": {
            "total": len(mappak),
            "by_disposition": dict(mappak_summary),
            "detail": mappak_detail,
        },
        "base_refs": {
            "total": len(base_detail),
            "by_disposition": dict(base_summary),
            "detail": base_detail,
        },
        "graph_nodes": len(graph),
        "built_without_logic": without_logic,
        "hard_flags": hard_flags,
        "soft_flags": soft_flags,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)

    print("CENSUS %s: %d actors %s" % (map_name, len(actors), dict(disp_summary)))
    print("  map-pak assets: %d %s" % (len(mappak), dict(mappak_summary)))
    print("  base refs:      %d %s" % (len(base_detail), dict(base_summary)))
    print("  hard flags: %d, soft flags: %d -> %s" % (len(hard_flags), len(soft_flags), out_path))
    for h in hard_flags[:20]:
        print("  HARD: " + h)
    return out


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("map")
    ap.add_argument("--workdir", default=W)
    ap.add_argument("--content-dir", default=None)
    ap.add_argument("--census", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    build_accounting(a.map, a.workdir, a.content_dir, None, a.census, a.out)
