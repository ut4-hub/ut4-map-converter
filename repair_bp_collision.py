"""repair_bp_collision.py -- restore AUTHORED per-component collision on
Blueprint actors after a force_collision run BlockAll'ed them (the round-three
FR-ChocolateFactory regression: door lock sheets / progress circles / spawn
shields turned into pawn-blocking walls).

For each non-StaticMeshActor actor class present in the map, spawn ONE pristine
instance far below the world, snapshot its StaticMeshComponents' authored
collision (enabled + object type + per-channel responses), destroy it, and copy
that state onto every placed instance's components (matched by component name).
Idempotent: only writes when the current state differs.

env: MAPPORT_OUTPKG, MAPPORT_STATUS
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/repair_bp_collision.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("BPCOLLREPAIR: " + str(s))

CHANNELS = []
for i in range(18):
    try:
        CHANNELS.append(unreal.CollisionChannel.cast(i))
    except Exception:
        break

def snap(c):
    return (c.get_collision_enabled(), c.get_collision_object_type(),
            tuple(c.get_collision_response_to_channel(ch) for ch in CHANNELS))

def apply(c, s):
    en, ot, resps = s
    changed = False
    if c.get_collision_enabled() != en:
        c.set_collision_enabled(en); changed = True
    if c.get_collision_object_type() != ot:
        c.set_collision_object_type(ot); changed = True
    for ch, r in zip(CHANNELS, resps):
        if c.get_collision_response_to_channel(ch) != r:
            c.set_collision_response_to_channel(ch, r); changed = True
    return changed

world = ue.load_map(PKG)
eas = ue.actors()
actors = list(eas.get_all_level_actors())

templates = {}   # class name -> {comp name: snapshot}
skipped = set()
repaired = 0
touched_actors = 0
for a in actors:
    cls = a.get_class()
    cn = cls.get_name()
    if cn == "StaticMeshActor" or not cn.endswith("_C"):
        continue
    try:
        comps = list(a.get_components_by_class(unreal.StaticMeshComponent))
    except Exception:
        continue
    if not comps:
        continue
    if cn not in templates and cn not in skipped:
        fresh = None
        try:
            fresh = eas.spawn_actor_from_class(cls, unreal.Vector(0, 0, -200000))
        except Exception as ex:
            m("skip class %s (spawn failed %r)" % (cn, ex))
        if fresh is None:
            skipped.add(cn)
        else:
            templates[cn] = {c.get_name(): snap(c)
                             for c in fresh.get_components_by_class(unreal.StaticMeshComponent)}
            eas.destroy_actor(fresh)
    tpl = templates.get(cn)
    if not tpl:
        continue
    n = 0
    for c in comps:
        s = tpl.get(c.get_name())
        if s is None:
            continue
        if apply(c, s):
            n += 1
    if n:
        touched_actors += 1
        repaired += n
        m("repaired %s (%s): %d component(s) restored to authored collision"
          % (a.get_actor_label(), cn, n))

m("classes templated=%d skipped=%d; actors repaired=%d components=%d"
  % (len(templates), len(skipped), touched_actors, repaired))
if repaired:
    ok = ue.save_map(world, PKG)
    m("map saved=%s" % ok)
m("done")
