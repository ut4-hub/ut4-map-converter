"""volume_record.py -- <Map>-volumes.json: every Volume actor of the saved level with class, label, bounds centre and the gameplay properties of
volume_props.PROPS (what volume_credit.py compares with the author's).  Editor script, read-only (nothing saved).  env: MAPPORT_OUTPKG, MAPPORT_WORK, MAPPORT_STATUS."""
import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import volume_props as vp
PKG = os.environ.get("MAPPORT_OUTPKG", ""); MAP = PKG.rsplit("/", 1)[-1]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/volume_record.txt"); open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n")
    unreal.log("VOLREC2: " + str(s))
def plain(v):
    try:
        if isinstance(v, (bool, int, float, str)): return v
        if hasattr(v, "x") and hasattr(v, "z"): return {"X": v.x, "Y": v.y, "Z": v.z}
        return str(v)
    except Exception: return None
try:
    ue.load_map(PKG); out = []
    for a in ue.actors().get_all_level_actors():
        try:
            if not isinstance(a, unreal.Volume): continue
            cn = a.get_class().get_name(); o, e = a.get_actor_bounds(False)
            props = {}
            for k in vp.PROPS.get(cn, []):
                for pn in vp.py_names(k):
                    try: props[k] = plain(a.get_editor_property(pn)); break
                    except Exception: pass
            out.append({"label": a.get_actor_label(), "name": a.get_name(), "class": cn, "centre": [o.x, o.y, o.z], "extent": [e.x, e.y, e.z], "props": props})
        except Exception as ex: m("skip %r" % (ex,))
    wd = os.environ.get("MAPPORT_WORK", os.path.dirname(SF))
    json.dump({"map": MAP, "volumes": out}, open(os.path.join(wd, MAP + "-volumes.json"), "w"))
    m("VOLUME-RECORD OK volumes=%d" % len(out))
except Exception as ex:
    m("VOLUME-RECORD FAIL %r" % (ex,))
m("done")
