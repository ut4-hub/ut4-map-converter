#!/usr/bin/env python3
"""door_plan.py -- which trigger-moved doors a converted level must stand OPEN, and why (pure python, no engine).

A community map's door that a Matinee moves when somebody enters a trigger is cooked as: the mesh at its closed pose,
a MatineeActor, a TriggerVolume and a level blueprint that links them.  The converter restores the first three and
not the blueprint, so the door never moves and the passage stays shut.  The repair is to put the door at its open end
key, but ONLY where the source proves that passing through is always possible:

  proof      lvl_triggers.py (bytecode): the volume's ActorBeginOverlap event does nothing but Play the matinee (and,
             after a Delay, Reverse it): no branch, no cast, no team test, no state variable (see its docstring).
  actor      the matinee moves ONE StaticMeshActor (no sounds, lights, cameras in its group), by ONE InterpTrackMove,
             the mesh has collision, it is Movable, and its name or its mesh's says door / gate / portcullis / shutter.
  clean      no other event and no other matinee touches that actor or that matinee (a door that also shuts again, a
             toggle, a two-way pair is not a pass-through door: a finding, not a repair).
  trigger    the event's volume is a TriggerVolume / TriggerBox / TriggerSphere / TriggerCapsule (a button blueprint
             may be team-locked: finding only).

Everything else that a trigger moves (lifts, hatches, hazards, decoration, anything unproven) is reported by name and
position and left where it is: passing through a hatch that opens in the floor would drop players.

plan(dump, events) -> {"open": [{actor, matinee, volume, delta, from, to, kind, reason}],
                       "findings": [{actor, matinee, volume, reason}], "moved_by_trigger": n}
"""
import json
import re
import sys

DOOR_RE = re.compile(r"door|gate|portcullis|shutter", re.I)
TRIGGER_TYPES = ("TriggerVolume", "TriggerBox", "TriggerSphere", "TriggerCapsule")


def _idx(ref):
    try:
        return int((ref or {}).get("ObjectPath", "").rsplit(".", 1)[1])
    except Exception:
        return None


def _vec(v):
    return [float((v or {}).get(k, 0.0)) for k in "XYZ"]


class Dump(object):
    def __init__(self, ex):
        self.ex = ex
        self.by_name = {}
        for i, e in enumerate(ex):
            self.by_name.setdefault(e.get("Name"), []).append(i)

    def get(self, ref):
        i = _idx(ref)
        return self.ex[i] if i is not None and 0 <= i < len(self.ex) else None

    def comps(self, actor_name, typ):
        return [e for e in self.ex if e.get("Outer") == actor_name and typ in str(e.get("Type", ""))]


def _move_keys(d, matinee):
    """list of (time, [x,y,z]) for every InterpTrackMove of the matinee, plus the other track kinds found"""
    moves, others = [], []
    data = d.get((matinee.get("Properties") or {}).get("MatineeData"))
    if not data:
        return moves, ["no InterpData"]
    for g in (data.get("Properties") or {}).get("InterpGroups", []) or []:
        ge = d.get(g)
        if not ge:
            continue
        for t in (ge.get("Properties") or {}).get("InterpTracks", []) or []:
            te = d.get(t)
            if not te:
                continue
            if te.get("Type") == "InterpTrackMove":
                tp = te.get("Properties") or {}
                if "World" not in str(tp.get("MoveFrame") or "IMF_World"):
                    others.append("move track in frame %s (keys are not world offsets)" % tp.get("MoveFrame"))
                rot = [_vec(q.get("OutVal")) for q in (tp.get("EulerTrack") or {}).get("Points", []) or []]
                if rot and any(abs(r[i] - rot[0][i]) > 0.5 for r in rot for i in range(3)):
                    others.append("the door also turns (rotation keys)")      # a hinge door: moving it without the turn leaves it in the doorway
                pts = ((te.get("Properties") or {}).get("PosTrack") or {}).get("Points", []) or []
                moves.append([(float(p.get("InVal", 0)), _vec(p.get("OutVal"))) for p in pts])
            elif te.get("Type") == "InterpTrackSound":
                continue                                  # a sound on the way: not a different movement
            else:
                others.append(te.get("Type"))
    return moves, others


def _motion(d, matinee):
    """one entry per actor the matinee moves: {"actor": export, "pos": [(t, xyz)], "rot": [(t, xyz)], "others": [track types]}
    The InterpGroup of an entry is the one with the entry's ObjectName (else the one at the same index)."""
    data = d.get((matinee.get("Properties") or {}).get("MatineeData"))
    groups = []
    for g in ((data or {}).get("Properties") or {}).get("InterpGroups", []) or []:
        ge = d.get(g)
        if ge:
            groups.append(ge)
    out = []
    for i, gi in enumerate((matinee.get("Properties") or {}).get("GroupActorInfos", []) or []):
        acts = [d.get(a) for a in gi.get("Actors", []) or []]
        ge = next((x for x in groups if x.get("Name") == gi.get("ObjectName")), None) or (groups[i] if i < len(groups) else None)
        ent = {"actor": acts[0] if len(acts) == 1 else None, "n_actors": len(acts), "pos": [], "rot": [], "others": [], "tracks": 0}
        for t in ((ge or {}).get("Properties") or {}).get("InterpTracks", []) or []:
            te = d.get(t)
            if not te:
                continue
            if te.get("Type") == "InterpTrackMove":
                tp = te.get("Properties") or {}
                ent["tracks"] += 1
                if "World" not in str(tp.get("MoveFrame") or "IMF_World"):
                    ent["others"].append("move track in frame %s" % tp.get("MoveFrame"))
                ent["pos"] = [(float(q.get("InVal", 0)), _vec(q.get("OutVal"))) for q in (tp.get("PosTrack") or {}).get("Points", []) or []]
                ent["rot"] = [(float(q.get("InVal", 0)), _vec(q.get("OutVal"))) for q in (tp.get("EulerTrack") or {}).get("Points", []) or []]
            elif te.get("Type") != "InterpTrackSound":
                ent["others"].append(te.get("Type"))
        out.append(ent)
    return out


def _root_pose(d, act):
    rp = (d.get((act.get("Properties") or {}).get("RootComponent")) or {}).get("Properties") or {}
    rot = rp.get("RelativeRotation") or {}
    return _vec(rp.get("RelativeLocation")), [float(rot.get("Pitch", 0)), float(rot.get("Yaw", 0)), float(rot.get("Roll", 0))]


def _angle_delta(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)



def _single_play(evs):
    """the one unconditional ActorBeginOverlap event that only Plays the matinee at t=0, else None"""
    if len(evs) != 1 or not evs[0].get("unconditional") or evs[0]["event"] != "ActorBeginOverlap":
        return None
    st = evs[0]["steps"]
    return evs[0] if len(st) == 1 and st[0]["op"] == "Play" and st[0]["t"] == 0 else None


def _toggle(d, ex, act, mn, movers, ev_of, mat, tol=2.0):
    """A door moved by exactly two matinees, an opener (key 0 = the placed pose) and a closer (back to the placed pose), each
    started by one unconditional Play-only overlap event: "opener" (this matinee opens, -> name of the closer) or "closer" (this
    one shuts), None when it is anything else.  Keys are absolute poses in the dump."""
    if len(movers) != 2 or mn not in movers:
        return None
    other = [m for m in movers if m != mn][0]
    if not (_single_play(ev_of.get(mn, [])) and _single_play(ev_of.get(other, []))) or other not in mat:
        return None
    rp = (d.get((act.get("Properties") or {}).get("RootComponent")) or {}).get("Properties") or {}
    loc = _vec(rp.get("RelativeLocation"))
    ks = {}
    for m in (mn, other):
        moves, others = _move_keys(d, mat[m])
        if others or len(moves) != 1 or len(moves[0]) != 2:
            return None
        ks[m] = (moves[0][0][1], moves[0][1][1])
    near = lambda a, b: max(abs(a[i] - b[i]) for i in range(3)) <= tol
    for opener, closer in ((mn, other), (other, mn)):
        if near(ks[opener][0], loc) and near(ks[closer][0], ks[opener][1]) and near(ks[closer][1], loc):
            return other if mn == opener else "closer"
    return None


def _volume_z(d, ex, name):
    """world z of a trigger volume (its brush / root), None if unknown"""
    for e in ex:
        if e.get("Name") == name and e.get("Type") in TRIGGER_TYPES:
            rp = (d.get((e.get("Properties") or {}).get("RootComponent")) or {}).get("Properties") or {}
            if rp.get("RelativeLocation"):
                return _vec(rp.get("RelativeLocation"))[2]
    for e in ex:
        if e.get("Outer") == name and "Brush" in str(e.get("Type", "")) + str(e.get("Name", "")):
            rl = (e.get("Properties") or {}).get("RelativeLocation")
            if rl:
                return _vec(rl)[2]
    return None


def _pair(d, out, mn, vol, m, group, evs, fnd, label_of):
    """two or more door leaves moved by ONE matinee that one unconditional trigger volume Plays (nothing else, no Reverse): each leaf stands at its last key (position AND
    turn); every leaf must be a door-named, collision, Movable StaticMeshActor with one move track that starts at its placed pose.  Appends one "open" entry per leaf, else a finding."""
    if len(evs) != 1 or evs[0]["event"] != "ActorBeginOverlap" or not _single_play(evs):
        fnd("a door pair needs one unconditional ActorBeginOverlap that only Plays the matinee (%d event(s))" % len(evs)); return
    tv = [e for e in d.ex if e.get("Name") == evs[0]["volume"]]
    if not tv or not any(any(t in str(e.get("Type", "")) for t in TRIGGER_TYPES) for e in tv):
        fnd("event volume %s is not a Trigger volume/box/sphere in the dump" % evs[0]["volume"]); return
    mot = _motion(d, m)
    items = []
    for ent in mot:
        act = ent["actor"]
        if act is None or ent["n_actors"] != 1:
            fnd("a group of the matinee has %d actors: not a door leaf" % ent["n_actors"]); return
        if act.get("Type") != "StaticMeshActor":
            fnd("%s is a %s, not a StaticMeshActor" % (act.get("Name"), act.get("Type"))); return
        if ent["others"] or ent["tracks"] != 1 or len(ent["pos"]) < 2:
            fnd("%s: tracks other than one move track with keys: %s" % (act["Name"], ent["others"] or "%d move tracks" % ent["tracks"])); return
        smc = d.comps(act["Name"], "StaticMeshComponent")
        if not smc:
            fnd("%s has no StaticMeshComponent" % act["Name"]); return
        pp = smc[0].get("Properties") or {}
        mesh = str((pp.get("StaticMesh") or {}).get("ObjectName", ""))
        if "NoCollision" in str((pp.get("BodyInstance") or {}).get("CollisionProfileName", "")) or "NoCollision" in str((pp.get("BodyInstance") or {}).get("CollisionEnabled", "")):
            fnd("%s has no collision: nothing to open" % act["Name"]); return
        if "Movable" not in str(pp.get("Mobility", "")):
            fnd("%s is not Movable" % act["Name"]); return
        if not (DOOR_RE.search(act["Name"]) or DOOR_RE.search(mesh)):
            fnd("%s is not named as a door (%s)" % (act["Name"], mesh)); return
        loc, rot = _root_pose(d, act)
        k0, k1 = ent["pos"][0][1], ent["pos"][-1][1]
        if max(abs(k0[i] - loc[i]) for i in range(3)) > 3.0:
            fnd("%s: the first key %s is not the placed pose %s" % (act["Name"], [round(x, 1) for x in k0], [round(x, 1) for x in loc])); return
        r0 = ent["rot"][0][1] if ent["rot"] else [rot[2], rot[0], rot[1]]
        r1 = ent["rot"][-1][1] if ent["rot"] else r0
        # euler keys are (roll, pitch, yaw); the placed rotation is (pitch, yaw, roll)
        if ent["rot"] and (_angle_delta(r0[0], rot[2]) > 3.0 or _angle_delta(r0[1], rot[0]) > 3.0 or _angle_delta(r0[2], rot[1]) > 3.0):
            fnd("%s: the first rotation key %s is not the placed rotation %s" % (act["Name"], [round(x, 1) for x in r0], [round(x, 1) for x in rot])); return
        delta = [round(k1[i] - k0[i], 3) for i in range(3)]
        turn = max(_angle_delta(r1[i], r0[i]) for i in range(3))
        if max(abs(x) for x in delta) < 50 and turn < 20:
            fnd("%s moves less than 50 units and turns less than 20 degrees: decoration" % act["Name"]); return
        items.append({"actor": act["Name"], "matinee": mn, "volume": evs[0]["volume"], "delta": delta, "from": loc, "to": [round(x, 3) for x in k1],
                      "from_rot": [round(x, 3) for x in rot], "to_rot": [round(r1[1], 3), round(r1[2], 3), round(r1[0], 3)], "kind": "door",
                      "reason": "%s overlap -> Play, no condition; door pair of %d leaves (%s), each stands at its last key" % (evs[0]["volume"], len(mot), ",".join(label_of(x["actor"]) for x in mot))})
    out["open"].extend(items)


def _rise(d, out, mn, ev, m, act, steps, moves, p):
    """a non-door mesh that the matinee only RAISES (no turn, x/y fixed, z up by 50 or more, played once, no Reverse): kind "rise", the placed pose is the low key.
    The editor step decides lift (a pawn steps on it: stock lift) or plate (it fills a gap: stands at the upper key, only if that closes a gap and blocks no path).
    Returns a finding text, or "" when it was appended."""
    if len(steps) != 1:
        return "not a door and not a one-shot rise (the event Plays and Reverses it)"
    rot = _motion(d, m)
    if any(e["others"] or e["rot"] and max(_angle_delta(q[1][i], e["rot"][0][1][i]) for q in e["rot"] for i in range(3)) > 1.0 for e in rot):
        return "not a door and it turns or has more tracks: lift, hatch or decoration unless proven"
    keys = moves[0]
    k0 = keys[0][1]
    top = max(keys, key=lambda kv: kv[1][2])[1]
    if any(max(abs(v[0] - k0[0]), abs(v[1] - k0[1])) > 5.0 for _t, v in keys) or top[2] - k0[2] < 50.0:
        return "not a door and not a straight rise (keys %s)" % [[round(x) for x in v] for _t, v in keys][:5]
    k1 = top
    ts_top = [t for t, v in keys if abs(v[2] - top[2]) < 1.0]
    back = abs(keys[-1][1][2] - k0[2]) < 1.0                       # the last key is the start again: a full cycle (up, wait, down)
    if not back and abs(keys[-1][1][2] - top[2]) >= 1.0:
        return "not a door and the keys neither return nor stay up (last key z %.0f)" % keys[-1][1][2]
    if any(keys[i + 1][1][2] < keys[i][1][2] - 1.0 and keys[i][0] < ts_top[-1] for i in range(len(keys) - 1)):
        return "not a door and the rise is not monotone"
    loc, _r = _root_pose(d, act)
    if max(abs(k0[i] - loc[i]) for i in range(3)) > 6.0:
        return "the first key %s is not the placed pose %s" % ([round(x, 1) for x in k0], [round(x, 1) for x in loc])
    smc = d.comps(act["Name"], "StaticMeshComponent")
    if not smc:
        return "no StaticMeshComponent"
    pp = smc[0].get("Properties") or {}
    if "Movable" not in str(pp.get("Mobility", "")):
        return "moved mesh is not Movable"
    t_start = keys[0][0]
    t_up = ts_top[0] - t_start
    hold = ts_top[-1] - ts_top[0]
    t_down = (keys[-1][0] - ts_top[-1]) if back else None
    mesh = (pp.get("StaticMesh") or {}).get("ObjectName", "")
    out.setdefault("rises", []).append({"actor": act["Name"], "matinee": mn, "volume": ev["volume"], "volume_z": _volume_z(d, d.ex, ev["volume"]),
                                        "from": loc, "to": [round(x, 3) for x in k1], "up": round(k1[2] - k0[2], 3), "seconds": round(t_up, 3),
                                        "hold": round(hold, 3), "down": (round(t_down, 3) if t_down is not None else None), "returns": back,
                                        "mesh": str(mesh), "reason": "%s overlap -> Play, no condition, one rise%s" % (ev["volume"], ", waits, and comes back" if back else ", stays up")})
    return ""


def plan(ex, events):
    d = Dump(ex)
    out = {"open": [], "findings": [], "moved_by_trigger": 0}
    # matinee -> (events that start it), actor -> matinees that move it
    ev_of = {}
    for e in events:
        for mn in sorted({s["matinee"] for s in e.get("steps", [])}):
            ev_of.setdefault(mn, []).append(e)
    mat = {e["Name"]: e for e in ex if e.get("Type") == "MatineeActor"}
    moved_by = {}
    for mn, m in mat.items():
        for gi in (m.get("Properties") or {}).get("GroupActorInfos", []) or []:
            for a in gi.get("Actors", []) or []:
                ae = d.get(a)
                if ae:
                    moved_by.setdefault(ae["Name"], []).append(mn)
    for mn in sorted(ev_of):
        evs = ev_of[mn]
        m = mat.get(mn)
        vol = "+".join(sorted({e["volume"] for e in evs}))
        if m is None:
            out["findings"].append({"actor": None, "matinee": mn, "volume": vol, "reason": "matinee actor not in the dump"}); continue
        out["moved_by_trigger"] += 1
        group = []
        for gi in (m.get("Properties") or {}).get("GroupActorInfos", []) or []:
            for a in gi.get("Actors", []) or []:
                ae = d.get(a)
                group.append(ae)
        names = [a["Name"] if a else "?" for a in group]
        label = names[0] if names else None

        def fnd(why):
            out["findings"].append({"actor": label, "matinee": mn, "volume": vol, "reason": why})
        unproven = [e for e in evs if not e.get("unconditional")]
        if unproven:
            fnd("trigger not proven open to everybody: " + ",".join(sorted({o for e in unproven for o in e.get("other", [])})) + " (" + unproven[0]["event"] + ")"); continue
        if len(group) >= 2 and all(g is not None for g in group):
            _pair(d, out, mn, vol, m, group, evs, fnd, label_of=lambda a: a["Name"])
            continue
        if len(group) != 1 or group[0] is None:
            fnd("matinee moves %d actors (%s): not a single door" % (len(group), ",".join(names))); continue
        act = group[0]
        if act.get("Type") != "StaticMeshActor":
            fnd("moves a %s, not a StaticMeshActor" % act.get("Type")); continue
        if len(evs) != 1 or evs[0]["event"] != "ActorBeginOverlap":
            fnd("%d events (%s) start it: not a plain pass-through trigger" % (len(evs), ",".join(sorted({e["event"] for e in evs})))); continue
        ev = evs[0]
        steps = [s for s in ev["steps"] if s["matinee"] == mn]
        ok_seq = steps and steps[0]["op"] == "Play" and steps[0]["t"] == 0 and all(s["op"] == "Reverse" and s["t"] > 0 for s in steps[1:]) and len(steps) <= 2
        if not ok_seq or any(s["matinee"] != mn for s in ev["steps"]):
            fnd("event sequence is not Play (then Reverse after a delay) of this matinee alone"); continue
        toggle = None
        if moved_by.get(act["Name"], []) != [mn]:
            toggle = _toggle(d, ex, act, mn, moved_by.get(act["Name"], []), ev_of, mat)
            if toggle is None:
                fnd("the same mesh is moved by %s: a door that also shuts" % ",".join(moved_by.get(act["Name"], []))); continue
            if toggle == "closer":
                out.setdefault("notes", []).append({"actor": act["Name"], "matinee": mn, "reason": "closing half of a toggle pair, the opening half decides"}); continue
        tv = [e for e in ex if e.get("Name") == ev["volume"]]
        if not tv or not any(any(t in str(e.get("Type", "")) for t in TRIGGER_TYPES) for e in tv):
            fnd("event volume %s is not a Trigger volume/box/sphere in the dump" % ev["volume"]); continue
        moves, others = _move_keys(d, m)
        if others or len(moves) != 1 or len(moves[0]) < 2:
            fnd("tracks other than one move track with keys: %s" % (others or "%d move tracks" % len(moves))); continue
        smc = d.comps(act["Name"], "StaticMeshComponent")
        if not smc:
            fnd("no StaticMeshComponent"); continue
        p = smc[0].get("Properties") or {}
        prof = ((p.get("BodyInstance") or {}).get("CollisionProfileName")) or ""
        mesh = str((p.get("StaticMesh") or {}).get("ObjectName", ""))
        if prof in ("NoCollision",) or "NoCollision" in str((p.get("BodyInstance") or {}).get("CollisionEnabled", "")):
            fnd("moved mesh has no collision: nothing to open"); continue
        if "Movable" not in str(p.get("Mobility", "")):
            fnd("moved mesh is not Movable"); continue
        if not (DOOR_RE.search(act["Name"]) or DOOR_RE.search(mesh)):
            r = _rise(d, out, mn, ev, m, act, steps, moves, p)
            if r:
                fnd(r)
            continue
        k0, k1 = moves[0][0][1], moves[0][-1][1]
        delta = [round(k1[i] - k0[i], 3) for i in range(3)]
        if max(abs(x) for x in delta) < 50:
            fnd("moves less than 50 units: decoration"); continue
        rp = (d.get((act.get("Properties") or {}).get("RootComponent")) or {}).get("Properties") or {}
        loc = _vec(rp.get("RelativeLocation"))
        out["open"].append({"actor": act["Name"], "matinee": mn, "volume": ev["volume"], "delta": delta, "from": loc,
                            "to": [round(loc[i] + delta[i], 3) for i in range(3)], "kind": "door",
                            "reason": "%s overlap -> Play%s, no condition%s" % (ev["volume"], (", Reverse after %.1f s" % steps[1]["t"]) if len(steps) > 1 else "", ("; toggle pair with %s (shuts it again), parked open" % toggle) if toggle else "")})
    # movers that no trigger event starts (autoplay, loops, unknown starters) are not this repair's business
    return out


def candidates(ex):
    """matinees that move a StaticMeshActor with collision (at least 50 uu or 20 degrees): everything plan() might open, lift or
    fill - doors, door PAIRS, lifts and plates of any name - so the level events are needed to judge them.  A door-looking name
    is no condition here (FR-U-Party: a lift, a plate and two door pairs were never looked at).  -> [{"matinee", "actor"}]"""
    d = Dump(ex)
    out = []
    for m in ex:
        if m.get("Type") != "MatineeActor":
            continue
        for ent in _motion(d, m):
            act = ent.get("actor")
            if act is None or act.get("Type") != "StaticMeshActor":
                continue
            smc = d.comps(act["Name"], "StaticMeshComponent")
            body = (((smc[0].get("Properties") or {}) if smc else {}).get("BodyInstance") or {})
            if "NoCollision" in str(body.get("CollisionProfileName", "")) + str(body.get("CollisionEnabled", "")):
                continue
            pos = [k[1] for k in ent.get("pos") or []]
            rot = [k[1] for k in ent.get("rot") or []]
            if any(max(abs(v[i] - pos[0][i]) for i in range(3)) >= 50 for v in pos) or any(max(_angle_delta(v[i], rot[0][i]) for i in range(3)) >= 20 for v in rot):
                out.append({"matinee": m["Name"], "actor": act["Name"]})
    return out


if __name__ == "__main__":
    # door_plan.py candidates <actors.json> : one line per matinee-moved collision mesh (empty = nothing the level-event file could open)
    if len(sys.argv) == 3 and sys.argv[1] == "candidates":
        for c in candidates(json.load(open(sys.argv[2], encoding="utf-8"))):
            print("%s %s" % (c["matinee"], c["actor"]))
