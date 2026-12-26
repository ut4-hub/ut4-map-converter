import unreal
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
unreal.log("SMOKE: hello from python")
unreal.log("SMOKE: has EditorActorSubsystem=%s" % (ue.actors() is not None))
unreal.log("SMOKE: has LevelEditorSubsystem=%s" % (unreal.get_editor_subsystem(unreal.LevelEditorSubsystem) is not None))
unreal.log("SMOKE: end")
