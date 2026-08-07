import unreal, os
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/probe_lights.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n")
world = unreal.EditorLoadingAndSavingUtils.load_map("/Game/RecoveredMaps/FR-Morbias")
for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors():
    cn = a.get_class().get_name()
    if cn in ("DirectionalLight", "SkyLight"):
        c = a.get_editor_property("light_component")
        m("%s %s intensity=%s mobility=%s visible=%s hidden=%s affects_world=%s" % (
            cn, a.get_actor_label(), c.get_editor_property("intensity"),
            c.get_editor_property("mobility"), c.get_editor_property("visible"),
            a.get_editor_property("hidden"), c.get_editor_property("affects_world")))
        if cn == "SkyLight":
            m("  source_type=%s cubemap=%s" % (c.get_editor_property("source_type"), c.get_editor_property("cubemap")))
    if cn == "PostProcessVolume":
        st = a.get_editor_property("settings")
        m("PPV %s unbound=%s override_min=%s min=%s max=%s enabled=%s" % (
            a.get_actor_label(), a.get_editor_property("unbound"),
            st.get_editor_property("override_auto_exposure_min_brightness"),
            st.get_editor_property("auto_exposure_min_brightness"),
            st.get_editor_property("auto_exposure_max_brightness"),
            a.get_editor_property("enabled")))
m("done")
