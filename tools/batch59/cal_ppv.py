import unreal, os, sys
sys.path.insert(0, os.environ.get("MAPPORT_WORK", "")); import ue_compat as ue
SF = os.environ["MAPPORT_STATUS"]; PKG = os.environ["MAPPORT_OUTPKG"]; out = []
w = ue.load_map(PKG)
for a in ue.actors().get_all_level_actors():
    if a.get_class().get_name() != "PostProcessVolume": continue
    st = a.get_editor_property("settings")
    out.append("%s unbound=%s enabled=%s prio=%s min=%s(%s) max=%s(%s) bias=%s(%s) method=%s(%s)" % (a.get_actor_label(), a.get_editor_property("unbound"), a.get_editor_property("enabled"), a.get_editor_property("priority"),
        st.auto_exposure_min_brightness, st.override_auto_exposure_min_brightness, st.auto_exposure_max_brightness, st.override_auto_exposure_max_brightness, st.auto_exposure_bias, st.override_auto_exposure_bias, st.auto_exposure_method, st.override_auto_exposure_method))
open(SF, "w").write("\n".join(out) + "\ndone\n")
