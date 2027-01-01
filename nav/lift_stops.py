"""lift_stops.py - a floor for the nav build at every stop of every lift, removed before the save.

UT makes a lift link only where there is a navmesh polygon on the lift at that stop (AUTLiftExit::AddLiftPathsShared).  The lift
gives the nav build geometry for one stop through its own export, and in this engine that does not arrive: stops away from the
resting place have no polygon, so exits that ride there get no link (FR-Lifted01 0 of 7, FR-Heist+ 3 of 7).  A thin hidden slab
under the platform's top at each stop gives the build the polygon; the saved graph keeps it, the level does not keep the slab."""
THICK = 10.0


def slabs(location, stops, origin, extent):
    """[(centre, size)] for each stop, from the lift's colliding bounds (origin, extent) at its current location."""
    top = origin[2] + extent[2]
    out = []
    for s in stops:
        d = [s[i] - location[i] for i in range(3)]
        out.append(((origin[0] + d[0], origin[1] + d[1], top + d[2] - THICK / 2), (2 * extent[0], 2 * extent[1], THICK)))
    return out


def spawn(unreal, actors, log):
    made = []
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    cube = unreal.load_asset("/Engine/BasicShapes/Cube")
    for a in list(actors):
        if not isinstance(a, unreal.UTLift):
            continue
        stops = [(v.x, v.y, v.z) for v in a.call_method("GetStops")]
        o, e = a.get_actor_bounds(True)
        l = a.get_actor_location()
        for c, size in slabs((l.x, l.y, l.z), stops, (o.x, o.y, o.z), (e.x, e.y, e.z)):
            s = sub.spawn_actor_from_class(unreal.StaticMeshActor, unreal.Vector(*c), unreal.Rotator(0, 0, 0))
            s.set_actor_label("MAPPORT_LiftStopFloor")
            s.static_mesh_component.set_editor_property("static_mesh", cube)
            s.set_actor_scale3d(unreal.Vector(size[0] / 100.0, size[1] / 100.0, size[2] / 100.0))
            s.static_mesh_component.set_collision_profile_name("BlockAll")
            made.append(s)
        log("LIFT-STOP-FLOOR %s stops=%d top=%s" % (a.get_actor_label(), len(stops), [int(o.z + e.z + s[2] - l.z) for s in stops]))
    return made


def remove(unreal, made, log):
    sub = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    n = sum(1 for s in made if sub.destroy_actor(s))
    log("LIFT-STOP-FLOOR removed %d of %d" % (n, len(made)))
    return n
