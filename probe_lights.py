import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/probe_lights.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n")
world = ue.load_map("/Game/RecoveredMaps/FR-Morbias")
for a in ue.actors().get_all_level_actors():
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
