"""override_check.py -- did the map keep the material overrides its source records?  (read-only leg)

A StaticMeshActor's OverrideMaterials in the dump are what the author put on that mesh.  Legs between the import and the
final map move those materials (stand-ins at the same path, MatFix copies of map-local assets, flagged usage copies,
glass/liquid rebinds) and can lose one without a line (FR-D-Day-v3: 26 overrides pointed at relocated copies that were
never saved, and the map passed "0 missing").  This leg loads the final map and compares, per source actor and per override slot, the recorded material with the material now on that
slot.  A source actor is matched 1. by NAME (the import and the faithful leg label every actor with its source name),
2. by mesh + the world position its attach chain gives (a child actor's RelativeLocation is relative to its parent; the
faithful leg re-attaches it), 3. by mesh + the recorded location read as a world position.  Stacked copies of a mesh
count when ANY of them carries the material.  Every slot lands in exactly one class:

  ok           the same path, or a copy with the same name: relocate_maplocal (/Game/RecoveredMaps/MatFix/<name>),
               matfix_usage (MatFix/<Map>/<name>), a stand-in / rebuilt instance at the path
  replaced_by  a deliberate rebind by one of our legs, named:  fix_liquid_material:glass (a glass-like material ->
               stock M_Glass / M_GlassClear), fix_liquid_material:liquid (M_ChocolatePool/Flow), verify_visible:rebuilt
               (M_<name>_Rebuilt), verify_visible:tan (tan fallback for a material that is not in the tree)
  dropped      NO override / None on the slot, or stock glass on a material that is not glass-like (the glass rebind keys
               on the material it finds: the override was gone and the mesh's own glass slot came through), although the
               recorded material or a copy of it is in the tree.  Sub-counts: maps = recorded path under /Game/[Mm]aps
  unknown      another material that no rule above explains (reported by name; counts with dropped for FAIL)
  unrecovered  nothing on the slot and the recorded material is not in the tree at all
  no_actor     NO actor of that name and no component of that mesh at either position: the conversion did not build it
  no_comp      the actor is in the map, but has no static mesh component (mesh not set / not in the tree)
  instanced    not found, and the source component is an instanced / foliage component (not a placed component)
  bp_component not found, and the source component is made by a Blueprint construction script
  no_slot      the override index is beyond the mesh's material slots in the tree

Side counts (a slot keeps its class): match=name:N,parent:N,pos:N (how its actor was found), mesh_changed (the named
actor carries another mesh), moved (the matched component is not where the source's attach chain puts it: an actor whose
parent was not built or not re-attached sits at its RELATIVE location; listed as "moved <name> ...").

Status line per map:
  OVERRIDE-CHECK OK|INFO|FAIL dropped=N (K materials, maps=M) unknown=U ok=.. replaced_by=<leg>:N,.. unrecovered=.. no_actor=.. no_slot=.. no_comp=.. instanced=.. bp_component=.. moved=.. mesh_changed=.. match=.. : <names x count>
FAIL only with MAPPORT_OVERRIDE_CHECK_FAIL=1 and dropped+unknown > 0 (default INFO: report only).
env: MAPPORT_OUTPKG + MAPPORT_JSON (one map), or MAPPORT_OVERRIDE_MAPS="A,B,.." (each /Game/RecoveredMaps/<Map> with
     $MAPPORT_WORK/<Map>-actors.json; per-map status in MAPPORT_OVERRIDE_OUT/<Map>.txt, rows appended to
     MAPPORT_OVERRIDE_OUT/override_check.tsv); MAPPORT_STATUS
"""
import unreal, os, re, json, math
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.environ.get('MAPPORT_SCRIPTS') or os.environ.get('MAPPORT_WORK', ''), os.path.dirname(os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

SF = os.environ.get("MAPPORT_STATUS", "/tmp/override_check.txt")
AS_FAIL = os.environ.get("MAPPORT_OVERRIDE_CHECK_FAIL", "0") == "1"
MATFIX = "/Game/RecoveredMaps/MatFix"
GLASS = (os.environ.get("MAPPORT_GLASS_STOCK", "/Game/StarterContent/Materials/M_Glass").lower(), (MATFIX + "/M_GlassClear").lower())
GLASSY = ("glass", "window", "windshield", "transparent", "wr_glass")     # fix_liquid_material.GLASS_KW
TAN = os.environ.get("MAPPORT_TAN_FALLBACK", "/Game/StarterContent/Materials/M_Rock_Sandstone").lower()
WORK = os.environ.get("MAPPORT_WORK", "")
OUTDIR = os.environ.get("MAPPORT_OVERRIDE_OUT", "")
open(SF, "w").close()
_sinks = [SF]
def m(s):
    for f in _sinks:
        with open(f, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("OVERRIDECHECK: " + str(s))

exports = []; by_actor_comp = {}

def comp_of(actor, sub):
    props = actor.get("Properties", {}) or {}
    for key, ref in props.items():
        if not isinstance(ref, dict) or "ObjectPath" not in ref:
            continue
        oname = ref.get("ObjectName", "")
        if sub.lower() not in oname.lower():
            continue
        mi = re.search(r"\.(\d+)$", ref["ObjectPath"])
        if mi:
            idx = int(mi.group(1))
            if 0 <= idx < len(exports):
                cand = exports[idx]
                mn = re.search(r"\.([^.']+)'$", oname)
                if mn and cand.get("Name") == mn.group(1):
                    return cand
        mn = re.search(r"\.([^.']+)'$", oname)
        if mn:
            cand = by_actor_comp.get((actor.get("Name", ""), mn.group(1)))
            if cand:
                return cand
    for (an, cn), c in by_actor_comp.items():
        if an == actor.get("Name") and sub.lower() in c.get("Type", "").lower():
            return c
    return None



def game(pkg):
    p = re.sub(r"\.\d+$", "", pkg or "")
    d, _, n = p.rpartition("/"); p = (d + "/" if d else "") + n.split(".")[0]
    p = re.sub(r"^/?UnrealTournament/Content/", "/Game/", p); p = re.sub(r"^/?Engine/Content/", "/Engine/", p)
    return p

def base(p):
    return (p or "").rsplit("/", 1)[-1].lower()

def comp_ref(ref):
    """an in-level component reference -> (owning actor name, its export or None)"""
    if not isinstance(ref, dict): return None, None
    mm = re.search(r"PersistentLevel\.([^.']+)\.([^.']+)'$", ref.get("ObjectName", ""))
    if not mm: return None, None
    mi = re.search(r"\.(\d+)$", ref.get("ObjectPath", "")); c = None
    if mi and int(mi.group(1)) < len(exports) and exports[int(mi.group(1))].get("Name") == mm.group(2): c = exports[int(mi.group(1))]
    return mm.group(1), (c or by_actor_comp.get((mm.group(1), mm.group(2))))

def world_of(p):
    """world position of a component from its attach chain (FTransform: scale, rotate, translate per level) -> (xyz, parent actor)"""
    v = [0.0, 0.0, 0.0]; parent = None; n = 0
    while isinstance(p, dict) and n < 16:
        s = p.get("RelativeScale3D") or {}; l = p.get("RelativeLocation") or {}; r = p.get("RelativeRotation") or {}
        pi, ya, ro = [math.radians(float(r.get(k, 0))) for k in ("Pitch", "Yaw", "Roll")]
        cp, sp, cy, sy, cr, sr = math.cos(pi), math.sin(pi), math.cos(ya), math.sin(ya), math.cos(ro), math.sin(ro)
        ax = ((cp * cy, cp * sy, sp), (sr * sp * cy - cr * sy, sr * sp * sy + cr * cy, -sr * cp), (-(cr * sp * cy + sr * sy), cy * sr - cr * sp * sy, cr * cp))
        v = [v[i] * float(s.get(k, 1)) for i, k in enumerate("XYZ")]
        v = [v[0] * ax[0][j] + v[1] * ax[1][j] + v[2] * ax[2][j] + float(l.get(k, 0)) for j, k in enumerate("XYZ")]
        an, c = comp_ref(p.get("AttachParent")); parent = parent or an
        p = (c or {}).get("Properties") if c else None; n += 1
    return tuple(v), parent

def check(outpkg, json_in):
    global exports, by_actor_comp
    short = outpkg.rsplit("/", 1)[-1]
    exports = json.load(open(json_in, encoding="utf-8")); by_actor_comp = {}
    for c in exports:
        outer = c.get("Outer")
        if isinstance(outer, dict):
            mm = re.search(r"PersistentLevel\.([^.']+)'", outer.get("ObjectName", ""))
            if mm: by_actor_comp[(mm.group(1), c.get("Name", ""))] = c

    def in_tree(p):
        """the recorded material, or a relocated copy of it, exists"""
        n = p.rsplit("/", 1)[-1]
        return ue.asset_exists(p) or ue.asset_exists(MATFIX + "/" + n) or ue.asset_exists(MATFIX + "/" + short + "/" + n)

    want = []
    for e in exports:
        if e.get("Type") != "StaticMeshActor": continue
        c = comp_of(e, "StaticMeshComponent")
        p = (c or {}).get("Properties") or {}
        oms = p.get("OverrideMaterials")
        if not isinstance(oms, list) or not isinstance(p.get("StaticMesh"), dict): continue
        slots = {}
        for i, om in enumerate(oms):
            if isinstance(om, dict) and om.get("ObjectPath"):
                slots[i] = game(om["ObjectPath"])
        if not slots: continue
        v = p.get("RelativeLocation") or {}
        wloc, parent = world_of(p)
        kind = "instanced" if "Instanced" in c.get("Type", "") else ("bp_component" if "ConstructionScript" in str(p.get("CreationMethod", "")) else "")
        want.append((e.get("Name", ""), base(game(p["StaticMesh"].get("ObjectPath", ""))), (float(v.get("X", 0)), float(v.get("Y", 0)), float(v.get("Z", 0))), slots, wloc, parent, kind))
    nslots = sum(len(w[3]) for w in want)
    m("%s: source actors with overrides: %d (slots %d)" % (short, len(want), nslots))

    ue.load_map(outpkg)
    have = {}; named = {}
    for a in ue.actors().get_all_level_actors():
        try:
            lab = a.get_actor_label(); named.setdefault(lab, [])
            for c in a.get_components_by_class(unreal.StaticMeshComponent):
                sm = c.get_editor_property("static_mesh")
                if sm is None: continue
                l = c.get_world_location()
                mn = base(sm.get_path_name().split(".")[0])
                have.setdefault((round(l.x / 4.0), round(l.y / 4.0), round(l.z / 4.0)), []).append((c, mn, l, lab))
                named[lab].append((c, mn, l, lab))
        except Exception:
            pass

    def at(name, mesh, loc):
        k = (round(loc[0] / 4.0), round(loc[1] / 4.0), round(loc[2] / 4.0)); out = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for c, mn, l, lab in have.get((k[0] + dx, k[1] + dy, k[2] + dz), []):
                        d = abs(l.x - loc[0]) + abs(l.y - loc[1]) + abs(l.z - loc[2])
                        if d < 3.0 and (mn == mesh or mn.startswith(mesh)):      # a rebuilt copy of a mesh keeps the name as a prefix
                            out.append((0 if (name and name in lab) else 1, d, len(out), c, lab))
        return [(c, lab) for _a, _d, _i, c, lab in sorted(out, key=lambda x: x[:3])]

    def find(name, mesh, loc, wloc):
        """-> (how, [(component, label)]): by actor name, then mesh + attach-chain position, then mesh + recorded location"""
        mine = named.get(name) or []
        hit = [x for x in mine if x[1] == mesh or x[1].startswith(mesh)]
        how = "name"
        if not hit and mine:
            hit = mine[:1]; how = "name,mesh_changed"
        if hit:
            l = hit[0][2]; first = [(x[0], x[3]) for x in hit]
            return how, first + [h for h in at(name, mesh, (l.x, l.y, l.z)) if h not in first]       # + stacked copies there
        far = sum(abs(wloc[i] - loc[i]) for i in range(3)) >= 3.0
        hits = at(name, mesh, wloc) if far else []
        if hits: return "parent", hits
        hits = at(name, mesh, loc)
        return ("pos" if hits else ("no_comp" if name in named else "no_actor")), hits

    def slot_state(comp, i, exp):
        """-> (class, current path, rule)"""
        try: ov = list(comp.get_editor_property("override_materials"))
        except Exception: ov = []
        try: nslot = comp.get_num_materials()
        except Exception: nslot = 999
        cur = ov[i] if i < len(ov) else None
        if cur is None:
            return ("no_slot" if i >= nslot else "none"), "", ""
        curp = cur.get_path_name().split(".")[0]; cb = base(curp); eb = base(exp)
        if curp.lower() == exp.lower() or cb == eb or cb.startswith(eb): return "ok", curp, ""
        if cb == "m_" + re.sub(r"[^a-z0-9_]", "_", eb) + "_rebuilt": return "by", curp, "verify_visible:rebuilt"
        if curp.lower() in GLASS:
            return ("by", curp, "fix_liquid_material:glass") if any(k in eb for k in GLASSY) else ("glassed", curp, "")
        if cb in ("m_chocolatepool", "m_chocolateflow"): return "by", curp, "fix_liquid_material:liquid"
        if curp.lower() == TAN and not in_tree(exp): return "by", curp, "verify_visible:tan"
        return "unknown", curp, ""

    cnt = {"ok": 0, "dropped": 0, "unknown": 0, "unrecovered": 0, "no_actor": 0, "no_slot": 0, "no_comp": 0, "instanced": 0, "bp_component": 0,
           "moved": 0, "mesh_changed": 0}
    by = {}; drop = {}; drop_eg = {}; unk = {}; how_n = {}; lost = []; moved = []
    for name, mesh, loc, slots, wloc, parent, kind in want:
        how, hits = find(name, mesh, loc, wloc)
        if not hits:
            how = kind or how
            cnt[how] += len(slots); lost.append("  %s %s mesh=%s slots=%d%s" % (how, name, mesh, len(slots), (" parent=" + parent) if parent else "")); continue
        if "mesh_changed" in how: cnt["mesh_changed"] += len(slots)
        how = how.split(",")[0]; how_n[how] = how_n.get(how, 0) + len(slots)
        l = hits[0][0].get_world_location()
        if abs(l.x - wloc[0]) + abs(l.y - wloc[1]) + abs(l.z - wloc[2]) >= 3.0:
            cnt["moved"] += len(slots)
            moved.append("  moved %s mesh=%s is (%.0f, %.0f, %.0f), source chain (%.0f, %.0f, %.0f)%s" % (name, mesh, l.x, l.y, l.z, wloc[0], wloc[1], wloc[2], (" parent=" + parent) if parent else ""))
        for i, exp in slots.items():
            states = [slot_state(c, i, exp) + (lab,) for c, lab in hits]
            if any(st[0] == "ok" for st in states):
                cnt["ok"] += 1; continue
            st, curp, rule, lab = states[0]
            if st == "by":
                by[rule] = by.get(rule, 0) + 1
            elif st in ("none", "glassed") and in_tree(exp):
                cnt["dropped"] += 1; drop[exp] = drop.get(exp, 0) + 1; drop_eg.setdefault(exp, lab + (", now " + base(curp) if curp else ""))
            elif st in ("none", "glassed"):
                cnt["unrecovered"] += 1
            elif st == "no_slot":
                cnt["no_slot"] += 1
            else:
                cnt["unknown"] += 1; k = "%s -> %s" % (exp, curp); unk[k] = unk.get(k, 0) + 1
    is_maps = lambda p: bool(re.match(r"/Game/[Mm]aps/", p))
    dmaps = sum(v for k, v in drop.items() if is_maps(k))
    for k in sorted(drop, key=lambda x: -drop[x]):
        n = k.rsplit("/", 1)[-1]
        copy = ue._disk_file(MATFIX + "/" + n) is not None
        m("  dropped %d x %s [%s%s] (e.g. %s)" % (drop[k], k, "maps" if is_maps(k) else "other", ", relocated copy on disk" if copy else (", no relocated copy on disk" if is_maps(k) else ""), drop_eg[k]))
    for k in sorted(unk, key=lambda x: -unk[x])[:30]:
        m("  unknown %d x %s" % (unk[k], k))
    for x in lost[:200] + moved[:80]: m(x)
    hows = ",".join("%s:%d" % (k, how_n[k]) for k in ("name", "parent", "pos") if k in how_n) or "-"
    names = " ".join("%s(x%d)" % (k.rsplit("/", 1)[-1], drop[k]) for k in sorted(drop, key=lambda x: -drop[x])[:12])
    bys = ",".join("%s:%d" % (k, by[k]) for k in sorted(by)) or "-"
    bad = cnt["dropped"] + cnt["unknown"]
    m("OVERRIDE-CHECK %s dropped=%d (%d materials, maps=%d) unknown=%d ok=%d replaced_by=%s unrecovered=%d no_actor=%d no_slot=%d no_comp=%d instanced=%d bp_component=%d moved=%d mesh_changed=%d match=%s%s" % (
        "FAIL" if (AS_FAIL and bad) else ("INFO" if bad else "OK"), cnt["dropped"], len(drop), dmaps, cnt["unknown"], cnt["ok"], bys,
        cnt["unrecovered"], cnt["no_actor"], cnt["no_slot"], cnt["no_comp"], cnt["instanced"], cnt["bp_component"], cnt["moved"], cnt["mesh_changed"], hows,
        (" : " + names) if names else ""))
    return [short, nslots, cnt["ok"], cnt["dropped"], dmaps, cnt["dropped"] - dmaps, sum(by.values()), bys, cnt["unknown"], cnt["unrecovered"], cnt["no_actor"], cnt["no_slot"], names,
            cnt["no_comp"], cnt["instanced"], cnt["bp_component"], cnt["moved"], cnt["mesh_changed"], hows]

maps = [x for x in os.environ.get("MAPPORT_OVERRIDE_MAPS", "").replace(" ", ",").split(",") if x]
if not maps:
    check(os.environ["MAPPORT_OUTPKG"], os.environ["MAPPORT_JSON"])
else:
    for mp in maps:
        if OUTDIR:
            _sinks[:] = [SF, os.path.join(OUTDIR, mp + ".txt")]; open(_sinks[1], "w").close()
        try:
            row = check("/Game/RecoveredMaps/" + mp, os.path.join(WORK, mp + "-actors.json"))
            if OUTDIR:
                with open(os.path.join(OUTDIR, "override_check.tsv"), "a") as fh: fh.write("\t".join(str(x) for x in row) + "\n")
        except Exception as ex:
            m("OVERRIDE-CHECK ERROR %s %r" % (mp, ex))
        try: unreal.SystemLibrary.collect_garbage()
        except Exception: pass
    _sinks[:] = [SF]
m("done")
