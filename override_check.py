"""override_check.py -- did the map keep the material overrides its source records?  (read-only leg)

A StaticMeshActor's OverrideMaterials in the dump are what the author put on that mesh.  Legs between the import and the
final map move those materials (stand-ins at the same path, MatFix copies of map-local assets, flagged usage copies,
glass/liquid rebinds) and can lose one without a line (FR-D-Day-v3: 26 overrides pointed at relocated copies that were
never saved, and the map passed "0 missing").  This leg loads the final map and compares, per source actor (matched by
mesh name + position; stacked copies of a mesh count when ANY of them carries the material) and per override slot, the
recorded material with the material now on that slot.  Every slot lands in exactly one class:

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
  no_actor     no component of that mesh at that position (not built / attached / made by a Blueprint)
  no_slot      the override index is beyond the mesh's material slots in the tree

Status line per map:
  OVERRIDE-CHECK OK|INFO|FAIL dropped=N (K materials, maps=M) unknown=U ok=.. replaced_by=<leg>:N,.. unrecovered=.. no_actor=.. no_slot=.. : <names x count>
FAIL only with MAPPORT_OVERRIDE_CHECK_FAIL=1 and dropped+unknown > 0 (default INFO: report only).
env: MAPPORT_OUTPKG + MAPPORT_JSON (one map), or MAPPORT_OVERRIDE_MAPS="A,B,.." (each /Game/RecoveredMaps/<Map> with
     $MAPPORT_WORK/<Map>-actors.json; per-map status in MAPPORT_OVERRIDE_OUT/<Map>.txt, rows appended to
     MAPPORT_OVERRIDE_OUT/override_check.tsv); MAPPORT_STATUS
"""
import unreal, os, re, json
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.environ.get('MAPPORT_WORK', ''), os.path.dirname(os.path.abspath(_f)) if _f else ''):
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
        want.append((e.get("Name", ""), base(game(p["StaticMesh"].get("ObjectPath", ""))), (float(v.get("X", 0)), float(v.get("Y", 0)), float(v.get("Z", 0))), slots))
    nslots = sum(len(w[3]) for w in want)
    m("%s: source actors with overrides: %d (slots %d)" % (short, len(want), nslots))

    ue.load_map(outpkg)
    have = {}
    for a in ue.actors().get_all_level_actors():
        try:
            for c in a.get_components_by_class(unreal.StaticMeshComponent):
                sm = c.get_editor_property("static_mesh")
                if sm is None: continue
                l = c.get_world_location()
                have.setdefault((round(l.x / 4.0), round(l.y / 4.0), round(l.z / 4.0)), []).append((c, base(sm.get_path_name().split(".")[0]), l, a.get_actor_label()))
        except Exception:
            pass

    def find(name, mesh, loc):
        k = (round(loc[0] / 4.0), round(loc[1] / 4.0), round(loc[2] / 4.0)); out = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for c, mn, l, lab in have.get((k[0] + dx, k[1] + dy, k[2] + dz), []):
                        d = abs(l.x - loc[0]) + abs(l.y - loc[1]) + abs(l.z - loc[2])
                        if d < 3.0 and (mn == mesh or mn.startswith(mesh)):      # a rebuilt copy of a mesh keeps the name as a prefix
                            out.append((0 if (name and name in lab) else 1, d, len(out), c, lab))
        return [(c, lab) for _a, _d, _i, c, lab in sorted(out, key=lambda x: x[:3])]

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

    cnt = {"ok": 0, "dropped": 0, "unknown": 0, "unrecovered": 0, "no_actor": 0, "no_slot": 0}
    by = {}; drop = {}; drop_eg = {}; unk = {}
    for name, mesh, loc, slots in want:
        hits = find(name, mesh, loc)
        if not hits:
            cnt["no_actor"] += len(slots); continue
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
    names = " ".join("%s(x%d)" % (k.rsplit("/", 1)[-1], drop[k]) for k in sorted(drop, key=lambda x: -drop[x])[:12])
    bys = ",".join("%s:%d" % (k, by[k]) for k in sorted(by)) or "-"
    bad = cnt["dropped"] + cnt["unknown"]
    m("OVERRIDE-CHECK %s dropped=%d (%d materials, maps=%d) unknown=%d ok=%d replaced_by=%s unrecovered=%d no_actor=%d no_slot=%d%s" % (
        "FAIL" if (AS_FAIL and bad) else ("INFO" if bad else "OK"), cnt["dropped"], len(drop), dmaps, cnt["unknown"], cnt["ok"], bys,
        cnt["unrecovered"], cnt["no_actor"], cnt["no_slot"], (" : " + names) if names else ""))
    return [short, nslots, cnt["ok"], cnt["dropped"], dmaps, cnt["dropped"] - dmaps, sum(by.values()), bys, cnt["unknown"], cnt["unrecovered"], cnt["no_actor"], cnt["no_slot"], names]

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
