# lists every lift of a built level: label, position, scale, Lift Destination, Lift Time, Top Preview offset (read only)
import os, sys, unreal
sys.path.insert(0, os.environ.get('MAPPORT_SCRIPTS', '.'))
import ue_compat as ue
PKG = __import__("os").environ["MAPPORT_OUTPKG"]
w = ue.load_map(PKG)
SF = os.environ.get("MAPPORT_STATUS", "/tmp/lifts.st")
def m(s):
    with open(SF, "a") as f:
        f.write("LIFTPROBE " + str(s) + "\n")
acts = list(ue.actors().get_all_level_actors())
m('actors=%d world=%s' % (len(acts), w))
for a in acts:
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
    comps = []
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        try:
            sm = c.get_editor_property("static_mesh")
            comps.append("%s mesh=%s coll=%s prof=%s rel=%s vis=%s" % (c.get_name(), sm.get_name() if sm else None, c.get_collision_enabled().name, c.get_collision_profile_name(), c.get_editor_property("relative_location"), c.get_editor_property("visible")))
        except Exception as ex:
            comps.append("%s ?%s" % (c.get_name(), str(ex)[:40]))
    l = a.get_actor_location(); s = a.get_actor_scale3d()
    m("%s %s loc=(%.0f,%.0f,%.0f) scale=(%.2f,%.2f,%.2f) dest=%s time=%s top=%s comps=%s" % (cn, a.get_actor_label(), l.x, l.y, l.z, s.x, s.y, s.z, g("Lift Destination"), g("Lift Time"), tp, comps))
