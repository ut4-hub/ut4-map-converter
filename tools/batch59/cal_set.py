# calibration: set WorldSettings Lightmass values from MAPPORT_CAL_SET="name=value,name=value" and save
import unreal, os, sys
sys.path.insert(0, os.environ.get("MAPPORT_WORK", "")); import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; PKG = os.environ["MAPPORT_OUTPKG"]; out = []
try:
    w = ue.load_map(PKG); ws = w.get_world_settings(); ls = ws.get_editor_property("lightmass_settings")
    for kv in os.environ["MAPPORT_CAL_SET"].split(","):
        k, v = kv.split("="); old = ls.get_editor_property(k)
        ls.set_editor_property(k, type(old)(float(v)) if isinstance(old, (int, float)) and not isinstance(old, bool) else (v == "True"))
        out.append("set %s: %s -> %s" % (k, old, ls.get_editor_property(k)))
    ws.set_editor_property("lightmass_settings", ls)
    ls2 = ws.get_editor_property("lightmass_settings")
    pass; out.append("now diffuse_boost=%s env_intensity=%s bounces=%s sky_bounces=%s" % (ls2.diffuse_boost, ls2.environment_intensity, ls2.num_indirect_lighting_bounces, ls2.num_sky_lighting_bounces))
    ok = ue.save_map(w, PKG); out.append("save=%s" % ok); out.append("done" if ok else "FAILED save")
except Exception as ex:
    out.append("FAILED %r" % ex)
open(SF, "w").write("\n".join(out) + "\n")
