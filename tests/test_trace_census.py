#!/usr/bin/env python3
"""ue_compat.world_ready_for_traces: a ring mesh and a NoCollision actor do not make the collision scene look unbuilt."""
import os, sys, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "lib"))

class V:
    def __init__(s, x=0.0, y=0.0, z=0.0): s.x, s.y, s.z = x, y, z
class Comp:
    def __init__(s, on): s.on = on
    def get_collision_enabled(s): return "CollisionEnabled.QUERY_AND_PHYSICS" if s.on else "CollisionEnabled.NO_COLLISION"
class Cls:
    def get_name(s): return "StaticMeshActor"
class Actor:
    def __init__(s, x, ring=False, on=True): s.x, s.ring, s.on = x, ring, on
    def get_class(s): return Cls()
    def get_actor_bounds(s, only_colliding): return V(s.x, 0, 0), V(100, 100, 100)
    def get_actor_enable_collision(s): return True
    def get_editor_property(s, n): return Comp(s.on)

ACTORS = [Actor(0, ring=True), Actor(1000, on=False), Actor(2000, on=False)]
def trace(world, a, b, *rest):
    for act in ACTORS:
        dx, dy = a.x - act.x, a.y
        if act.on and abs(dx) <= 100 and abs(dy) <= 100 and (not act.ring or max(abs(dx), abs(dy)) >= 40): return True
    return None

u = types.ModuleType("unreal")
u.Vector = V; u.Rotator = V; u.Volume = type("Volume", (), {})
u.SystemLibrary = types.SimpleNamespace(line_trace_single=trace, sphere_overlap_actors=lambda *a: [])
u.TraceTypeQuery = types.SimpleNamespace(TRACE_TYPE_QUERY1=1)
u.ObjectTypeQuery = types.SimpleNamespace(OBJECT_TYPE_QUERY1=1, OBJECT_TYPE_QUERY2=2)
u.DrawDebugTrace = types.SimpleNamespace(NONE=0)
u.AutomationLibrary = types.SimpleNamespace(finish_loading_before_screenshot=lambda: None)
u.__getattr__ = lambda n: types.SimpleNamespace()
sys.modules["unreal"] = u
import ue_compat as ue
ue.actors = lambda: types.SimpleNamespace(get_all_level_actors=lambda: ACTORS)
assert ue.world_ready_for_traces(None) == (1, 1), ue.world_ready_for_traces(None)
print("trace census: ok")
