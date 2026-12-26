"""restore_bp_props.py -- put the author's per-placement settings back on the Blueprint actors of a built level.

A placed Blueprint actor stores only what the author changed against the class template: actor properties, properties of
its (inherited) components, and components added to that one placement.  The legs that spawn the class (import_gameplay,
faithful_restore, restore_bp_actors) carry some of it; this leg runs AFTER them and compares every remaining source value
with the live actor and component (bp_props_check.py is the read-only twin) and puts back what is missing:

  - component properties of the author (not those the construction script wrote: UCSModifiedProperties), also when the
    actor was built by restore_bp_actors, which runs after faithful_restore's own patch loop;
  - StaticMesh and OverrideMaterials of a Blueprint component only where the live component has none (a mesh another leg
    repointed on purpose stays);
  - BodyInstance (collision profile / enabled state) of the component;
  - components the author ADDED to a placement (CreationMethod Instance: the 12 deck meshes on FR-Platforms' jump pads);
  - actor properties whose value is an asset or another actor (Lift Mesh, ControlledActors ...).

Light components and light properties are left to the light legs.  Everything it does not put back is COUNTED with a reason
(bp_props.py): BPPROPS-SKIP lines, then BPPROPS-CHECK OK|FAIL (FAIL = a play-relevant property of a lift, door, jump pad,
teleporter, mover, volume or hazard is not carried).  Idempotent: a value that is already right is not touched, a second run
sets nothing.  The level is saved only when something changed.

env: MAPPORT_OUTPKG, MAPPORT_JSON (cooked dump), MAPPORT_STATUS,
     MAPPORT_BPPROPS_LIT=1  (rebake path: added components are Movable, like restore_bp_actors LIT),
     MAPPORT_BPPROPS_DRY=1  (count and report, change nothing, no save),
     MAPPORT_BPPROPS_SKIP   (comma separated property names to leave alone)
"""
import os, sys, json, re
os.environ["MAPPORT_IMPORT_ONLY"] = "1"          # faithful_restore: helpers only, do not run its main()
import unreal
_f = globals().get("__file__") or ""
for _p in (os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""), os.path.dirname(os.path.abspath(_f)) if _f else ""):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue
import faithful_restore as fr
import bp_props as bp

PKG = os.environ["MAPPORT_OUTPKG"]
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/restore_bp_props.txt")
LIT = os.environ.get("MAPPORT_BPPROPS_LIT", "0") == "1"
DRY = os.environ.get("MAPPORT_BPPROPS_DRY", "0") == "1"
MAPN = os.environ.get("MAPPORT_MAP") or re.sub(r"_bpp$", "", PKG.rsplit("/", 1)[-1].rsplit(".", 1)[-1])
USER_SKIP = set(x for x in os.environ.get("MAPPORT_BPPROPS_SKIP", "").split(",") if x)
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n")
    unreal.log("BPPROPS: " + str(s))

T = bp.Tally()
exports = json.load(open(JSON_IN, encoding="utf-8"))
if not exports or "ClassPath" not in exports[0]:
    m("FATAL: dump has no ClassPath annotations")
    m("BPPROPS-CHECK FAIL no usable dump")
    raise SystemExit
ck = fr.Cooked(exports)
world = ue.load_map(PKG)
if not world:
    m("FATAL cannot load " + PKG); m("BPPROPS-CHECK FAIL cannot load level"); raise SystemExit
eas = ue.actors()

_exists = {}
def asset_ok(p):
    pkg = p.split(".", 1)[0]
    if pkg.startswith("/Script/"):
        return True
    r = _exists.get(pkg)
    if r is None:
        try:
            r = bool(ue.asset_exists(pkg))
        except Exception:
            r = False
        _exists[pkg] = r
    return r

# ---- live actors -----------------------------------------------------------------------------------------------------------
acts = list(eas.get_all_level_actors())
by_label, by_cls = {}, {}
for a in acts:
    try:
        by_label.setdefault(a.get_actor_label(), []).append(a)
        by_cls.setdefault(a.get_class().get_name(), []).append(a)
    except Exception:
        pass
name_to_ai = {}
for ai in ck.actors:
    name_to_ai.setdefault(ck.ex[ai].get("Name"), ai)
_live = {}
def live_of(ai):
    if ai in _live:
        return _live[ai]
    e = ck.ex[ai]
    r = None
    ri = ck.ref_idx((e.get("Properties") or {}).get("RootComponent"))
    loc = ((ck.ex[ri].get("Properties") or {}).get("RelativeLocation") if ri is not None else None)
    # the PLACE decides: an earlier step may have renamed a lift (the labels of Aycombohon's lifts are shifted by one), so a label
    # is only believed where the actor also stands at the source position.  No known position: the label alone.
    def near(a, tol):
        l = a.get_actor_location()
        return abs(l.x - loc.get("X", 0)) + abs(l.y - loc.get("Y", 0)) + abs(l.z - loc.get("Z", 0)) <= tol
    if loc:
        cands = [a for a in by_cls.get(ck.cls_name(ai), []) if near(a, 2.0)]
        for lab in ("RESTORED_" + str(e.get("Name")), str(e.get("Name"))):
            for a in cands:
                if a.get_actor_label() == lab:
                    r = a; break
            if r is not None:
                break
        if r is None and cands:
            r = cands[0]
        if r is None:                                  # a class an earlier step replaced: the label, at the place
            for lab in ("RESTORED_" + str(e.get("Name")), str(e.get("Name"))):
                for a in by_label.get(lab, []):
                    if near(a, 50.0):
                        r = a; break
                if r is not None:
                    break
    else:
        for lab in ("RESTORED_" + str(e.get("Name")), str(e.get("Name"))):
            for a in by_label.get(lab, []):
                r = a; break
            if r is not None:
                break
    _live[ai] = r
    return r

# ---- values ----------------------------------------------------------------------------------------------------------------
_names = {}
def pyname(obj, key):
    cls = type(obj)
    tab = _names.get(cls)
    if tab is None:
        tab = {}
        for n in dir(cls):
            if n.startswith("_"):
                continue
            try:
                if type(getattr(cls, n)).__name__ == "getset_descriptor":
                    tab[n.replace("_", "").lower()] = n
            except Exception:
                pass
        _names[cls] = tab
    k = key.replace("_", "").replace(" ", "").lower()
    if k in tab:
        return tab[k]
    if len(key) > 1 and key[0] == "b" and key[1].isupper():
        return tab.get(key[1:].replace("_", "").lower())
    return None

NOPROP = object()
def prop_name(obj, key):
    """the name under which the editor Python reaches the property (None = unreachable)"""
    n = pyname(obj, key)
    for cand in ([n] if n else []) + [key]:
        try:
            obj.get_editor_property(cand)
            return cand
        except Exception:
            continue
    return None

SKIP = object()
class Missing(Exception):
    pass

def level_obj(v):
    cls, inner, _ = fr.ref_parts(v)
    tail = inner.split(":PersistentLevel.", 1)[-1] if ":PersistentLevel." in inner else None
    if not tail:
        return SKIP
    parts = tail.split(".")
    ai = name_to_ai.get(parts[0])
    a = live_of(ai) if ai is not None else None
    if a is None:
        return SKIP
    if len(parts) == 1:
        return a
    for c in a.get_components_by_class(unreal.ActorComponent):
        if c.get_name() == parts[1]:
            return c
    return SKIP

def asset_obj(v):
    p = fr.asset_path(v)
    if not p:
        return SKIP
    if not asset_ok(p):
        raise Missing(p)
    try:
        if fr.ref_parts(v)[0] in ("BlueprintGeneratedClass", "Class", "WidgetBlueprintGeneratedClass"):
            o = unreal.load_class(None, p)
        else:
            o = unreal.load_asset(p.split(".", 1)[0]) if p.split(".", 1)[0].rsplit("/", 1)[-1] == p.rsplit(".", 1)[-1] else unreal.load_object(None, p)
        return o if o is not None else SKIP
    except Exception:
        return SKIP

def enum_member(et, s):
    want = str(s).split("::")[-1].replace("_", "").lower()
    for n in dir(et):
        if n.startswith("_") or not n[0].isupper():
            continue
        if n.replace("_", "").lower() == want:
            v = getattr(et, n)
            if isinstance(v, et):
                return v
    mm = re.match(r"^newenumerator(\d+)$", want)
    if mm:                                          # Blueprint enum: the members carry the display names, the number is the value
        for n in dir(et):
            if n.startswith("_") or not n[0].isupper():
                continue
            try:
                v = getattr(et, n)
                if isinstance(v, et) and int(v.value) == int(mm.group(1)):
                    return v
            except Exception:
                pass
    return SKIP

def conv(cur, v, depth=0):
    """cooked value -> value of the type of the live property `cur`; SKIP = cannot; raises Missing(asset path)"""
    if depth > 6:
        return SKIP
    if v is None:                                   # the author cleared a reference
        return None if (cur is None or isinstance(cur, unreal.Object)) else SKIP
    if isinstance(cur, bool):
        return bool(v) if isinstance(v, (bool, int)) else SKIP
    if isinstance(cur, int):
        if isinstance(v, str):                      # Blueprint enum held as a byte: "E_TeamDeco::NewEnumerator1" -> 1
            mm = re.match(r"^\w+::NewEnumerator(\d+)$", v)
            return int(mm.group(1)) if mm else SKIP
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else SKIP
    if isinstance(cur, float):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else SKIP
    if isinstance(cur, unreal.EnumBase):
        return enum_member(type(cur), v) if isinstance(v, str) else SKIP
    if isinstance(cur, unreal.Name):
        return unreal.Name(str(v)) if isinstance(v, str) else SKIP
    if isinstance(cur, unreal.Text):
        if isinstance(v, dict):
            v = v.get("SourceString", v.get("CultureInvariantString", v.get("LocalizedString", "")))
        return unreal.Text(str(v)) if v is not None else SKIP
    if isinstance(cur, str):
        return str(v) if isinstance(v, str) else SKIP
    if isinstance(cur, unreal.StructBase):
        if not isinstance(v, (dict, list)):
            return SKIP
        try:
            txt = fr.ue_text(v, asset_ok)
        except fr.Unwritable as ex:
            if str(ex).startswith("missing-asset"):
                raise Missing(str(ex).split(" ", 1)[-1])
            return SKIP
        try:
            s = cur.copy() if hasattr(cur, "copy") else cur
            s.import_text(txt)
            return s
        except Exception:
            return SKIP
    if isinstance(cur, unreal.Array):
        if not isinstance(v, list):
            return SKIP
        try:
            arr = cur
            arr.resize(len(v))
            for i, x in enumerate(v):
                nv = conv(arr[i], x, depth + 1)
                if nv is SKIP and fr.is_ref(x):
                    nv = level_obj(x) if fr.is_level_ref(x) else asset_obj(x)
                if nv is SKIP:
                    return SKIP
                arr[i] = nv
            return arr
        except Missing:
            raise
        except Exception:
            return SKIP
    if cur is None or isinstance(cur, unreal.Object):
        if v is None or not fr.is_ref(v):
            return SKIP
        return level_obj(v) if fr.is_level_ref(v) else asset_obj(v)
    return SKIP

def same(a, b):
    try:
        if isinstance(a, float) or isinstance(b, float):
            return abs(float(a) - float(b)) <= 1e-4 * max(1.0, abs(float(a)))
        if isinstance(a, unreal.StructBase) and isinstance(b, unreal.StructBase):
            return a.export_text() == b.export_text()
        if isinstance(a, unreal.Array) and isinstance(b, (unreal.Array, list)):
            return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
        return a == b
    except Exception:
        return False

changed = [0]
def put(obj, cls, comp, key, v, quiet=False):
    """one property: read, convert, compare, set; every way out is counted"""
    if key in USER_SKIP:
        return
    n = prop_name(obj, key)
    if n is None:
        T.skip("unreadable", cls, comp, key); return
    cur = obj.get_editor_property(n)
    try:
        before = cur.copy() if isinstance(cur, (unreal.StructBase, unreal.Array)) and hasattr(cur, "copy") else cur
    except Exception:
        before = cur
    try:
        nv = conv(cur, v)
    except Missing as ex:
        T.skip("asset-not-shipped", cls, comp, key); m("  asset not in the tree: %s (%s %s.%s)" % (ex, cls, comp, key)); return
    if nv is SKIP:
        T.skip("unconvertible", cls, comp, key); return
    if same(before, nv):
        if not quiet:
            T.ok("same")
        return
    if DRY:
        T.ok("would-set"); m("  WOULD-SET %s %s.%s" % (cls, comp, key)); return
    try:
        obj.set_editor_property(n, nv)
        changed[0] += 1; T.ok("set"); m("  SET %s %s.%s" % (cls, comp, key))
        # read it back: a construction script / setter of the class that puts its own value back is named, not assumed
        after = obj.get_editor_property(n)
        if not same(after, nv):
            T.skip("reverted", cls, comp, key); m("  REVERTED %s %s.%s: wanted %s, the class keeps %s" % (cls, comp, key, str(nv)[:60], str(after)[:60]))
    except Exception as ex:
        T.skip("set-failed", cls, comp, key); m("  set failed %s %s.%s: %s" % (cls, comp, key, str(ex)[:100]))

def put_body(lc, cls, comp, v):
    """BodyInstance: through the component's setters (a raw struct write is re-derived from the profile)"""
    if not isinstance(v, dict) or not isinstance(lc, unreal.PrimitiveComponent):
        return put(lc, cls, comp, "BodyInstance", v)
    prof = v.get("CollisionProfileName"); ce = v.get("CollisionEnabled")
    n0 = changed[0]
    if prof == "Custom":                           # the per-channel responses of a Custom profile live in the struct itself
        put(lc, cls, comp, "BodyInstance", v)
    try:
        did = changed[0] != n0
        if isinstance(prof, str) and prof and prof != "Custom" and str(lc.get_collision_profile_name()) != prof:
            if not DRY: lc.set_collision_profile_name(prof)
            did = True
        if isinstance(ce, str):
            cev = enum_member(unreal.CollisionEnabled, ce)
            if cev is not SKIP and lc.get_collision_enabled() != cev:
                if not DRY: lc.set_collision_enabled(cev)
                did = True
        if did:
            changed[0] += 1; T.ok("would-set" if DRY else "set")
        else:
            T.ok("same")
    except Exception as ex:
        T.skip("set-failed", cls, comp, "BodyInstance"); m("  body failed %s %s: %s" % (cls, comp, str(ex)[:100]))

def put_mesh(lc, cls, comp, v):
    """StaticMesh: only where the live component has none"""
    n = prop_name(lc, "StaticMesh")
    if n is None:
        T.skip("unreadable", cls, comp, "StaticMesh"); return
    if lc.get_editor_property(n) is not None:
        T.ok("same"); return
    try:
        o = asset_obj(v)
    except Missing as ex:
        T.skip("asset-not-shipped", cls, comp, "StaticMesh"); m("  mesh not in the tree: %s (%s %s)" % (ex, cls, comp)); return
    if o is SKIP:
        T.skip("unconvertible", cls, comp, "StaticMesh"); return
    if DRY:
        T.ok("would-set"); return
    try:
        lc.set_static_mesh(o); changed[0] += 1; T.ok("set")
    except Exception as ex:
        T.skip("set-failed", cls, comp, "StaticMesh"); m("  set mesh failed %s %s: %s" % (cls, comp, str(ex)[:100]))

def put_materials(lc, cls, comp, v):
    """OverrideMaterials: empty slots only"""
    if not isinstance(v, list):
        T.skip("unconvertible", cls, comp, "OverrideMaterials"); return
    try:
        live = list(lc.get_editor_property("override_materials"))
    except Exception:
        T.skip("unreadable", cls, comp, "OverrideMaterials"); return
    want = [x if fr.is_ref(x) else None for x in v]
    for i in bp.mesh_slot_fill(live, want):
        try:
            o = asset_obj(want[i])
        except Missing as ex:
            T.skip("asset-not-shipped", cls, comp, "OverrideMaterials"); continue
        if o is SKIP:
            T.skip("unconvertible", cls, comp, "OverrideMaterials"); continue
        if DRY:
            T.ok("would-set"); continue
        try:
            lc.set_material(i, o); changed[0] += 1; T.ok("set")
        except Exception as ex:
            T.skip("set-failed", cls, comp, "OverrideMaterials")

def add_instance_component(a, cls, c, props, live_comps, ai):
    """a component the author added to this placement and the live actor lacks"""
    cp = c.get("ClassPath") or ""
    ccn = cp.rsplit(".", 1)[-1]
    try:
        k = unreal.load_class(None, cp)
    except Exception:
        k = None
    if k is None:
        T.skip("no-live-comp", cls, c["Name"], "(class %s)" % ccn); return None
    if DRY:
        T.ok("would-add"); return None
    try:                       # the editor's own 'Add Component' on a placed actor: an instance component, saved with the level
        sub = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
        hs = sub.k2_gather_subobject_data_for_instance(a)
        p = unreal.AddNewSubobjectParams(parent_handle=hs[0], new_class=k, blueprint_context=None)
        nh, fail = sub.add_new_subobject(p)
        lib = unreal.SubobjectDataBlueprintFunctionLibrary
        comp = lib.get_object(lib.get_data(nh))
    except Exception as ex:
        T.skip("no-live-comp", cls, c["Name"], "(add %s)" % str(ex)[:50]); return None
    if comp is None:
        T.skip("no-live-comp", cls, c["Name"], "(add returned none: %s)" % str(fail)[:40]); return None
    try:
        sub.rename_subobject(nh, unreal.Text(c["Name"]))
    except Exception:
        pass
    if comp.get_name() != c["Name"]:
        m("  BPPROPS-WARN component %s of %s kept the name %s (a second run would add it again)" % (c["Name"], a.get_actor_label(), comp.get_name()))
    par = props.get("AttachParent")
    if fr.is_level_ref(par):
        tail = fr.ref_parts(par)[1].split(":PersistentLevel.", 1)[-1].split(".")
        pc = live_comps.get(tail[1]) if len(tail) > 1 else None
        if pc is not None and isinstance(comp, unreal.SceneComponent):
            R = unreal.AttachmentRule.KEEP_RELATIVE
            try:
                comp.attach_to_component(pc, unreal.Name("None"), R, R, R, False)
            except Exception as ex:
                m("  attach failed %s.%s: %s" % (cls, c["Name"], str(ex)[:80]))
    if LIT and isinstance(comp, unreal.SceneComponent):
        try:
            comp.set_mobility(unreal.ComponentMobility.MOVABLE)
        except Exception:
            pass
    for k2 in ("RelativeLocation", "RelativeRotation", "RelativeScale3D"):
        if k2 in props:
            put(comp, cls, c["Name"], k2, props[k2])
    live_comps[c["Name"]] = comp
    changed[0] += 1; T.ok("added")
    m("ADDED %s.%s (%s) on %s" % (cls, c["Name"], ccn, a.get_actor_label()))
    return comp

# ---- the pass ----------------------------------------------------------------------------------------------------------------
n_actors = 0
for ai in ck.actors:
    e = ck.ex[ai]
    cp = e.get("ClassPath") or ""
    if not (cp.startswith("/Game/") and cp.endswith("_C")):
        continue
    cls = ck.cls_name(ai)
    n_actors += 1
    a = live_of(ai)
    if a is None:
        T.skip("no-live-actor", cls, "-", e.get("Name")); continue
    root_ci = ck.ref_idx((e.get("Properties") or {}).get("RootComponent"))
    live_comps = {}
    for lc in a.get_components_by_class(unreal.ActorComponent):
        live_comps[lc.get_name()] = lc
    # actor-level properties
    for k, v in (e.get("Properties") or {}).items():
        if k in fr.ACTOR_SKIP_PROPS or k in bp.BOOKKEEPING or bp.is_delegate(v):
            continue
        if isinstance(v, dict) and fr.is_level_ref(v):
            tail = fr.ref_parts(v)[1].split(":PersistentLevel.", 1)[-1].split(".")[0]
            if tail == e.get("Name"):
                continue
        if isinstance(v, list) and v and all(fr.is_level_ref(x) for x in v):
            if all(fr.ref_parts(x)[1].split(":PersistentLevel.", 1)[-1].split(".")[0] == e.get("Name") for x in v):
                continue
        if bp.script_owned(cls, "-", k):
            continue
        put(a, cls, "-", k, v)
    # components
    for ci in ck.comps_of(ai):
        c = ck.ex[ci]
        pr = c.get("Properties") or {}
        kind = bp.creation(pr)
        ccn = (c.get("ClassPath") or "").rsplit(".", 1)[-1]
        if kind == "ucs" or ccn == "MaterialInstanceDynamic" or bp.LIGHT_COMP_RE.search(ccn):
            continue
        own = bp.author_props(pr, is_root=(ci == root_ci), same_actor=e.get("Name"))
        lc = live_comps.get(c["Name"])
        if lc is None:
            if kind == "instance":
                lc = add_instance_component(a, cls, c, pr, live_comps, ai)
                if lc is None:
                    continue
            else:
                if own:
                    for k, v in own:
                        T.skip("no-live-comp", cls, c["Name"], k)
                continue
        own.sort(key=lambda kv: {"StaticMesh": 0, "BodyInstance": 1}.get(kv[0], 2))   # mesh, then the collision profile (setting it re-derives the per-flag values), then the rest
        own = [(k, v) for k, v in own if not bp.script_owned(cls, c["Name"], k)]
        for k, v in own:
            if k == "StaticMesh":
                put_mesh(lc, cls + "/" + ccn, c["Name"], v)
            elif k == "OverrideMaterials":
                put_materials(lc, cls + "/" + ccn, c["Name"], v)
            elif k == "BodyInstance":
                put_body(lc, cls + "/" + ccn, c["Name"], v)
            else:
                put(lc, cls + "/" + ccn, c["Name"], k, v)
        # settle: a later setter of this component can re-derive an earlier value (collision flags); a value that is already right is not counted
        for k, v in own:
            if k not in ("StaticMesh", "OverrideMaterials", "BodyInstance"):
                put(lc, cls + "/" + ccn, c["Name"], k, v, quiet=True)

# ---- spline-mesh Blueprint actors (ramps ...): the construction script made the segments, the live actor is a plain Actor without them ------
def _vec(d, dflt=0.0):
    d = d or {}
    return unreal.Vector(d.get("X", dflt), d.get("Y", dflt), d.get("Z", dflt))

def _class_default_mesh(cp):
    """the mesh the class's own construction script picks (the Default__ object's array of meshes, else the first mesh template component)"""
    leaf = "Game_" + cp.split(".")[0].replace("/Game/", "").replace("/", "_") + ".json"
    dirs = [d for d in os.environ.get("MAPPORT_BPCLASS_DIRS", "").split(":") if d]
    dirs.append(os.path.join(os.environ.get("MAPPORT_DATA", ""), "mapsrc-out", MAPN, "bundle", "other"))
    for d in dirs:
        fp = os.path.join(d, leaf)
        if not os.path.exists(fp):
            continue
        try:
            for x in json.load(open(fp, encoding="utf-8")):
                pr = x.get("Properties") or {}
                for v in ([pr.get("StaticMesh")] if pr.get("StaticMesh") else []) + list(pr.get("SplineMeshes") or []):
                    op = (v or {}).get("ObjectPath") or ""
                    if op.startswith("UnrealTournament/Content/"):
                        return "/Game/" + op[len("UnrealTournament/Content/"):].rsplit(".", 1)[0]
        except Exception:
            pass
    return None

_SPL_MESH = {}
def _spline_body_copy(path):
    """the ramp's mesh with REAL simple collision (a box from the bounds): a spline mesh is walked on, complex-as-simple is not trusted"""
    if path in _SPL_MESH:
        return _SPL_MESH[path]
    sm = unreal.load_asset(path)
    out = sm
    if sm is not None and not has_simple(sm):
        try:
            import collfix
            pkg, asset, _made = collfix.copy_for(path, sm)
            if asset is not None:
                ue.static_mesh_lib().add_simple_collisions(asset, unreal.ScriptingCollisionShapeType.BOX)   # (convex decomposition made hulls without geometry and crashed SetStartRoll); a spline mesh turns the box into a convex hull along the curve
                asset.get_editor_property("body_setup").set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AND_COMPLEX)
                unreal.EditorAssetLibrary.save_loaded_asset(asset)
                out = asset if has_simple(asset) else None
            else:
                out = None
        except Exception as ex:
            m("  spline body copy failed %s: %s" % (path, str(ex)[:80])); out = None
    _SPL_MESH[path] = out
    return out

def spline_ramps():
    n_ok = 0
    for ai in ck.actors:
        e = ck.ex[ai]
        segs = [ci for ci in ck.comps_of(ai) if (ck.ex[ci].get("ClassPath") or "").rsplit(".", 1)[-1] == "SplineMeshComponent"]
        if not segs:
            continue
        cls = ck.cls_name(ai)
        a = live_of(ai)
        if a is None:
            T.skip("no-live-actor", cls, "-", e.get("Name")); continue
        if a.get_class().get_path_name() != "/Script/Engine.Actor" or list(a.get_components_by_class(unreal.SplineMeshComponent)):
            continue          # a real class builds its own segments / already has them
        if DRY:
            T.ok("would-add"); continue
        dm = _class_default_mesh(e.get("ClassPath") or "")
        made = 0
        for ci in segs:
            c = ck.ex[ci]; pr = c.get("Properties") or {}
            sp = pr.get("SplineParams") or {}
            mp = None
            sv = pr.get("StaticMesh")
            if isinstance(sv, dict) and (sv.get("ObjectPath") or "").startswith("UnrealTournament/Content/"):
                mp = "/Game/" + sv["ObjectPath"][len("UnrealTournament/Content/"):].rsplit(".", 1)[0]
            mp = mp or dm
            if not mp or not asset_ok(mp):
                T.skip("no-live-comp", cls, c["Name"], "(spline mesh asset %s)" % mp); continue
            sm = _spline_body_copy(mp)
            if sm is None:
                T.skip("set-failed", cls, c["Name"], "(spline mesh body)"); continue
            try:
                sub = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
                hs = sub.k2_gather_subobject_data_for_instance(a)
                p = unreal.AddNewSubobjectParams(parent_handle=hs[0], new_class=unreal.SplineMeshComponent, blueprint_context=None)
                nh, fail = sub.add_new_subobject(p)
                lib = unreal.SubobjectDataBlueprintFunctionLibrary
                comp = lib.get_object(lib.get_data(nh))
                sub.rename_subobject(nh, unreal.Text(c["Name"]))
                comp.set_static_mesh(sm)
                comp.set_editor_property("forward_axis", unreal.SplineMeshAxis.Z)
                comp.set_start_and_end(_vec(sp.get("StartPos")), _vec(sp.get("StartTangent")), _vec(sp.get("EndPos")), _vec(sp.get("EndTangent")), True)
                sc0, sc1 = sp.get("StartScale") or {}, sp.get("EndScale") or {}
                comp.set_start_scale(unreal.Vector2D(sc0.get("X", 1.0), sc0.get("Y", 1.0)), True)
                comp.set_end_scale(unreal.Vector2D(sc1.get("X", 1.0), sc1.get("Y", 1.0)), True)
                comp.set_start_roll(float(sp.get("StartRoll", 0.0)), True)
                comp.set_end_roll(float(sp.get("EndRoll", 0.0)), True)
                comp.set_collision_profile_name("BlockAll")
                comp.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
                for i, om in enumerate(pr.get("OverrideMaterials") or []):
                    mo = asset_obj(om) if om else None
                    if mo is not None:
                        comp.set_material(i, mo)
                made += 1
            except Exception as ex:
                T.skip("set-failed", cls, c["Name"], "(spline segment: %s)" % str(ex)[:60])
        if made:
            changed[0] += 1; T.ok("set"); n_ok += 1
            m("  SET %s: %d spline mesh segment(s) added to the plain actor" % (a.get_actor_label(), made))
    return n_ok

# ---- lifts carry players: the platform mesh has a body the pawn stands on ---------------------------------------------------
def has_simple(sm):
    """does a pawn's sweep find this mesh?  REAL simple collision elements only: complex-as-simple is not trusted (the cooked client
    let pawns fall through such a mesh in FR-BrokenStreet although every editor trace called it solid)"""
    bs = sm.get_editor_property("body_setup")
    if bs is None:
        return False
    g = bs.get_editor_property("agg_geom")
    return any(len(g.get_editor_property(k)) for k in ("convex_elems", "box_elems", "sphere_elems", "sphyl_elems"))

def lift_platforms():
    try:
        import collfix
    except Exception as ex:
        m("BPPROPS-WARN no collfix (%s): lift platform bodies not checked" % str(ex)[:60]); return
    for a in acts:
        try:
            cn = a.get_class().get_name()
        except Exception:
            continue
        if not bp.lift_class(cn) or cn in ("Actor",) or "Exit" in cn:   # an exit marker has no platform
            continue
        mesh_c = None
        for lc in a.get_components_by_class(unreal.StaticMeshComponent):
            if not lc.get_name().startswith(("Top", "Preview")):
                mesh_c = lc
                if lc.get_name() == "Mesh":
                    break
        if mesh_c is None:
            T.skip("no-live-comp", cn, "Mesh", "(platform)"); continue
        try:
            sm = mesh_c.get_editor_property("static_mesh")
            if sm is None:
                T.skip("no-live-comp", cn, "Mesh", "(platform mesh None)"); continue
            if has_simple(sm):
                T.ok("same"); continue
            if DRY:
                T.ok("would-set"); m("  WOULD-SET %s platform body %s" % (a.get_actor_label(), sm.get_name())); continue
            pkg, asset, _made = collfix.copy_for(sm.get_path_name().split(".")[0], sm)
            if asset is None:
                T.skip("set-failed", cn, "Mesh", "(platform body copy)"); continue
            # a box from the mesh bounds as REAL simple collision on the copy (complex-as-simple off)
            if not has_simple(asset):
                ue.static_mesh_lib().add_simple_collisions(asset, unreal.ScriptingCollisionShapeType.BOX)
                bs_ = asset.get_editor_property("body_setup")
                bs_.set_editor_property("collision_trace_flag", unreal.CollisionTraceFlag.CTF_USE_SIMPLE_AND_COMPLEX)
                unreal.EditorAssetLibrary.save_loaded_asset(asset)
                if not has_simple(asset):
                    T.skip("set-failed", cn, "Mesh", "(platform box)"); continue
            mesh_c.set_static_mesh(asset)
            # the lift's construction script builds the platform from its "Lift Mesh" property on every load: the property gets
            # the copy too, otherwise the next load puts the author's mesh (no body) back
            for pn in ("lift_mesh", "LiftMesh"):
                try:
                    cur = a.get_editor_property(pn)
                except Exception:
                    continue
                if cur is not None:
                    a.set_editor_property(pn, asset); break
            if mesh_c.get_collision_enabled() == unreal.CollisionEnabled.NO_COLLISION:
                mesh_c.set_collision_enabled(unreal.CollisionEnabled.QUERY_AND_PHYSICS)
            changed[0] += 1; T.ok("set"); m("  SET %s platform body: %s -> %s (box from the mesh bounds)" % (a.get_actor_label(), sm.get_name(), asset.get_name()))
        except Exception as ex:
            T.skip("set-failed", cn, "Mesh", "(platform body)"); m("  platform body failed %s: %s" % (a.get_actor_label(), str(ex)[:100]))

lift_platforms()
try:
    spline_ramps()
except Exception as ex:
    m("BPPROPS-WARN spline_ramps failed: %r" % ex)

m("BPPROPS-SUMMARY source_bp_actors=%d changed=%d %s dry=%s" % (n_actors, changed[0], dict(T.done), DRY))
for line in T.lines():
    m(line)
m(T.verdict())
if changed[0] and not DRY:
    ok = ue.save_map(world, PKG)
    m("save_map ok=%s" % ok)
m("done")
