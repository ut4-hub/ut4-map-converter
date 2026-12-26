# lists every lift of a built level: label, position, scale, Lift Destination, Lift Time, Top Preview offset (read only)
import os, sys, unreal
sys.path.insert(0, os.environ.get('MAPPORT_SCRIPTS', '.'))
import ue_compat as ue
PKG = __import__("os").environ["MAPPORT_OUTPKG"]
ue.load_map(PKG)
def m(s):
    unreal.log("LIFTPROBE " + s)
for a in ue.actors().get_all_level_actors():
    cn = a.get_class().get_name()
    if "Lift" not in cn:
        continue
    def g(n):
        try: return a.get_editor_property(n)
        except Exception: return "?"
    tp = None
    for c in a.get_components_by_class(unreal.SceneComponent):
        if c.get_name().startswith("Top"):
            tp = c.get_editor_property("relative_location")
    l = a.get_actor_location(); s = a.get_actor_scale3d()
    m("%s %s loc=(%.0f,%.0f,%.0f) scale=(%.2f,%.2f,%.2f) dest=%s time=%s top=%s" % (cn, a.get_actor_label(), l.x, l.y, l.z, s.x, s.y, s.z, g("Lift Destination"), g("Lift Time"), tp))
