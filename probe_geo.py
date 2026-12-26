import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_geo.txt"
open(SF,"w").close()
def m(s):
    with open(SF,"a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("PROBE: "+str(s))

def has(name): return hasattr(unreal, name)

m("=== class availability ===")
for n in ["StaticMesh","StaticMeshDescription","MeshDescription","MeshDescriptionBase",
          "ProceduralMeshComponent","DynamicMesh","DynamicMeshActor","GeneratedDynamicMeshActor",
          "Brush","BlockingVolume","Model","Volume","GeometryScript_MeshBasic",
          "GeometryScript_MeshPrimitiveFunctions","GeometryScriptDebug",
          "EditorLevelLibrary","StaticMeshEditorSubsystem","AssetToolsHelpers"]:
    m("%-40s %s" % (n, has(n)))

m("=== StaticMesh build methods ===")
try:
    meths=[x for x in dir(unreal.StaticMesh) if not x.startswith("_")]
    m("StaticMesh methods w/ description or build or mesh: " + ", ".join(x for x in meths if any(k in x.lower() for k in ["descr","build","commit","source","collision"])))
except Exception as e: m("StaticMesh dir err %r"%e)

m("=== try create empty StaticMesh asset via AssetTools ===")
try:
    at=unreal.AssetToolsHelpers.get_asset_tools()
    m("asset_tools ok")
    # try factory
    for fn in ["StaticMeshFactoryNew","StaticMeshFactory"]:
        m("has factory %s = %s"%(fn, has(fn)))
except Exception as e: m("assettools err %r"%e)

m("=== StaticMeshDescription construct ===")
try:
    d=unreal.StaticMeshDescription()
    m("StaticMeshDescription() constructed ok; methods: " + ", ".join(x for x in dir(d) if not x.startswith("_") and any(k in x.lower() for k in ["vertex","triangle","polygon","instance","create","set_"]))[:800])
except Exception as e: m("SMDesc construct err %r"%e)

m("=== GeometryScript append raw tris? ===")
if has("GeometryScript_MeshBasic"):
    gm=[x for x in dir(unreal.GeometryScript_MeshBasic) if not x.startswith("_")]
    m("GeometryScript_MeshBasic funcs: "+", ".join(gm)[:1200])

m("=== EditorLevelLibrary brush/csg funcs ===")
if has("EditorLevelLibrary"):
    el=[x for x in dir(unreal.EditorLevelLibrary) if not x.startswith("_") and any(k in x.lower() for k in ["brush","csg","bsp","build","geometry"])]
    m("ELL brush/csg: "+", ".join(el))

m("done")
