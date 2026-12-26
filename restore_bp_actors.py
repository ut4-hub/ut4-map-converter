"""restore_bp_actors.py -- level actors of map-local Blueprint classes that do not exist in the editor tree.

A community map's own Blueprints (jump pad / door / shield variants, bridges assembled from hundreds of mesh
components, buttons, pickups ...) are cooked BlueprintGeneratedClass packages: the editor cannot load them, so
faithful_restore logs their actors as "unresolved classes" and nothing builds them.  This leg does, from the map
dump plus the class package dumps (mapsrc bundle/other, or <Map>-bpdump from the source pak) - see bp_templates.py:
every component is resolved to full properties (class template + instance delta) and the actor is imported as
T3D (the faithful leg's path) as an actor of a class that DOES exist, chosen per class in this order:

  twin      a stock Blueprint the map-local class is a variant of: same native ancestor (or the same stock
            parent), and its name is the head of the map-local name (BP_Generic_Button -> BP_Generic_Button_3xvolume)
            or, under a gameplay native class, contained in it (BaseJumpPad -> JumpPad1color under UTJumpPad).
            The stock class brings the gameplay (launch, door, lift, pickup); the map-local class defaults and the
            instance values are written on top, and components the twin lacks are added.
  ancestor  the stock Blueprint parent when the map-local class derives from one (BP_TeamDeco_C ...).
  native    the native parent when it is a placeable gameplay class (UTJumpPad, UTLift, UTPickupHealth, UTHat ...):
            native behaviour, the Blueprint's components added as instance components.
  actor     a plain Actor carrying the Blueprint's components at their source transforms, with the source
            collision and visibility.  Graph logic (timelines, triggers) is lost: the actor rests at its authored
            pose.  Classes with a timeline are named in the status (`timeline=True`): somebody has to look at
            whether a resting door or bridge is right.

Idempotent: an actor whose label is the source name is left alone.  Record for the audit census:
<Map>-bpactors.json {"built": {source name: {class, as, kind, mesh_expected, mesh_built, timeline}}, "missing": [...]}.

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS, MAPPORT_BPCLASS_DIRS (':'-separated dump dirs),
MAPPORT_BASEPAK_LIST, MAPPORT_BPACTORS_JSON (record), MAPPORT_BPACTORS_T3D, MAPPORT_BPACTORS_SKIP (class leaf
names, comma separated), MAPPORT_BPACTORS_NOTWIN=1 (never substitute a twin), MAPPORT_BPACTORS_DRY=1 (no import).
"""
import os, json, re, sys
import unreal
_f = globals().get("__file__") or ""
# MAPPORT_LEGS_DIR (staged legs, level_b.sh LEGS=) first, then this script's dir, then the work dir: __file__ is not set in the commandlet
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue
import bp_templates as bt
import bp_ignore
import bp_light_create as blc
assert hasattr(bt, "LIGHT_ADD") and hasattr(bt, "blueprint_owned"), "old bp_templates.py on the path: " + str(getattr(bt, "__file__", "?"))
import xform_chain as xc

PKG = os.environ["MAPPORT_OUTPKG"]
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/restore_bp_actors.txt")
DIRS = [d for d in os.environ.get("MAPPORT_BPCLASS_DIRS", "").split(":") if d and os.path.isdir(d)]
BASEPAK = os.environ.get("MAPPORT_BASEPAK_LIST", "")
MAPN = PKG.rsplit("/", 1)[-1]
REC = os.environ.get("MAPPORT_BPACTORS_JSON", os.path.join(os.path.dirname(SF), MAPN + "-bpactors.json"))
T3D = os.environ.get("MAPPORT_BPACTORS_T3D", os.path.join(os.path.dirname(SF), MAPN + "-bpactors.t3d"))
SKIP = set(x for x in os.environ.get("MAPPORT_BPACTORS_SKIP", "").split(",") if x)
NOTWIN = os.environ.get("MAPPORT_BPACTORS_NOTWIN", "0") == "1"
DRY = os.environ.get("MAPPORT_BPACTORS_DRY", "0") == "1"
# LIT=1: the level is already baked (repair mode, step "bpactors"): the new actors have no lightmap and the _BuiltData is not
# written, so every mesh component of an actor built by this run is made Movable (lit by the dynamic lights and the sky, no
# lightmap needed), and the level is saved only when something was imported
LIT = os.environ.get("MAPPORT_BPACTORS_LIT", "0") == "1"
# LIGHTS=1 (default): a source light component of a map-local Blueprint actor that is already in the map (placed as a plain actor / a twin /
# a StaticMeshActor by an earlier leg) and has no light within 5 uu is created as a stand-alone BPLIGHT_<actor>_<component> light (bp_light_create.py)
LIGHTS = os.environ.get("MAPPORT_BPACTORS_LIGHTS", "1") == "1"
# assets no leg imports (no geometry in the bundle: skeletal meshes, their anim classes, particle systems): a NAMED known gap
# (BP-ACTOR-GAP line, record "gaps"), not a failure of the class; a missing static mesh stays a failure
GAP_KEYS = ("SkeletalMesh", "AnimClass", "Template")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("BPACTORS: " + str(s))

try:
    import bp_props as _bpp
    _play_cls = lambda cp: _bpp.play_class(bt.leaf(cp))
except Exception:
    _play_cls = lambda cp: False

def main():
    exports = json.load(open(JSON_IN, encoding="utf-8"))
    cd = bt.ClassDumps(DIRS)
    m("class dumps: %d classes from %s" % (len(cd.by_path), DIRS))
    _ex = {}
    def asset_ok(p):
        pkg = p.split(".", 1)[0]
        if pkg.startswith("/Script/"): return True
        if pkg not in _ex:
            try: r = bool(ue.asset_exists(pkg))
            except Exception: r = False
            if not r and not pkg.startswith("/Game/"):
                try: r = unreal.load_asset(pkg) is not None
                except Exception: r = False
            _ex[pkg] = r
        return _ex[pkg]
    _cls = {}
    def load_cls(cp):
        if cp not in _cls:
            c = None
            try:
                if cp.startswith("/Script/"): c = ue.load_class(cp)
                elif asset_ok(cp): c = unreal.load_class(None, cp)
            except Exception:
                c = None
            _cls[cp] = c
        return _cls[cp]
    ign = {}                           # class path -> [kind, reason, n actors]: bp_ignore.py (authoring helpers, cosmetic-only graphs)
    lvl_i = next((i for i, e in enumerate(exports) if e.get("Type") == "Level" and e.get("Name") == "PersistentLevel"), None)
    for e in exports:
        cp_ = e.get("ClassPath") or ""
        if cp_ and bp_ignore.ignored(cp_) and e.get("OuterIdx") == lvl_i and isinstance(e.get("Properties"), dict):
            ign.setdefault(cp_, list(bp_ignore.ignored(cp_)) + [0])[2] += 1
    def wanted(cp):
        return cd.get(cp) is not None and bt.leaf(cp) not in SKIP and not bp_ignore.ignored(cp) and load_cls(cp) is None
    plan = bt.plan_actors(exports, cd, wanted)
    world = ue.load_map(PKG)
    if not world:
        m("FATAL: cannot load " + PKG); return
    eas = ue.actors()
    def labels():
        out = {}
        for a in eas.get_all_level_actors():
            try: out.setdefault(a.get_actor_label(), a)
            except Exception: pass
        return out
    live = labels()
    # a play class (lift, door, pad ...) that an earlier step left as a plain Actor (no class, no logic, no body) is NOT built: it is rebuilt
    # on its stock twin / ancestor, and the stand-in goes once the real actor is in the map
    stand_ins = {}
    for a in plan:
        x = live.get(a["name"])
        try:
            if x is not None and x.get_class().get_path_name() == "/Script/Engine.Actor" and _play_cls(a["class"]):
                stand_ins[a["name"]] = x
        except Exception:
            pass
    todo = [a for a in plan if a["name"] not in live or a["name"] in stand_ins]
    m("source actors of map-local Blueprint classes: %d (already in the map: %d)" % (len(plan), len(plan) - len(todo)))

    # stock Blueprint index (basename -> package), as import_gameplay reads it
    pak = {}
    if BASEPAK and os.path.exists(BASEPAK):
        for line in open(BASEPAK, encoding="utf-8", errors="replace"):
            line = line.strip()
            if line.endswith(".uasset") and line.startswith("UnrealTournament/Content/"):
                pak.setdefault(line.rsplit("/", 1)[1][:-7], []).append("/Game/" + line[len("UnrealTournament/Content/"):-7])
    def is_child(c, base):
        try: return bool(unreal.MathLibrary.class_is_child_of(c, base))
        except Exception: return False
    actor_cls = ue.load_class("/Script/Engine.Actor")

    def probe(cls):
        _b4 = set(x.get_path_name() for x in eas.get_all_level_actors())
        try:
            p = eas.spawn_actor_from_class(cls, unreal.Vector(0, 0, -900000.0), unreal.Rotator(0, 0, 0))
        except Exception as ex:
            # a construction script that raises still leaves the actor in the level (stray Generic_Lift_C at z -900000 in the
            # finished FR-Lifted01): the probe removes what it made
            for x in eas.get_all_level_actors():
                if x.get_path_name() not in _b4:
                    try: eas.destroy_actor(x)
                    except Exception: pass
            return None, None, repr(ex)[:160]
        if not p:
            return None, None, "spawn returned None"
        try:
            names = set(c.get_name() for c in p.get_components_by_class(unreal.ActorComponent))
            rc = p.get_editor_property("root_component")
            return names, (rc.get_name() if rc else None), None
        finally:
            eas.destroy_actor(p)

    choice = {}
    def choose(a):
        cp = a["class"]
        if cp in choice:
            return choice[cp]
        end = a["chain"][-1]
        end_cls = load_cls(end) if end != cp else None
        base = bt.leaf(cp)[:-2] if bt.leaf(cp).endswith("_C") else bt.leaf(cp)
        res = None
        native_gameplay = end.startswith("/Script/") and end_cls is not None and end != "/Script/Engine.Actor"
        if not NOTWIN and end_cls is not None:
            cands = []
            for b, pkgs in pak.items():
                core = re.sub(r"^(Base|BP_)", "", b)
                head = len(b) >= 8 and base.startswith(b) and base != b
                inside = native_gameplay and len(core) >= 6 and core.lower() in base.lower()
                if head or inside:
                    cands.append((len(b), b, sorted(pkgs, key=lambda p: ("/Blueprints/" not in p, len(p)))[0]))
            for _n, b, pkgp in sorted(cands, reverse=True):
                tp = "%s.%s_C" % (pkgp, b)
                if tp == end:
                    continue
                tc = load_cls(tp)
                if tc is None or not is_child(tc, actor_cls) or not is_child(tc, end_cls):
                    continue
                names, root, err = probe(tc)
                if names is None:
                    m("twin %s for %s not spawnable: %s" % (tp, cp, err)); continue
                res = ("twin", tp, names, root); break
        if res is None and end_cls is not None and end != "/Script/Engine.Actor":
            names, root, err = probe(end_cls)
            if names is not None:
                res = ("native" if end.startswith("/Script/") else "ancestor", end, names, root)
            else:
                m("parent %s of %s not spawnable: %s" % (end, cp, err))
        if res is None:
            res = ("actor", "/Script/Engine.Actor", set(), None)
        choice[cp] = res
        return res

    blocks, expect, stats = [], {}, {}
    light_debug = []
    dropped = {}                       # class path -> [(component, component class, property, missing asset)]
    PAYLOAD = ("MeshComponent", "ParticleSystemComponent", "TextRenderComponent", "DecalComponent", "AudioComponent")
    nojunk = 0
    for a in todo:
        kind, sp, names, root = choose(a)
        if kind == "actor" and not any(any(h in bt.leaf(c["class"]) for h in PAYLOAD) for c in a["comps"]):
            nojunk += 1                 # pure logic (a trigger box and a graph): a plain actor would stand in for nothing
            continue
        try:
            t, exp = bt.actor_t3d(a, sp, names, root, asset_ok, with_actor_props=True, stats=stats)
            dropped.setdefault(a["class"], []).extend(a.get("dropped") or [])
        except Exception as ex:
            m("t3d fail %s %r" % (a["name"], ex)); continue
        blocks.append(t); expect[a["name"]] = exp
    # the assets a class needs that the tree does not have are named whether or not this run built the actor
    # (a re-run finds the actors in the map and builds nothing): a dry render of the first actor of each class
    _seen = set(a["class"] for a in todo)
    for a in plan:
        if a["class"] in _seen:
            continue
        _seen.add(a["class"])
        try:
            bt.actor_t3d(a, "/Script/Engine.Actor", set(), None, asset_ok, with_actor_props=False, stats={})
            dropped.setdefault(a["class"], []).extend(a.get("dropped") or [])
        except Exception as ex:
            m("dry render fail %s %r" % (a["name"], ex))
    if nojunk:
        m("not built (logic only, nothing to show or hear without the graph): %d actors" % nojunk)
    for k in sorted(k for k in stats if k != "mesh_missing"):
        m("t3d %s=%d" % (k, stats[k]))
    for x in stats.get("mesh_missing", [])[:40]:
        m("MESH-ASSET-MISSING %s" % x)
    for cp_, ds in sorted(dropped.items()):
        for (cn, ccl, key, asset) in sorted(set(ds))[:12]:
            m("ASSET-MISSING %s %s(%s).%s %s" % (bt.leaf(cp_), cn, ccl, key, asset))
    if blocks and not DRY:
        # a named map: without a name the level factory takes the first actor's name as the map name and cuts
        # into the first "Begin Actor" line (the first actor of the import is dropped); see faithful_restore.
        text, moved = ue.fix_t3d_classes("Begin Map Name=MapportBpActorsT3D\n   Begin Level\n" + "\n".join(blocks) + "\n   End Level\nBegin Surface\nEnd Surface\nEnd Map\n")
        with open(T3D, "w") as fh: fh.write(text)
        n0 = len(live)
        for nm_, x_ in stand_ins.items():
            if nm_ in expect:
                try:
                    eas.destroy_actor(x_); m("REPAIR the plain stand-in %s gives way to its rebuilt class" % nm_)
                except Exception as ex:
                    m("REPAIR could not remove the stand-in %s: %r" % (nm_, ex))
        unreal.SystemLibrary.execute_console_command(world, "MAP IMPORTADD FILE=" + T3D)
        ok = ue.save_map(world, PKG)
        world = ue.load_map(PKG)
        live = labels()
        m("imported: labels %d -> %d (save=%s)" % (n0, len(live), ok))
        if LIT:
            nmov = ntot = 0
            for a in todo:
                la = live.get(a["name"])
                if la is None: continue
                for c in la.get_components_by_class(unreal.PrimitiveComponent):
                    if isinstance(c, (unreal.StaticMeshComponent, unreal.SkeletalMeshComponent)):
                        ntot += 1
                        try:
                            c.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE); nmov += 1
                        except Exception as ex:
                            m("mobility %s.%s failed %r" % (a["name"], c.get_name(), ex))
            m("LIT mesh components made Movable: %d of %d" % (nmov, ntot))
        # source world transform (the text import leaves an actor whose root was attached to another actor at
        # its parent-relative numbers; and a root that was renamed onto the class's own root is checked here)
        nfix = 0
        for a in todo:
            la = live.get(a["name"])
            rc = next((c for c in a["comps"] if c["name"] == a.get("root")), None)
            if la is None or rc is None:
                continue
            wl, wr, ws = rc["world"]["loc"], rc["world"]["rot"], rc["world"]["scale"]
            l = la.get_actor_location()
            r = la.get_actor_rotation()
            s = la.get_actor_scale3d()
            q1, q2 = xc.quat_of(wr), xc.quat_of((r.pitch, r.yaw, r.roll))
            if abs(l.x - wl[0]) + abs(l.y - wl[1]) + abs(l.z - wl[2]) > 0.5 or abs(abs(sum(x * y for x, y in zip(q1, q2))) - 1.0) > 1e-6 \
               or abs(s.x - ws[0]) + abs(s.y - ws[1]) + abs(s.z - ws[2]) > 1e-3:
                la.set_actor_transform(unreal.Transform(unreal.Vector(*wl), unreal.Rotator(roll=wr[2], pitch=wr[0], yaw=wr[1]),
                                                        unreal.Vector(*ws)), False, True)
                nfix += 1
        # the save right after MAP IMPORTADD can return False although the package is written (the import renames
        # the map package for its duration); this second save, on the reloaded world, is the one that counts
        ok2 = ue.save_map(world, PKG)
        m("root transforms set from the source world transform: %d (save after reload=%s)" % (nfix, ok2))
        if not ok2:
            m("FATAL: the map could not be saved after the import")
            return

    # lights of actors that were already in the map: created from the source (class template + instance values) at the source world position
    lcreated = 0
    if LIGHTS and not DRY:
        for a in plan:
            la = live.get(a["name"])
            if la is None:
                continue
            own = []
            try:
                for c in la.get_components_by_class(unreal.SceneComponent):
                    if isinstance(c, (unreal.PointLightComponent, unreal.SpotLightComponent)):
                        w = c.get_world_location(); own.append((w.x, w.y, w.z))
            except Exception as ex:
                m("light scan %s failed %r" % (a["name"], ex)); continue
            _present, todo_l = blc.missing(a, own, live, bt.leaf)
            for c in todo_l:
                try:
                    s_, _lc = blc.create(unreal, eas, a, c, bt.leaf, m)
                    live[blc.label_of(a["name"], c["name"])] = s_; lcreated += 1
                    m("LIGHT-CREATED %s.%s (%s) at (%.0f %.0f %.0f)" % (a["name"], c["name"], bt.leaf(c["class"]), c["world"]["loc"][0], c["world"]["loc"][1], c["world"]["loc"][2]))
                except Exception as ex:
                    m("LIGHT-CREATE FAILED %s.%s %r" % (a["name"], c["name"], ex))
        if lcreated:
            ok_l = ue.save_map(world, PKG)
            world = ue.load_map(PKG); live = labels()
            ok_l2 = ue.save_map(world, PKG) if not ok_l else ok_l
            m("lights created: %d (save=%s)" % (lcreated, ok_l2))
            if not ok_l2:
                m("FATAL: the map could not be saved after the lights"); return

    # what is in the map now, per planned actor
    rec = {"built": {}, "missing": [], "classes": {}, "gaps": {}}
    per = {}
    for a in plan:
        la = live.get(a["name"])
        kind, sp = (choice.get(a["class"]) or ("existing", None))[:2]
        st = per.setdefault(a["class"], {"n": 0, "built": 0, "exp": 0, "got": 0, "kind": kind, "as": sp, "timeline": a["timeline"], "off": 0.0, "lexp": 0, "lgot": 0})
        st["n"] += 1
        gapm = set(cn for (cn, _ccl, k_, _as) in dropped.get(a["class"], []) if k_ == "SkeletalMesh")
        want = sum(1 for c in a["comps"] if c.get("mesh") and c["method"] != "UserConstructionScript" and c["name"] not in gapm)
        if la is None:
            rec["missing"].append({"name": a["name"], "class": a["class"], "mesh_expected": want})
            st["exp"] += want
            continue
        got, worst, lgot, loff = 0, 0.0, 0, 0.0
        live_lights = []
        lwant = sum(1 for c in a["comps"] if bt.leaf(c["class"]) in bt.LIGHT_ADD and c["method"] != "UserConstructionScript" and not c.get("stock_inherited"))
        src = dict((bt.safe_name(c["name"]), c) for c in a["comps"])
        src.update(dict((c["name"], c) for c in a["comps"]))
        try:
            for c in la.get_components_by_class(unreal.SceneComponent):
                if isinstance(c, (unreal.PointLightComponent, unreal.SpotLightComponent)):
                    w = c.get_world_location()
                    live_lights.append((c.get_name(), w.x, w.y, w.z))
                    continue
                has = False
                if isinstance(c, unreal.StaticMeshComponent):
                    has = c.get_editor_property("static_mesh") is not None
                elif isinstance(c, unreal.SkeletalMeshComponent):
                    try: has = c.get_skeletal_mesh_asset() is not None
                    except Exception: has = c.get_editor_property("skeletal_mesh") is not None
                if not has:
                    continue
                got += 1
                sc = src.get(c.get_name())
                if sc is not None and not sc.get("stock_inherited"):      # a stock parent's own relative transform is in no dump: nothing to compare
                    w = c.get_world_location()
                    worst = max(worst, abs(w.x - sc["world"]["loc"][0]) + abs(w.y - sc["world"]["loc"][1]) + abs(w.z - sc["world"]["loc"][2]))
        except Exception as ex:
            m("verify fail %s %r" % (a["name"], ex))
        for c in a["comps"]:
            sl_ = live.get(blc.label_of(a["name"], c["name"]))
            if sl_ is not None:
                try:
                    lc_ = sl_.get_component_by_class(unreal.LightComponent); w = lc_.get_world_location()
                    live_lights.append((sl_.get_actor_label(), w.x, w.y, w.z))
                except Exception: pass
        # lights: one live light per source light within 5 uu, whatever its name (a stock twin names its own)
        pool = list(live_lights)
        for c in a["comps"]:
            if bt.leaf(c["class"]) in bt.LIGHT_ADD and c["method"] != "UserConstructionScript" and not c.get("stock_inherited"):
                wl = c["world"]["loc"]
                best = min(pool, key=lambda t: abs(t[1] - wl[0]) + abs(t[2] - wl[1]) + abs(t[3] - wl[2]), default=None)
                d_ = abs(best[1] - wl[0]) + abs(best[2] - wl[1]) + abs(best[3] - wl[2]) if best else 1e9
                if best is not None and d_ <= 5.0:
                    pool.remove(best); lgot += 1
                else:
                    loff = max(loff, min(d_, 1e6))
                    if len(light_debug) < 4:
                        light_debug.append("%s.%s (%s) want=(%.0f %.0f %.0f) live=%s" % (a["name"], c["name"], bt.leaf(c["class"]), wl[0], wl[1], wl[2],
                                           ["%s(%.0f %.0f %.0f)" % (n_, x_, y_, z_) for n_, x_, y_, z_ in live_lights][:4]))
        if worst > 5.0:
            got = min(got, max(0, want - 1))      # a mesh that is not where the source has it does not count as built
        rec["built"][a["name"]] = {"class": a["class"], "as": la.get_class().get_path_name(), "kind": kind,
                                   "mesh_expected": want, "mesh_built": got, "timeline": a["timeline"], "max_offset": round(worst, 2),
                                   "light_expected": lwant, "light_built": lgot}
        st["built"] += 1; st["exp"] += want; st["got"] += got; st["off"] = max(st["off"], worst)
        # a plain Actor stands in for a class whose meshes only its construction script makes (spline ramps ...): it is EMPTY, not built
        ucs_meshes = sum(1 for c in a["comps"] if c["method"] == "UserConstructionScript" and bt.leaf(c["class"]) in ("SplineMeshComponent", "StaticMeshComponent", "InstancedStaticMeshComponent", "HierarchicalInstancedStaticMeshComponent"))
        if la.get_class().get_path_name() == "/Script/Engine.Actor" and ((ucs_meshes and got == 0) or _play_cls(a["class"])):
            st["empty"] = st.get("empty", 0) + 1     # a lift / door / pad as a plain Actor has no logic and no body: that is a lost class, not "ok"
        st["lexp"] += lwant; st["lgot"] += lgot
        if kind == "existing":
            st["as"] = la.get_class().get_path_name()
    short = 0
    for cp, st in per.items():
        # what is missing from a class that was built, by name: mesh / light counts, and the assets the tree does not have
        # (a skeletal mesh or a particle system is not imported by any leg: no geometry in the bundle, see HANDOFF)
        lost = sorted(set("%s.%s" % (c_, k_) for (c_, _cl, k_, _a) in dropped.get(cp, []) if k_ == "StaticMesh"))
        gaps = sorted(set("%s.%s %s" % (c_, k_, a_) for (c_, _cl, k_, a_) in dropped.get(cp, []) if k_ in GAP_KEYS))
        if gaps:
            rec["gaps"][cp] = gaps
            for g_ in gaps:
                m("BP-ACTOR-GAP %s x%d %s (no geometry in the bundle: known gap, the actor stands without it)" % (bt.leaf(cp), st["n"], g_))
        bad = st["built"] < st["n"] or st["got"] < st["exp"] or st["off"] > 5.0 or st["lgot"] < st["lexp"] or bool(lost) or bool(st.get("empty"))
        short += 1 if bad else 0
        st["assets_missing"] = lost
        rec["classes"][cp] = st
        m("BP-ACTOR %s %s x%d built=%d as=%s kind=%s meshes=%d/%d lights=%d/%d max_offset=%.1f timeline=%s%s" % (
            "SHORT" if bad else "ok", cp, st["n"], st["built"], st["as"], st["kind"], st["got"], st["exp"], st["lgot"], st["lexp"], st["off"],
            st["timeline"], ((" assets_missing=" + ",".join(lost)) if lost else "") + ((" EMPTY=%d (a plain Actor without the meshes its construction script makes)" % st["empty"]) if st.get("empty") else "")))
    for x in light_debug:
        m("LIGHT-MISSING " + x)
    rec["ignored"] = dict((bt.leaf(c), {"kind": v[0], "reason": v[1], "n": v[2]}) for c, v in ign.items())
    for c, v in sorted(ign.items()):
        m("BP-ACTOR ignored %s x%d (%s: %s)" % (bt.leaf(c), v[2], v[0], v[1][:120]))
    json.dump(rec, open(REC, "w"), indent=1)
    m("BP-ACTORS %s classes=%d actors=%d built=%d missing=%d classes_short=%d record=%s" % (
        "FAIL" if (rec["missing"] or short) else "OK", len(per), len(plan), len(rec["built"]), len(rec["missing"]), short, REC))
    # the build guard line (buildwarn_lines.sh picks "<NAME>-CHECK FAIL"): the classes that are still short, by name
    bad_cls = ["%s x%d" % (bt.leaf(c), st["n"]) for c, st in sorted(per.items()) if c in rec["classes"] and (
        st["built"] < st["n"] or st["got"] < st["exp"] or st["off"] > 5.0 or st["lgot"] < st["lexp"] or st.get("assets_missing") or st.get("empty"))]
    m("BP-ACTOR-CHECK %s %s" % ("FAIL" if bad_cls else "OK", ("%d class(es) short: %s" % (len(bad_cls), ", ".join(bad_cls))) if bad_cls
                                else "every Blueprint actor class built with its meshes and lights%s" % (
                                    " (known gaps, named in BP-ACTOR-GAP: %d)" % sum(len(v) for v in rec["gaps"].values()) if rec["gaps"] else "")))
    # the sky: an actor of the source level that makes it (a Blueprint with a star sphere and planes, a skybox mesh ...) must be in
    # the level with its meshes, Movable (a static 650000 uu sphere would stretch the bake), and its rotation if it had one
    sky_bad = 0
    import sky_live as sl, sky_rules as sr
    for sk in bt.sky_sources(exports, cd):
        la = live.get(sk["actor"]) or live.get("RESTORED_" + sk["actor"])        # the placing legs label a stock Blueprint actor RESTORED_<name>
        comps, mover, probs = None, False, []
        if la is not None:
            comps, mover, probs = sl.live_sky(la, sk.get("mats"))
        if la is None:
            cov = sr.covered_by_level_sky(sk, set(a_.get_class().get_name() for a_ in live.values()))
            if cov:
                m("SKY-ACTOR-CHECK OK %s: not in the level, the level's sky is a %s (%s)" % (sk["actor"], cov, sk["class"].rsplit(".", 1)[-1])); continue
        n, mt, ok_ = bt.sky_count(sk, comps, mover)
        ok_ = ok_ and not probs                 # a sky mesh whose material is missing / the default / a stand-in / has no texture shows a checker or grey
        sky_bad += 0 if ok_ else 1
        m(sr.sky_line(sk, n, mt, ok_, probs))
    m("done")

try:
    main()
except Exception as ex:
    import traceback
    m("FATAL %r\n%s" % (ex, traceback.format_exc()))
