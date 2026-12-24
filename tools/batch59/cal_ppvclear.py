# clear the exposure overrides of the converter-made PPV (PPV_Restored) so the project default applies, as in a 4.15 map without a PPV
import unreal, os, sys
sys.path.insert(0, os.environ.get("MAPPORT_WORK", "")); import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; PKG = os.environ["MAPPORT_OUTPKG"]; out = []
w = ue.load_map(PKG); n = 0
for a in ue.actors().get_all_level_actors():
    if a.get_class().get_name() != "PostProcessVolume" or a.get_actor_label() != "PPV_Restored": continue
    st = a.get_editor_property("settings")
    for k in ("override_auto_exposure_min_brightness", "override_auto_exposure_max_brightness", "override_auto_exposure_bias", "override_auto_exposure_method"):
        st.set_editor_property(k, False)
    a.set_editor_property("settings", st); n += 1
    st = a.get_editor_property("settings"); out.append("cleared %s -> %s %s %s" % (a.get_actor_label(), st.override_auto_exposure_min_brightness, st.override_auto_exposure_max_brightness, st.override_auto_exposure_bias))
out.append("save=%s" % ue.save_map(w, PKG)); out.append("done n=%d" % n)
open(SF, "w").write("\n".join(out) + "\n")
