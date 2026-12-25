# calibration: copy a stock map into a scratch package (load, save as), report its Lightmass settings
import unreal, os, sys
sys.path.insert(0, os.environ.get("MAPPORT_WORK", "")); import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; SRC = os.environ["MAPPORT_CAL_SRCPKG"]; PKG = os.environ["MAPPORT_OUTPKG"]; out = []
K = ("static_lighting_level_scale", "num_indirect_lighting_bounces", "num_sky_lighting_bounces", "indirect_lighting_quality", "indirect_lighting_smoothness",
     "environment_color", "environment_intensity", "emissive_boost", "diffuse_boost", "use_ambient_occlusion", "direct_illumination_occlusion_fraction",
     "indirect_illumination_occlusion_fraction", "occlusion_exponent", "fully_occluded_samples_fraction", "max_occlusion_distance", "compress_lightmaps")
try:
    w = ue.load_map(SRC); ws = w.get_world_settings(); ls = ws.get_editor_property("lightmass_settings")
    for k in K:
        try: out.append("lm %s=%s" % (k, ls.get_editor_property(k)))
        except Exception as ex: out.append("lm %s ERR %r" % (k, ex))
    out.append("force_no_precomputed=%s" % ws.get_editor_property("force_no_precomputed_lighting"))
    out.append("actors=%d" % len(ue.actors().get_all_level_actors()))
    if PKG != SRC:
        ok = ue.save_map(w, PKG); out.append("save=%s" % ok)
        if not ok: raise RuntimeError("save failed")
    out.append("done")
except Exception as ex:
    out.append("FAILED %r" % ex)
open(SF, "w").write("\n".join(out) + "\n")
