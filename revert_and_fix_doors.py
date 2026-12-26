import unreal, os, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/revert_and_fix_doors.txt"; open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("RFD: "+str(s))
PKG="/Game/RecoveredMaps/FR-Horus_WIP03"
world=ue.load_map(PKG)
eas=ue.actors()
# ---- revert the 63 broad overrides (log-driven) ----
pairs=[]
for L in open((__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/door_panel_collfix.txt"):
    mm=re.match(r"OVERRIDE (\S+)\.(\S+) (\S+) -> (\S+) ",L)
    if mm: pairs.append((mm.group(1),mm.group(2),mm.group(3)))
by_actor={}
for lbl,comp,orig in pairs: by_actor.setdefault(lbl,[]).append((comp,orig))
reverted=0
for a in eas.get_all_level_actors():
    lbl=a.get_actor_label()
    if lbl not in by_actor: continue
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        for comp,orig in by_actor[lbl]:
            if c.get_name()==comp:
                c.set_editor_property("static_mesh",unreal.load_asset(orig))
                reverted+=1
m("reverted=%d of %d"%(reverted,len(pairs)))
# ---- targeted DOOR PANEL fix (base-pak truth: SM_SecurityDoor is prim-less) --
src="/Game/RestrictedAssets/Proto/Overlord/SM_SecurityDoor"
dst="/Game/RecoveredMaps/CollFix/SM_SecurityDoor"
if not ue.assets.does_asset_exist(dst):
    cl=ue.assets.duplicate_asset(src,dst)
    bs=cl.get_editor_property("body_setup")
    if bs is None:
        cl.set_editor_property("body_setup",unreal.BodySetup()); bs=cl.get_editor_property("body_setup")
    bs.set_editor_property("collision_trace_flag",unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
    ue.assets.save_asset(dst)
    m("clone created %s"%dst)
clone=unreal.load_asset(dst)
fixed=0
for a in eas.get_all_level_actors():
    if "TeamDoor" not in a.get_class().get_name(): continue
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        if c.get_name()=="SM_Door":
            c.set_editor_property("static_mesh",clone)
            fixed+=1
            m("DOOR PANEL %s.SM_Door -> %s"%(a.get_actor_label(),dst))
m("door panels fixed=%d"%fixed)
ok=ue.save_map(world,PKG)
m("save_map=%s"%ok); m("done")
