"""Gameplay-actor leg for the UT4 map-reconstruction batch (UE5.8 UT editor, headless).

The CUE4Parse dump exports blueprint-instance actors (pickups, weapon bases, jump
pads, lifts, doors, rally points, flag bases, team decos...) as bare "UObject"
entries because their BlueprintGeneratedClass lives OUTSIDE the map pak. This leg
restores them GENERICALLY:

  - for every PersistentLevel UObject export, derive the base blueprint name
    (strip instance-number suffixes), locate "<Base>.uasset" in the shipped
    base-pak listing, and load its _C class from the project content
  - spawn at the root component's transform (resolved via export index)
  - pass through settable instance properties: WeaponType (weapon on the base),
    JumpTarget, colors, scalars, team ids... (component refs skipped - the BP
    reconstructs its own components)
  - restore/patch the UTLevelSummary (Title/Author/OptimalTeamPlayerCount) so
    offline bot auto-fill works (missing summary => 1-bot matches)

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS, MAPPORT_BASEPAK_LIST
"""
import unreal, os, json, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
try:
    import bp_props
except Exception:                       # the pure rules are optional here: without them no twin is looked for
    class bp_props:
        stock_twin = staticmethod(lambda base, names: None)

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/import_gameplay_status.txt")
BASEPAK = os.environ.get("MAPPORT_BASEPAK_LIST", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/basepak-mac.list")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("GAMEPLAY: " + str(s))

exports = json.load(open(JSON_IN, encoding="utf-8"))
m("exports=%d" % len(exports))

# base-pak class lookup: basename -> /Game or /Engine package path
pak_index = {}
for line in open(BASEPAK, encoding="utf-8", errors="replace"):
    line = line.strip()
    if not line.endswith(".uasset"):
        continue
    base = line.rsplit("/", 1)[1][:-len(".uasset")]
    if line.startswith("UnrealTournament/Content/"):
        pkg = "/Game/" + line[len("UnrealTournament/Content/"):-len(".uasset")]
    elif line.startswith("Engine/Content/"):
        pkg = "/Engine/" + line[len("Engine/Content/"):-len(".uasset")]
    else:
        continue
    pak_index.setdefault(base, []).append(pkg)

def export_by_path(op):
    mm = re.search(r"\.(\d+)$", op or "")
    if mm:
        i = int(mm.group(1))
        if 0 <= i < len(exports):
            return exports[i]
    return None

def base_name(n):
    n = re.sub(r"_\d+$", "", n)      # WeaponBase7_143 -> WeaponBase7
    n = re.sub(r"\d+$", "", n)       # WeaponBase7 -> WeaponBase
    return n.rstrip("_")

def vec(d, default=(0.0, 0.0, 0.0)):
    if not isinstance(d, dict):
        return unreal.Vector(*default)
    return unreal.Vector(float(d.get("X", 0)), float(d.get("Y", 0)), float(d.get("Z", 0)))

def rotator(d):
    if not isinstance(d, dict):
        return unreal.Rotator(0, 0, 0)
    return unreal.Rotator(roll=float(d.get("Roll", 0)), pitch=float(d.get("Pitch", 0)),
                          yaw=float(d.get("Yaw", 0)))

def to_pkg(op):
    op = re.sub(r"\.\d+$", "", op or "")
    if op.startswith("UnrealTournament/Content/"):
        return "/Game/" + op[len("UnrealTournament/Content/"):]
    if op.startswith("Engine/Content/"):
        return "/Engine/" + op[len("Engine/Content/"):]
    return op

def snake(name):
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()

def convert_val(v):
    """dump JSON value -> unreal value (or raise to skip)"""
    if isinstance(v, dict):
        keys = set(v.keys())
        if {"X", "Y", "Z"} <= keys:
            return vec(v)
        if {"Pitch", "Yaw", "Roll"} <= keys:
            return rotator(v)
        if {"R", "G", "B", "A"} <= keys and "Hex" in keys:
            mx = max(float(v["R"]), float(v["G"]), float(v["B"]), 1.0)
            if mx <= 255 and any(float(v[k]) > 1.0 for k in "RGB"):
                return unreal.Color(r=int(v["R"]), g=int(v["G"]), b=int(v["B"]), a=int(v["A"]))
            return unreal.LinearColor(float(v["R"]), float(v["G"]), float(v["B"]), float(v["A"]))
        if "ObjectPath" in keys:
            oname = v.get("ObjectName", "")
            path = to_pkg(v["ObjectPath"])
            if ":PersistentLevel." in oname:
                raise ValueError("component/level ref")
            if oname.startswith("BlueprintGeneratedClass'"):
                cls = ue.assets.load_blueprint_class(path)
                if cls is None:
                    raise ValueError("class not found " + path)
                return cls
            a = unreal.load_asset(path)
            if a is None:
                raise ValueError("asset not found " + path)
            return a
        raise ValueError("unhandled dict")
    if isinstance(v, str):
        # blueprint/native enum strings: "E_TeamDeco::NewEnumerator1" -> byte 1;
        # "SomeEnum::EntryName" -> unreal.SomeEnum.ENTRY_NAME when exposed
        mm = re.match(r"^\w+::NewEnumerator(\d+)$", v)
        if mm:
            return int(mm.group(1))
        mm = re.match(r"^(\w+)::(\w+)$", v)
        if mm:
            et = getattr(unreal, mm.group(1), None)
            for cand in (mm.group(2).upper(), snake(mm.group(2)).upper()):
                if et is not None and hasattr(et, cand):
                    return getattr(et, cand)
            raise ValueError("enum unresolved " + v)
        return v
    if isinstance(v, (int, float, bool)):
        return v
    raise ValueError("unhandled type")

world = ue.load_map(PKG)
eas = ue.actors()
existing = {a.get_actor_label() for a in eas.get_all_level_actors()}

spawned, skipped = {}, {}
prop_skips = {}    # (class, property, reason) -> actors: every instance property this leg did not set
LIGHT_OVR = {}     # light overrides applied from the dump, by property
import bp_light_values as blv
_LIGHT_BY_OUTER = blv.index(exports)
adopted = []      # actors created although their construction script raised (see SPAWN-ADOPT)
# MAPPORT_GAMEPLAY_ONLY="Generic_Lift,..." = REPAIR of an already built map: only source actors whose class name contains
# one of the names are handled, and an actor of the class that an earlier run left at the source position without the
# RESTORED_ label (the unconfigured orphan of a construction-script error) is adopted and configured instead of a second
# one being spawned on top of it.  The level summary is left alone.  Unset = the normal leg.
ONLY = [x for x in os.environ.get("MAPPORT_GAMEPLAY_ONLY", "").split(",") if x.strip()]
def _orphan_at(cls, loc):
    for x in eas.get_all_level_actors():
        if x.get_class() == cls and not x.get_actor_label().startswith("RESTORED_"):
            l = x.get_actor_location()
            if abs(l.x - loc.x) + abs(l.y - loc.y) + abs(l.z - loc.z) <= 1.5:
                return x
    return None
for e in exports:
    if (e.get("Type") != "UObject" and not (ONLY and str(e.get("Type") or "").endswith("_C"))) or e.get("Outer") != "PersistentLevel":
        continue
    if ONLY and not any(o in (e.get("ClassPath") or "").rsplit(".", 1)[-1] for o in ONLY):
        continue
    name = e.get("Name", "")
    label = "RESTORED_" + name
    _stand_ins = []
    if label in existing and ONLY:
        # repair of a built map: an earlier step may have left a plain Actor under this label (no class, no logic, no body); it is
        # replaced once the real actor exists (below), never before
        for x in eas.get_all_level_actors():
            try:
                if x.get_actor_label() == label and x.get_class().get_path_name() == "/Script/Engine.Actor":
                    _stand_ins.append(x)
            except Exception:
                pass
    if label in existing and not _stand_ins:
        continue
    props = e.get("Properties", {}) or {}
    b = base_name(name)
    # TRUE class from the export table (dumper v4 ClassPath).  The object name
    # is only a designer label: guessing the class from it picks the WRONG
    # blueprint whenever another asset shares the stripped name (an actor
    # named RallyPointN of class BP_RallyPoint_C resolved to the unrelated
    # legacy RallyPoint_C) and drops every actor that was renamed.
    cp = e.get("ClassPath") or ""
    true_cls = None
    if cp:
        cb = cp.rsplit(".", 1)[-1]
        b = cb[:-2] if cb.endswith("_C") else cb
        try:
            if cp.startswith("/Script/") or ue.asset_exists(cp.split(".", 1)[0]):
                true_cls = ue.load_class(cp) if cp.startswith("/Script/") else unreal.load_class(None, cp)
        except Exception:
            true_cls = None
    # optional class substitutions for BPs whose exact class never shipped, e.g.
    # MAPPORT_CLASS_SUBS="BP_TeamDeco_WeaponShield=BP_TeamDeco_WeaponShield_Lance,Foo=Bar"
    subs = dict(kv.split("=", 1) for kv in os.environ.get("MAPPORT_CLASS_SUBS", "").split(",") if "=" in kv)
    if b in subs and not pak_index.get(b):
        b = subs[b]
    cands = pak_index.get(b, [])
    _twin_used = False
    cls = true_cls
    if cls is None and len(cands) >= 1:
        # prefer Blueprints/Pickups paths on ambiguity
        cands = sorted(cands, key=lambda p: ("/Blueprints/" not in p and "/Pickups/" not in p, len(p)))
        cls = ue.assets.load_blueprint_class(cands[0])
    if cls is None:
        # a map-local Blueprint of the Generic_Lift family whose own class does not load: the stock lift stands in with the author's values
        _fam = bp_props.stock_twin(b, set(pak_index))
        if _fam and pak_index.get(_fam):
            _c = sorted(pak_index[_fam], key=lambda p: ("/Blueprints/" not in p, len(p)))
            cls = ue.assets.load_blueprint_class(_c[0])
            if cls is not None:
                m("SPAWN-TWIN %s (%s): the class does not load, the stock %s stands in" % (name, b, _fam))
                _twin_used = True
    if cls is None:
        cls = getattr(unreal, b, None)          # native class fallback
        try:
            is_actor = cls and issubclass(cls, unreal.Actor)
        except Exception:
            is_actor = False
        if not is_actor:
            skipped[b] = skipped.get(b, 0) + 1
            continue
    root = export_by_path((props.get("RootComponent") or {}).get("ObjectPath"))
    rp = (root or {}).get("Properties", {}) or {}
    loc = vec(rp.get("RelativeLocation"))
    rot = rotator(rp.get("RelativeRotation"))
    _before = set(x.get_path_name() for x in eas.get_all_level_actors())
    _old = _orphan_at(cls, loc) if ONLY else None
    try:
        if _old is not None:
            a = _old; adopted.append(a)
            m("SPAWN-ADOPT %s (%s): actor %s [%s] of an earlier run found at the source position; kept and configured" % (name, b, a.get_name(), a.get_actor_label()))
        else:
            a = eas.spawn_actor_from_class(cls, loc, rot)
    except Exception as ex:
        # A Blueprint whose construction script reads a not-yet-set instance property raises here although the actor
        # WAS created (Generic_Lift: "Accessed None trying to read property Mesh" in GetStops).  Before, such an actor
        # stayed in the map unlabelled and with none of the author's properties (CTF-Face2-UT99_metal-4: 7 lifts at
        # the source transform with the Blueprint's default travel) and was counted as skipped.  It is adopted: labelled,
        # given the instance properties below, and its construction script is run again with them set.
        a = None
        for x in eas.get_all_level_actors():
            if x.get_path_name() not in _before and x.get_class() == cls:
                a = x; break
        if a is None:
            m("SPAWN-FAIL %s (%s): %r  [not final: faithful_restore tries it again, the result is in <map>-accounting.json]" % (name, b, ex))
            skipped[b] = skipped.get(b, 0) + 1
            continue
        m("SPAWN-ADOPT %s (%s): construction script raised (%s); actor %s kept and configured" % (name, b, str(ex)[:120], a.get_name()))
        adopted.append(a)
    for x in _stand_ins:
        if a is not None and x is not a:
            try:
                eas.destroy_actor(x); m("REPAIR replaced the plain stand-in %s" % label)
            except Exception:
                pass
    if a is not None and _twin_used:
        # an earlier step left a plain Actor of the same name at this place (no logic, no body): the twin replaces it
        for x in list(eas.get_all_level_actors()):
            try:
                if x is a or x.get_class().get_path_name() != "/Script/Engine.Actor":
                    continue
                if x.get_actor_label() not in (name, "RESTORED_" + name):
                    continue
                l = x.get_actor_location()
                if abs(l.x - loc.x) + abs(l.y - loc.y) + abs(l.z - loc.z) <= 2.0:
                    eas.destroy_actor(x); m("SPAWN-TWIN removed the plain stand-in %s" % x.get_actor_label())
            except Exception:
                pass
    if a is None:
        m("SPAWN-NONE %s (%s)" % (name, b))
        skipped[b] = skipped.get(b, 0) + 1
        continue
    if rp.get("RelativeScale3D"):
        a.set_actor_scale3d(vec(rp["RelativeScale3D"], (1, 1, 1)))
    a.set_actor_label(label)
    # instance property pass-through
    applied = []
    for k, v in props.items():
        if k in ("RootComponent", "BlueprintCreatedComponents", "InstanceComponents"):
            continue
        try:
            val = convert_val(v)
        except Exception as cex:
            # counted, not silent: faithful_restore / restore_bp_props.py try these values again later; what they cannot carry is
            # named in BPPROPS-SKIP lines and the BPPROPS-CHECK verdict.  A reference into the level is by design not set here.
            why = str(cex).split(" ")[0] or "unconverted"
            prop_skips[(b, k, why)] = prop_skips.get((b, k, why), 0) + 1
            continue
        ok = False
        cands = [k, snake(k)]
        if re.match(r"^b[A-Z]", k):
            cands.append(snake(k[1:]))    # UE python strips the b-prefix on bools
        for prop_name in cands:
            try:
                a.set_editor_property(prop_name, val)
                ok = True
                break
            except Exception:
                pass
        if not ok and isinstance(v, str) and "::" in v:
            # enum property: the enum type is only reachable via the current
            # value's python type (user enums are not unreal.* attributes)
            entry = v.split("::")[-1]
            mm = re.match(r"NewEnumerator(\d+)$", entry)
            for prop_name in cands:
                try:
                    cur = a.get_editor_property(prop_name)
                except Exception:
                    continue
                ec = type(cur)
                target = None
                if mm:
                    want = int(mm.group(1))
                    for member_name in dir(ec):
                        try:
                            attr = getattr(ec, member_name)
                            if isinstance(attr, ec) and int(attr.value) == want:
                                target = attr
                                break
                        except Exception:
                            pass
                if target is None:
                    for name_c in (entry.upper(), snake(entry).upper()):
                        if hasattr(ec, name_c):
                            target = getattr(ec, name_c)
                            break
                if target is not None:
                    try:
                        a.set_editor_property(prop_name, target)
                        ok = True
                    except Exception:
                        pass
                if ok:
                    break
        if ok:
            applied.append(k)
        else:
            prop_skips[(b, k, "set-refused")] = prop_skips.get((b, k, "set-refused"), 0) + 1
    # The author's per-instance values of the Blueprint's OWN light components (a WallTorch with Intensity 9000 and
    # AttenuationRadius 3000 on its "PointLight") are exports of their own in the dump; the pass above skips component
    # refs, so the spawned torch kept the class default (5500 / 375) and no room got the torch light (FR-Serenity_UT4: all 22).
    try:
        for _n, _k in blv.apply(a, _LIGHT_BY_OUTER.get(name, []), m, eas).items():
            LIGHT_OVR[_n] = LIGHT_OVR.get(_n, 0) + _k
    except Exception as ex_l:
        m("LIGHT-OVERRIDE %s failed %r" % (name, ex_l))
    spawned[b] = spawned.get(b, 0) + 1
    if applied:
        m("spawned %s (%s) props=%s" % (name, b, applied))
    if adopted and adopted[-1] is a:
        try:
            a.rerun_construction_scripts()
            m("  construction script of %s re-run with the instance properties: ok" % label)
        except AttributeError:
            # no such call in this editor's Python: every set_editor_property above already re-ran the construction script
            m("  construction script of %s: no rerun call in this editor; it ran with each property set" % label)
        except Exception as ex2:
            m("  ADOPT-CHECK FAIL %s (%s): construction script still raises with the instance properties set: %s" % (label, b, str(ex2)[:160]))

if adopted: m("ADOPTED after a construction-script error: %d" % len(adopted))
for (_c, _k, _why), _n in sorted(prop_skips.items(), key=lambda kv: -kv[1])[:80]:
    m("GAMEPLAY-PROP-SKIP %s %s %s x%d" % (_c, _k, _why.replace(" ", "_"), _n))
m("GAMEPLAY-PROP-SKIPS total=%d kinds=%d (not final: restore_bp_props.py carries what it can, its verdict is BPPROPS-CHECK)" % (sum(prop_skips.values()), len(prop_skips)))
m("SPAWNED by class: %s" % json.dumps(spawned))
m("LIGHT-OVERRIDES applied from the dump: %s" % json.dumps(LIGHT_OVR))
m("SKIPPED (no class): %s" % json.dumps(skipped))

# --- UTLevelSummary: restore title/author/optimal players (bot auto-fill) ---
summary_dump = None if ONLY else next((e for e in exports if e.get("Type") == "UTLevelSummary"), None)
if summary_dump:
    sp = summary_dump.get("Properties", {}) or {}
    obj = unreal.load_object(None, PKG + ".LevelSummary")
    if obj is None:
        try:
            pkg_obj = unreal.load_package(PKG)
            obj = unreal.new_object(unreal.UTLevelSummary, outer=pkg_obj, name="LevelSummary")
        except Exception as ex:
            m("LevelSummary create failed %r" % ex)
    if obj:
        for k in ("Title", "Author"):
            if k in sp:
                try:
                    obj.set_editor_property(k.lower(), sp[k])
                except Exception as ex:
                    m("summary set %s failed %r" % (k, ex))
        for k in ("OptimalTeamPlayerCount", "OptimalPlayers"):
            if k in sp:
                for pn in (k, snake(k)):
                    try:
                        obj.set_editor_property(pn, int(sp[k]))
                        break
                    except Exception:
                        pass
        # Screenshot = the map's 'starting picture' (lobby tile + loading + intro
        # backdrop).  The author embeds it in the map package; the recover leg
        # reimports it at its original /Game path - wire it back up.
        ss_ref = sp.get("ScreenshotReference") or ((sp.get("Screenshot") or {}).get("ObjectPath") or "")
        ss_pkg = str(ss_ref).split(".")[0]
        ss_pkg = ss_pkg.replace("UnrealTournament/Content/", "/Game/") if ss_pkg.startswith("UnrealTournament/") else ss_pkg
        if ss_pkg.startswith("/Game/"):
            tex = unreal.load_asset(ss_pkg)
            if tex and "/maps/" in ss_pkg.lower():   # any spelling and any depth: /Game/maps/ and /Game/RestrictedAssets/Maps/P4V/.../Thumbnail_-_FR_Hill (FR-Hill, FR-Hydrodam: the cook calls it missing)
                # the cooker refuses /Game/Maps/** packages (LegacyIterativeCook
                # 'Unable to find package') - relocate the screenshot into the
                # map-pak namespace which provably cooks
                dst = "/Game/RecoveredMaps/SS_%s" % PKG.rsplit("/", 1)[1].replace("-", "_")
                if not ue.asset_exists(dst):
                    ue.assets.duplicate_asset(ss_pkg, dst)
                    ue.assets.save_asset(dst)
                tex = unreal.load_asset(dst)
                ss_pkg = dst
            if tex:
                try:
                    obj.set_editor_property("screenshot", tex)
                    m("LevelSummary screenshot restored: %s" % ss_pkg)
                except Exception as ex:
                    m("summary screenshot failed %r" % ex)
            else:
                m("LevelSummary screenshot MISSING from tree: %s" % ss_pkg)
        desc = sp.get("Description")
        if isinstance(desc, dict) and desc.get("SourceString") is not None:
            try:
                obj.set_editor_property("description", str(desc.get("LocalizedString") or desc.get("SourceString")))
            except Exception:
                pass
        m("LevelSummary restored: title=%r optimal_team=%s" % (sp.get("Title"), sp.get("OptimalTeamPlayerCount")))
elif not ONLY:
    m("no UTLevelSummary in dump")

ok = ue.save_map(world, PKG)
m("save_map ok=%s" % ok)
m("done")
