"""override_check.py -- did the map keep the material overrides its source records?  (read-only leg)

A StaticMeshActor's OverrideMaterials in the dump are what the author put on that mesh.  Legs between the import and the
final map move those materials (stand-ins at the same path, MatFix copies of map-local assets, flagged usage copies,
glass/liquid rebinds) and can lose one without a line (FR-D-Day-v3: 52 overrides pointed at relocated copies that were
never saved, and the map passed "0 missing").  This leg loads the final map and compares, per source actor (matched by
mesh name + position) and per override slot, the recorded material NAME with the material now on that slot:

  ok          same asset name (the same path, a MatFix/usage copy, a stand-in at the path)
  dropped     the slot has NO override or None, although the recorded material (or a copy of it) is in the tree
  replaced    another material is on the slot (a deliberate rebind: reported by name, never a failure)
  unrecovered the recorded material is not in the tree at all (nothing to bind)
  no_actor    no component of that mesh at that position (actor not built / a component the converter does not make)
  no_slot     the override index is beyond the mesh's material slots in the tree
  (stock glass on a slot whose recorded material is not glass-like counts as dropped: the glass rebind saw the mesh's own
  glass material because the override was already gone)

Status lines:  OVERRIDE-CHECK INFO|FAIL dropped=N (K materials) ok=.. replaced=.. unrecovered=.. no_actor=.. : <names x count>
FAIL only with MAPPORT_OVERRIDE_CHECK_FAIL=1 and dropped > 0 (default: INFO, report only).
env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
"""
import unreal, os, re, json
import sys as _sys
_f = globals().get('__file__') or ''
for _p in (os.environ.get('MAPPORT_WORK', ''), os.path.dirname(os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

OUTPKG = os.environ["MAPPORT_OUTPKG"]; JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/override_check.txt")
AS_FAIL = os.environ.get("MAPPORT_OVERRIDE_CHECK_FAIL", "0") == "1"
MATFIX = "/Game/RecoveredMaps/MatFix"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("OVERRIDECHECK: " + str(s))

exports = json.load(open(JSON_IN, encoding="utf-8"))
by_actor_comp = {}
for c in exports:
    outer = c.get("Outer")
    if isinstance(outer, dict):
        mm = re.search(r"PersistentLevel\.([^.']+)'", outer.get("ObjectName", ""))
        if mm: by_actor_comp[(mm.group(1), c.get("Name", ""))] = c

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

def in_tree(p):
    """the recorded material, or a relocated copy of it, exists"""
    return ue.asset_exists(p) or ue.asset_exists(MATFIX + "/" + p.rsplit("/", 1)[-1]) or ue.asset_exists(MATFIX + "/" + OUTPKG.rsplit("/", 1)[-1] + "/" + p.rsplit("/", 1)[-1])

# expected: per source StaticMeshActor with overrides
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
m("source actors with overrides: %d (slots %d)" % (len(want), sum(len(w[3]) for w in want)))

world = ue.load_map(OUTPKG)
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
    """every component of that mesh at that position, nearest first; one whose actor carries the source name leads.
    (authors stack copies of a mesh at one spot with different materials, e.g. an invisible blocker over a visible piece:
    the slot is fine when ANY of them carries the recorded material)"""
    k = (round(loc[0] / 4.0), round(loc[1] / 4.0), round(loc[2] / 4.0)); out = []
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for c, mn, l, lab in have.get((k[0] + dx, k[1] + dy, k[2] + dz), []):
                    d = abs(l.x - loc[0]) + abs(l.y - loc[1]) + abs(l.z - loc[2])
                    # a rebuilt copy of a mesh keeps the name as a prefix (X_N, X_UV...)
                    if d < 3.0 and (mn == mesh or mn.startswith(mesh)):
                        out.append((0 if (name and name in lab) else 1, d, len(out), c, lab))
    return [(c, lab) for _a, _d, _i, c, lab in sorted(out, key=lambda x: x[:3])]

def slot_state(comp, i, exp):
    try: ov = list(comp.get_editor_property("override_materials"))
    except Exception: ov = []
    try: nslot = comp.get_num_materials()
    except Exception: nslot = 999
    cur = ov[i] if i < len(ov) else None
    curp = cur.get_path_name().split(".")[0] if cur is not None else ""
    if cur is not None and (base(curp) == base(exp) or base(curp).startswith(base(exp))): return "ok", curp
    if cur is not None and "glass" in base(curp) and not any(k in base(exp) for k in GLASSY): return "glassed", curp
    if cur is not None: return "replaced", curp
    if i >= nslot: return "no_slot", ""
    return "none", ""

GLASSY = ("glass", "window", "windshield", "transparent", "wr_glass")     # fix_liquid_material.GLASS_KW
cnt = {"ok": 0, "dropped": 0, "replaced": 0, "unrecovered": 0, "no_actor": 0, "no_slot": 0}
drop = {}; repl = {}; drop_actors = {}
for name, mesh, loc, slots in want:
    hits = find(name, mesh, loc)
    if not hits:
        cnt["no_actor"] += len(slots); continue
    for i, exp in slots.items():
        states = [slot_state(c, i, exp) + (lab,) for c, lab in hits]
        if any(st[0] == "ok" for st in states):
            cnt["ok"] += 1; continue
        st, curp, lab = states[0]
        # stock glass on a non-glass override: the glass rebind keys on the material it finds on the slot, so the override
        # was gone first and the mesh's own glass slot material came through -> the same defect, counted as dropped
        if st in ("none", "glassed") and in_tree(exp):
            cnt["dropped"] += 1; drop[exp] = drop.get(exp, 0) + 1; drop_actors.setdefault(exp, lab + (", now " + base(curp) if curp else ""))
        elif st == "none":
            cnt["unrecovered"] += 1
        elif st == "no_slot":
            cnt["no_slot"] += 1          # the mesh in the tree has fewer material slots than the source's override list
        else:
            cnt["replaced"] += 1; k = "%s -> %s" % (exp.rsplit("/", 1)[-1], curp); repl[k] = repl.get(k, 0) + 1
for k in sorted(repl, key=lambda x: -repl[x])[:40]:
    m("  replaced %d x %s" % (repl[k], k))
for k in sorted(drop, key=lambda x: -drop[x]):
    m("  dropped %d x %s (e.g. %s)" % (drop[k], k, drop_actors[k]))
names = " ".join("%s(x%d)" % (k.rsplit("/", 1)[-1], drop[k]) for k in sorted(drop, key=lambda x: -drop[x])[:12])
m("OVERRIDE-CHECK %s dropped=%d (%d materials) ok=%d replaced=%d unrecovered=%d no_actor=%d no_slot=%d%s" % (
    "FAIL" if (AS_FAIL and cnt["dropped"]) else ("INFO" if cnt["dropped"] else "OK"), cnt["dropped"], len(drop), cnt["ok"], cnt["replaced"],
    cnt["unrecovered"], cnt["no_actor"], cnt["no_slot"], (" : " + names) if names else ""))
m("done")
