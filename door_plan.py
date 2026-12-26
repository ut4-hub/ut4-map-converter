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
            else:
                others.append(te.get("Type"))
    return moves, others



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
            fnd("not named as a door (%s / %s): lift, hatch or decoration unless proven" % (act["Name"], mesh)); continue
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
    """matinees that move one door-looking StaticMeshActor (door name or mesh, one move track of at least 50 uu): the ones a missing
    level-event file would leave shut.  -> list of {"matinee", "actor"}"""
    d = Dump(ex)
    out = []
    for m in ex:
        if m.get("Type") != "MatineeActor":
            continue
        group = []
        for gi in (m.get("Properties") or {}).get("GroupActorInfos", []) or []:
            for a in gi.get("Actors", []) or []:
                group.append(d.get(a))
        if len(group) != 1 or group[0] is None or group[0].get("Type") != "StaticMeshActor":
            continue
        act = group[0]
        smc = d.comps(act["Name"], "StaticMeshComponent")
        mesh = str(((smc[0].get("Properties") or {}).get("StaticMesh") or {}).get("ObjectName", "")) if smc else ""
        if not (DOOR_RE.search(act["Name"]) or DOOR_RE.search(mesh)):
            continue
        moves, others = _move_keys(d, m)
        if others or len(moves) != 1 or len(moves[0]) < 2:
            continue
        k0, k1 = moves[0][0][1], moves[0][-1][1]
        if max(abs(k1[i] - k0[i]) for i in range(3)) >= 50:
            out.append({"matinee": m["Name"], "actor": act["Name"]})
    return out


if __name__ == "__main__":
    # door_plan.py candidates <actors.json> : one line per door-looking matinee mover (empty = nothing the level-event file could open)
    if len(sys.argv) == 3 and sys.argv[1] == "candidates":
        for c in candidates(json.load(open(sys.argv[2], encoding="utf-8"))):
            print("%s %s" % (c["matinee"], c["actor"]))
