# read-only: list the light components of a map with intensity, units, falloff, mobility
import unreal, os, sys, collections
sys.path.insert(0, os.environ.get("MAPPORT_WORK", "")); import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; PKG = os.environ["MAPPORT_OUTPKG"]; out = []
try:
    w = ue.load_map(PKG); agg = collections.Counter()
    for a in ue.actors().get_all_level_actors():
        for c in a.get_components_by_class(unreal.LightComponentBase):
            d = {"cls": c.get_class().get_name(), "actor": a.get_actor_label(), "int": c.get_editor_property("intensity"), "mob": str(c.mobility).split(".")[-1].split(":")[0],
                 "color": str(c.get_editor_property("light_color")) [-40:], "cast": c.get_editor_property("cast_shadows"), "vis": c.is_visible(), "affects_world": c.get_editor_property("affects_world") if hasattr(c, "affects_world") else None}
            for k in ("intensity_units", "use_inverse_squared_falloff", "light_falloff_exponent", "attenuation_radius", "indirect_lighting_intensity", "use_temperature", "temperature", "source_type", "real_time_capture"):
                try: d[k] = str(c.get_editor_property(k))[-45:]
                except Exception: pass
            agg[(d["cls"], d["mob"], d.get("intensity_units"), d.get("use_inverse_squared_falloff"))] += 1
            out.append(str(d))
    out.insert(0, "AGG %s" % dict(agg))
    ws = w.get_world_settings(); ls = ws.get_editor_property("lightmass_settings")
    out.insert(1, "LM bounces=%s sky_bounces=%s env=%s x%s diffuse_boost=%s force_no_precomputed=%s" % (ls.num_indirect_lighting_bounces, ls.num_sky_lighting_bounces, ls.environment_color, ls.environment_intensity, ls.diffuse_boost, ws.get_editor_property("force_no_precomputed_lighting")))
    out.append("done")
except Exception as ex:
    out.append("FAILED %r" % ex)
open(SF, "w").write("\n".join(out) + "\n")
