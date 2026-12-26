"""repair_standin_materials.py -- recreate map-local material instances that are stand-ins (editor leg; REPAIR_ONLY=materials).

A stand-in carries the author's name but not his content (default parent M_Rock_Sandstone, or the right parent without the parameters): FR-Avast
showed sandstone-terracotta where the author's M_Tut_Environment_Floor_Avast* are instances of M_Tut_Environment_Master with ColorBG/ColorDetail.
matstandin.py decides (name table of the saved asset against <mapsrc>/materials/<name>.json).  For every bad one:
  1. the file is first made link-count 1 (copy to a temp name in the same folder, os.replace: the other trees that hard-link the old file keep
     the old bytes, nothing is written in place, no running build changes under its feet),
  2. the instance is set to the author's parent (a map-local parent that is itself bad is rebuilt first) and gets every scalar, vector, texture and
     static-switch parameter of the JSON that the parent exposes; a texture that is not in the tree is reported and the parent's default stays,
  3. the asset is saved, the link count is read back (must be 1).
A material the JSON does not know, one that is ok, or one that is not a MaterialInstanceConstant is left alone.  Nothing is saved when nothing changed.
A plain-colour author Material (FR-Process WallSimpleGray: Constant3Vector colour, no texture) that we hold as an instance on the textured sandstone default is set to
our flat parent (M_RecoveredPBR) with the author's colour (Tint, as import_recovered make_flat) and roughness, and gets the MapportFlatColor tag.
Before a file is changed, its bytes go to MAPPORT_MATFIX_BACKUP/<path under Content> (default <MAPPORT_WORK>/matfix-backup), never to the shared tree.
env: MAPPORT_MAPSRC (the map's mapsrc dir), MAPPORT_CONTENT (content root), MAPPORT_STATUS.  MAPPORT_MATFIX_DRY=1: report only.
Status: MATSTANDIN-FIX <name>: ... | MATSTANDIN-FIX-CHECK OK|FAIL n of m, done."""
import os, sys, json, shutil
import unreal
_f = globals().get("__file__") or ""
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import matstandin as ms
import ue_compat as ue
SRC = os.environ["MAPPORT_MAPSRC"]
CONTENT = os.environ.get("MAPPORT_CONTENT") or os.path.join(unreal.Paths.project_dir(), "Content")
SF = os.environ.get("MAPPORT_STATUS", "/tmp/repair_standin_materials.txt")
DRY = os.environ.get("MAPPORT_MATFIX_DRY", "0") == "1"
open(SF, "w").close()
def exists(p):
    """does_asset_exist answers from the registry, which a commandlet has not filled for /Engine; ue.asset_exists only covers /Game (FR-Fallen-v13, second try): an engine asset is loaded"""
    return unreal.load_asset(p) is not None if str(p or "").startswith("/Engine/") else ue.asset_exists(p)
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("MATFIX: " + str(s))

EAL = unreal.EditorAssetLibrary
MEL = unreal.MaterialEditingLibrary
BACKUP = os.environ.get("MAPPORT_MATFIX_BACKUP") or os.path.join(os.environ.get("MAPPORT_WORK") or "/tmp", "matfix-backup")
PBR_PARENT = "/Game/RecoveredMaps/M_RecoveredPBR"
FLAT_TAG = "MapportFlatColor"
J = {}                                   # target -> json
for f in sorted(os.listdir(os.path.join(SRC, "materials"))) if os.path.isdir(os.path.join(SRC, "materials")) else []:
    try:
        j = json.load(open(os.path.join(SRC, "materials", f)))
    except Exception:
        continue
    if j.get("type") in ("MaterialInstanceConstant", "Material") and (j.get("target") or "").startswith("/Game/"):
        J[j["target"]] = j
bad = {t: (v, why) for (n, t, v, why, fp) in ms.scan(SRC, CONTENT) if v in ("standin", "incomplete", "missing")}
m("materials=%d bad=%d" % (len(J), len(bad)))

def backup(fp):
    """the old bytes of a file that is about to change, once, outside the content tree"""
    for ext in (".uasset", ".uexp", ".ubulk"):
        p = os.path.splitext(fp)[0] + ext
        if os.path.exists(p):
            rel = os.path.relpath(p, CONTENT); dst = os.path.join(BACKUP, rel)
            if not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copy2(p, dst); os.chmod(dst, os.stat(dst).st_mode | 0o200)

def fix_flat(target, j):
    """plain-colour author Material held as a sandstone instance -> flat instance with the author's colour and roughness"""
    import matcolor
    fl = matcolor.plain_constant(j, (j.get("properties") or {}).get("Properties") or {}, j.get("textureRefs") or [])
    fp = ms.asset_file(CONTENT, target)
    if fl is None or not exists(PBR_PARENT):
        m("MATSTANDIN-FIX %s: no flat parent / not a plain colour, left as it is" % target); failed.append(target); return False
    if DRY:
        m("MATSTANDIN-FIX %s: would become flat %s roughness %.2f" % (target, fl["hex"], fl["rough"])); return True
    mic = unreal.load_asset(target)
    if mic is None or not isinstance(mic, unreal.MaterialInstanceConstant):
        m("MATSTANDIN-FIX %s: not a material instance in the tree, left as it is" % target); failed.append(target); return False
    backup(fp); unlink_others(fp)
    MEL.set_material_instance_parent(mic, unreal.load_asset(PBR_PARENT))
    t = fl["tint"]
    MEL.set_material_instance_vector_parameter_value(mic, "Tint", unreal.LinearColor(t[0], t[1], t[2], 1.0))
    MEL.set_material_instance_scalar_parameter_value(mic, "Roughness", float(fl["rough"]))
    try: EAL.set_metadata_tag(mic, FLAT_TAG, ("author plain colour %s" % fl["hex"])[:120])
    except Exception as ex: m("  tag: %s" % str(ex)[:60])
    try: MEL.update_material_instance(mic)
    except Exception: pass
    EAL.save_loaded_asset(mic)
    nl = os.stat(fp).st_nlink if os.path.exists(fp) else -1
    v, why = (ms.flat_verdict(j, open(fp, "rb").read()) or ("ok", []))
    m("MATSTANDIN-FIX %s: brightness assumed (%s is the dump's input default; the expression value is not in the dump)" % (target.rsplit("/", 1)[-1], fl["hex"]))
    m("MATSTANDIN-FIX %s: flat tint=(%.3f, %.3f, %.3f) roughness=%.2f links=%d content %s" % (target.rsplit("/", 1)[-1], t[0], t[1], t[2], fl["rough"], nl, v))
    if nl != 1 or v != "ok": failed.append(target)
    return True

def unlink_others(fp):
    """the file gets its own inode: the hard-linked twins in other trees stay as they are"""
    if not os.path.exists(fp) or os.stat(fp).st_nlink <= 1:
        return
    for ext in (".uasset", ".uexp", ".ubulk"):
        p = os.path.splitext(fp)[0] + ext
        if os.path.exists(p) and os.stat(p).st_nlink > 1:
            tmp = p + ".mapport-new"
            shutil.copy2(p, tmp); os.replace(tmp, p)

def names(fn, pa):
    try: return set(str(x).lower() for x in fn(pa))
    except Exception: return None

done, failed = set(), []
def fix(target):
    if target in done: return True
    done.add(target)
    j = J[target]; P = (j.get("properties") or {}).get("Properties") or {}
    if j.get("type") == "Material":
        return fix_flat(target, j)
    par = ms.norm(((P.get("Parent") or {}).get("ObjectPath")) or "")
    if par in bad and par != target:
        fix(par)                                                   # a map-local parent that is a stand-in itself is rebuilt first
    if not par or not exists(par):
        m("MATSTANDIN-FIX %s: parent %s is not in the tree, left as it is" % (target, par)); failed.append(target); return False
    pa = unreal.load_asset(par)
    fp = ms.asset_file(CONTENT, target)
    if DRY:
        m("MATSTANDIN-FIX %s: would be rebuilt on %s" % (target, par)); return True
    backup(fp); unlink_others(fp)
    mic = unreal.load_asset(target)
    if mic is None or not isinstance(mic, unreal.MaterialInstanceConstant):
        m("MATSTANDIN-FIX %s: not a material instance in the tree, left as it is" % target); failed.append(target); return False
    MEL.set_material_instance_parent(mic, pa)
    sn = names(MEL.get_scalar_parameter_names, pa); vn = names(MEL.get_vector_parameter_names, pa); tn = names(MEL.get_texture_parameter_names, pa)
    cnt = {"scalar": [0, 0], "vector": [0, 0], "texture": [0, 0], "switch": [0, 0]}; notes = []
    def pn(e): return str(e.get("ParameterName") or (e.get("ParameterInfo") or {}).get("Name") or "")
    for e in P.get("ScalarParameterValues") or []:
        n = pn(e); cnt["scalar"][1] += 1
        if n and (sn is None or n.lower() in sn):
            try: MEL.set_material_instance_scalar_parameter_value(mic, n, float(e.get("ParameterValue") or 0.0)); cnt["scalar"][0] += 1
            except Exception as ex: notes.append("scalar %s %s" % (n, str(ex)[:40]))
    for e in P.get("VectorParameterValues") or []:
        n = pn(e); c = e.get("ParameterValue") or {}; cnt["vector"][1] += 1
        if n and isinstance(c, dict) and (vn is None or n.lower() in vn):
            try: MEL.set_material_instance_vector_parameter_value(mic, n, unreal.LinearColor(float(c.get("R", 0)), float(c.get("G", 0)), float(c.get("B", 0)), float(c.get("A", 1)))); cnt["vector"][0] += 1
            except Exception as ex: notes.append("vector %s %s" % (n, str(ex)[:40]))
    for e in P.get("TextureParameterValues") or []:
        n = pn(e); v = e.get("ParameterValue"); cnt["texture"][1] += 1
        tp = ms.norm(v.get("ObjectPath") if isinstance(v, dict) else v)
        if not n or (tn is not None and n.lower() not in tn) or not tp: continue
        tex = unreal.load_asset(tp) if exists(tp) else None
        if tex is None:
            notes.append("texture %s=%s not in the tree (parent default kept)" % (n, tp)); continue
        try: MEL.set_material_instance_texture_parameter_value(mic, n, tex); cnt["texture"][0] += 1
        except Exception as ex: notes.append("texture %s %s" % (n, str(ex)[:40]))
    for e in ((P.get("StaticParameters") or {}).get("StaticSwitchParameters") or []):
        n = pn(e); cnt["switch"][1] += 1
        try: MEL.set_material_instance_static_switch_parameter_value(mic, n, bool(e.get("Value"))); cnt["switch"][0] += 1
        except Exception as ex: notes.append("switch %s %s" % (n, str(ex)[:40]))
    try: MEL.update_material_instance(mic)
    except Exception: pass
    EAL.save_loaded_asset(mic)
    nl = os.stat(fp).st_nlink if os.path.exists(fp) else -1
    m("MATSTANDIN-FIX %s: parent %s, %s links=%d%s" % (target.rsplit("/", 1)[-1], par.rsplit("/", 1)[-1],
      " ".join("%s=%d/%d" % (k, v[0], v[1]) for k, v in cnt.items() if v[1]), nl, ("; " + "; ".join(notes[:4])) if notes else ""))
    if nl != 1:
        failed.append(target)
    # content check of the saved asset: same rule as the build check (FAIL when the author's parent exposes a parameter that is not set, WARN for a generic parent)
    try:
        pf = ms.asset_file(CONTENT, par)
        pd = open(pf, "rb").read() if os.path.exists(pf) else None
        pg = os.path.exists(os.path.join(SRC, "materials", par.rsplit("/", 1)[-1] + ".json")) and pd is not None
        v, why = ms.verdict(j, open(fp, "rb").read(), pd, pg)
        m("MATSTANDIN-FIX %s: content %s%s" % (target.rsplit("/", 1)[-1], v, (" (" + "; ".join(why) + ")") if why else ""))
        if v != "ok" and target not in failed:
            failed.append(target)
    except Exception as ex:
        m("MATSTANDIN-FIX %s: content check failed %r" % (target, ex))
    return True

for t in sorted(bad):
    if t in J:
        try: fix(t)
        except Exception as ex:
            m("MATSTANDIN-FIX %s: failed %r" % (t, ex)); failed.append(t)
m("MATSTANDIN-FIX-CHECK %s %d of %d" % ("FAIL" if failed else "OK", len(failed), len(bad)))
m("done")
