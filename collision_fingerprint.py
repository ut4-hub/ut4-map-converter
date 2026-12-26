"""collision_fingerprint.py - a fingerprint of everything in a level that decides where a pawn can stand (the collision check's freshness).

The collision check (collision_qa.py) and the gates (gates/blitz_gates_editor.py) write the SAME value for the level they loaded; the gate
aggregator (gates/blitz_gates.py) judges a stored collision result only when its value equals the gates' one: a result of an older state of
the level is NOT-JUDGED (FR-Process / FR-RiverCity 2026-12-26: NODE-FAILs from collision files older than the level; the six connections and two
starts were gone in a fresh check).  A strict checksum of the level files would refuse every build (lights and nav save the level after the
check), so the value covers only what moves a pawn:

  mesh    every static mesh actor: label, class, mesh path, transform (1 uu / 0.1 degree), collision enabled, profile
  meshdef every static mesh used: path, collision trace flag, simple shape count, allow_cpu_access, triangle count of LOD 0 and the number of
          faces that carry collision (the triangles of a complex-as-simple mesh, else 0): a CollFix copy rewritten in the same file changes it
  volume  every volume with pawn collision (blocking, kill, pain, water, ...): class, label, world bounds
  door    every door actor: label, class, transform (a moved door)

Lights, navigation, baked data, materials are not in it.  fingerprint(records) is pure; collect(unreal, actors) builds the records in the editor."""
import hashlib, json


def _r(v, q=1.0):
    return round(float(v) / q) * q


def _line(rec):
    k = rec.get("kind")
    if k == "mesh":
        return "mesh|%s|%s|%s|%s|%s|%s" % (rec["label"], rec["cls"], rec["mesh"], ",".join("%.1f" % _r(v) for v in rec["loc"]),
                                           ",".join("%.1f" % _r(v, 0.1) for v in rec["rot"]) + "/" + ",".join("%.2f" % _r(v, 0.01) for v in rec["scale"]), "%s:%s" % (rec["coll"], rec["profile"]))
    if k == "meshdef":
        return "meshdef|%s|%s|%s|%s|%s|%s" % (rec["mesh"], rec["flag"], rec["simple"], rec["cpu"], rec["tris"], rec["coll_faces"])
    if k == "volume":
        return "volume|%s|%s|%s|%s" % (rec["cls"], rec["label"], ",".join("%.1f" % _r(v) for v in rec["lo"]), ",".join("%.1f" % _r(v) for v in rec["hi"]))
    if k == "door":
        return "door|%s|%s|%s|%s" % (rec["label"], rec["cls"], ",".join("%.1f" % _r(v) for v in rec["loc"]), ",".join("%.1f" % _r(v, 0.1) for v in rec["rot"]))
    return None                                                   # any other kind (light, nav, ...) is not collision


def fingerprint(records):
    lines = sorted(l for l in (_line(r) for r in records) if l)
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def collect(unreal, actors):
    """Records of the loaded level (editor).  Anything that cannot be read is left out of the record, not guessed."""
    recs, seen = [], {}
    for a in actors:
        try:
            cls = a.get_class().get_name(); label = a.get_actor_label()
            if isinstance(a, unreal.StaticMeshActor):
                c = a.static_mesh_component; sm = c.static_mesh
                t = a.get_actor_transform(); loc = t.translation; rot = a.get_actor_rotation(); sc = t.scale3d
                recs.append({"kind": "mesh", "label": label, "cls": cls, "mesh": sm.get_path_name() if sm else "None", "loc": (loc.x, loc.y, loc.z),
                             "rot": (rot.pitch, rot.yaw, rot.roll), "scale": (sc.x, sc.y, sc.z), "coll": str(c.get_collision_enabled()), "profile": str(c.get_collision_profile_name())})
                if sm is not None and sm.get_path_name() not in seen:
                    seen[sm.get_path_name()] = 1
                    bs = sm.get_editor_property("body_setup"); flag = str(bs.get_editor_property("collision_trace_flag")) if bs else "?"
                    ag = bs.get_editor_property("agg_geom") if bs else None
                    simple = sum(len(ag.get_editor_property(n) or []) for n in ("box_elems", "sphere_elems", "sphyl_elems", "convex_elems")) if ag else 0
                    try: tris = sm.get_static_mesh_description(0).get_triangle_count()
                    except Exception: tris = -1
                    cas = "USE_COMPLEX_AS_SIMPLE" in flag
                    recs.append({"kind": "meshdef", "mesh": sm.get_path_name(), "flag": flag, "simple": simple, "cpu": bool(sm.get_editor_property("allow_cpu_access")),
                                 "tris": tris, "coll_faces": tris if (cas and simple == 0) else 0})
            elif isinstance(a, unreal.Volume):
                o, e = a.get_actor_bounds(False)
                recs.append({"kind": "volume", "cls": cls, "label": label, "lo": (o.x - e.x, o.y - e.y, o.z - e.z), "hi": (o.x + e.x, o.y + e.y, o.z + e.z)})
            elif "door" in cls.lower() or "door" in label.lower():
                t = a.get_actor_transform(); loc = t.translation; rot = a.get_actor_rotation()
                recs.append({"kind": "door", "label": label, "cls": cls, "loc": (loc.x, loc.y, loc.z), "rot": (rot.pitch, rot.yaw, rot.roll)})
        except Exception:
            pass
    return recs
