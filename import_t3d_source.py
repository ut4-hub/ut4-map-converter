"""import_t3d_source.py -- build an uncooked-origin map from its T3D source text.

mapsrc (origin=uncooked-source) -> dump_to_t3d.py -> THIS leg: a blank map,
the editor's level factory imports every actor (brushes with their polygons,
components, real property text), the BSP is rebuilt from the source brushes,
and the map is saved as /Game/RecoveredMaps/<Map>.  No per-class logic: the
T3D is the map.
env: MAPPORT_T3D_IN, MAPPORT_OUTPKG, MAPPORT_STATUS
"""
import unreal, os
import sys as _sys, os as _os
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''),):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
T3D = os.environ["MAPPORT_T3D_IN"]; PKG = os.environ["MAPPORT_OUTPKG"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/import_t3d_source.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("T3DSRC: " + str(s))
m("start %s -> %s (%s)" % (T3D, PKG, ue.banner()))
# native classes that moved module in this engine (e.g. Cascade in 5.9)
_txt = open(T3D, encoding="utf-8", newline="").read()
_txt, _moved = ue.fix_t3d_classes(_txt)
if _moved:
    T3D = T3D[:-4] + ".engine.t3d"
    open(T3D, "w", encoding="utf-8", newline="").write(_txt)
    m("class paths remapped for this engine: %s" % _moved)
world = ue.new_blank_map(False)
n0 = len(ue.actors().get_all_level_actors())
unreal.SystemLibrary.execute_console_command(world, "MAP IMPORTADD FILE=" + T3D)
# the import leaves the world cleaned-up: save + reload before touching it
ok = ue.save_map(world, PKG)
world = ue.load_map(PKG)
acts = ue.actors().get_all_level_actors()
m("imported actors %d -> %d (save=%s)" % (n0, len(acts), ok))
import collections
cc = collections.Counter(a.get_class().get_name() for a in acts)
m("classes: %s" % dict(cc.most_common(12)))
# world settings: the factory never imports them into an existing level
try:
    import json, re
    wsd = json.load(open(os.environ["MAPPORT_T3D_IN"] + ".worldsettings.json"))
    ws = world.get_world_settings()
    done = skipped = 0
    for k, v in (wsd.get("props") or {}).items():
        names = [k, re.sub(r"(?<!^)(?=[A-Z])", "_", k[1:] if re.match(r"^b[A-Z]", k) else k).lower()]
        ok_ = False
        for n in names:
            try:
                cur = ws.get_editor_property(n)
            except Exception:
                continue
            try:
                if isinstance(cur, bool) and isinstance(v, bool): nv = v
                elif isinstance(cur, (int, float)) and not isinstance(cur, bool) and isinstance(v, (int, float)): nv = type(cur)(v)
                elif isinstance(cur, unreal.StructBase) and isinstance(v, dict) and not ("ObjectPath" in v):
                    nv = cur; nv.import_text("(" + ",".join("%s=%s" % (a, b) for a, b in v.items() if isinstance(b, (int, float, bool))) + ")")
                elif isinstance(v, dict) and "ObjectPath" in v and ":PersistentLevel" not in v.get("ObjectName", ""):
                    inner = v["ObjectName"].split("'")[1] if "'" in v["ObjectName"] else ""
                    path = v["ObjectPath"] + ("." + inner if inner and not v["ObjectPath"].endswith("." + inner) else "")
                    nv = unreal.load_class(None, path) if inner.endswith("_C") or v["ObjectName"].startswith("Class") else unreal.load_object(None, path)
                    if nv is None: continue
                elif isinstance(cur, unreal.EnumBase) and isinstance(v, str):
                    want = v.split("::")[-1].replace("_", "").lower()
                    nv = next((getattr(type(cur), x) for x in dir(type(cur)) if x.replace("_", "").lower() == want and x[0].isupper()), None)
                    if nv is None: continue
                elif isinstance(cur, (str, unreal.Name)) and isinstance(v, str): nv = type(cur)(v)
                else: continue
                ws.set_editor_property(n, nv); ok_ = True; break
            except Exception:
                continue
        done += ok_; skipped += (not ok_)
    m("world settings: applied=%d not-applied=%d" % (done, skipped))
except Exception as ex:
    m("world settings err %r" % ex)
# source brushes -> BSP
unreal.SystemLibrary.execute_console_command(world, "MAP REBUILD ALLVISIBLE")
ok = ue.save_map(world, PKG)
m("bsp rebuilt, save=%s brushes=%d" % (ok, cc.get("Brush", 0)))
m("done")
