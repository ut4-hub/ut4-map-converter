"""mover_twin.py -- map-local Blueprint movers (a plate, a door, a ramp) a button or the level script activates, as stock BP_GenericTriggeredDoor twins.

The author's class: one mesh, a Timeline with ONE vector track (a straight move of the mesh along the actor's own axes: the end value of
each curve minus its start value), events Activate / Deactivate.  The stock BP_GenericTriggeredDoor slides its Door mesh along ITS OWN +Z by
door_end_height at door_open_speed (1 / seconds), and opens on the stock button's Activate (BPI_Interactive_BPs); rotating the actor so its +Z
points along the author's move, with the mesh turned back to the author's orientation, gives the author's travel.  Pure functions (the editor
part is in restore_bp_actors.py); no author data in this file.
"""
import math, re

EASE_OK = True


def _curve_axes(curve):
    """[(start, end, t_end, monotone)] for the 3 axes of a CurveVector export (a None / empty curve is 0)"""
    out = []
    for fc in (curve.get("FloatCurves") or [None, None, None])[:3]:
        keys = (fc or {}).get("Keys") or []
        if not keys:
            out.append((0.0, 0.0, 0.0, True)); continue
        vals = [float(k["Value"]) for k in keys]; ts = [float(k["Time"]) for k in keys]
        lo, hi = min(vals[0], vals[-1]), max(vals[0], vals[-1])
        out.append((vals[0], vals[-1], max(ts), all(lo - 1e-6 <= v <= hi + 1e-6 for v in vals)))
    return out


def mover_spec(exports):
    """-> (spec | None, why).  spec = {"travel": (x,y,z) in the actor's local frame, "duration": seconds, "mesh": object path of the first static mesh,
    "has_deactivate": bool}.  None + why when the class is not a plain straight mover (several tracks, a curve that overshoots, no mesh, no Activate)."""
    names = {str(e.get("Name", "")) for e in exports if isinstance(e, dict)}
    if "Activate" not in names:
        return None, "no Activate event"
    tls = [e for e in exports if e.get("Type") == "TimelineTemplate"]
    if len(tls) != 1:
        return None, "%d timelines" % len(tls)
    tracks = (tls[0].get("Properties") or {}).get("VectorTracks") or []
    if len(tracks) != 1 or (tls[0].get("Properties") or {}).get("FloatTracks") or (tls[0].get("Properties") or {}).get("EventTracks"):
        return None, "not exactly one vector track"
    cname = ((tracks[0].get("CurveVector") or {}).get("ObjectName") or "")
    m = re.match(r"^[^']*'[^:]*:(.+)'$", cname)
    curve = next((e for e in exports if e.get("Type") == "CurveVector" and e.get("Name") == (m.group(1) if m else None)), None)
    if curve is None:
        return None, "curve %s not in the dump" % cname[:60]
    ax = _curve_axes(curve)
    if not all(a[3] for a in ax):
        return None, "a curve overshoots its end value (not a straight move)"
    dur = max(a[2] for a in ax)
    if dur <= 0:
        return None, "zero duration"
    mesh = None
    for e in exports:
        if e.get("Type") == "StaticMeshComponent":
            sm = ((e.get("Properties") or {}).get("StaticMesh") or {})
            on = sm.get("ObjectName") or ""
            mm = re.match(r"^[^']*'([^']*)'$", on); pp = sm.get("ObjectPath") or ""
            if mm and pp.startswith("UnrealTournament/Content/"):
                mesh = "/Game/" + pp[len("UnrealTournament/Content/"):].rsplit(".", 1)[0] + "." + mm.group(1).split(".")[-1]; break
    if mesh is None:
        return None, "no static mesh in the class"
    return {"travel": tuple(a[1] - a[0] for a in ax), "duration": dur, "mesh": mesh, "has_deactivate": "Deactivate" in names}, ""


def rotate(v, rot):
    """v turned by an UE rotator (pitch, yaw, roll degrees) -- xform_chain's quaternion"""
    import xform_chain as xc
    return tuple(xc.qrot(xc.quat_of(rot), v))


def rotator_for_z(u):
    """(pitch, yaw, roll) of an actor whose +Z axis points along u"""
    n = math.sqrt(sum(c * c for c in u)) or 1.0
    ux, uy, uz = [c / n for c in u]
    p = math.degrees(math.acos(max(-1.0, min(1.0, uz))))
    y = 0.0 if math.sin(math.radians(p)) < 1e-6 else math.degrees(math.atan2(-uy, -ux))
    return (p, y, 0.0)


def twin_params(spec, root_rot=(0.0, 0.0, 0.0)):
    """what the stock door gets: the world travel (the local travel turned by the author's actor rotation), its length, open speed, and the actor rotator that points +Z along it"""
    wt = rotate(spec["travel"], root_rot)
    length = math.sqrt(sum(c * c for c in wt))
    return {"world_travel": wt, "door_end_height": length, "door_open_speed": 1.0 / spec["duration"], "actor_rot": rotator_for_z(wt), "stay_open_time": 100000.0 if not spec["has_deactivate"] else 100000.0}


def link_conditions_lost(conds):
    """conditions of a proven link the stock button cannot keep (named, never dropped silently)"""
    return sorted(set(conds) & {"team", "switch", "state"})
