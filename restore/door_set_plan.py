"""door_set_plan.py - pure part of DOOR-SET-CHECK: the author's doors against the doors in our level, by function.

The author's door actors are the exports of <Map>-actors.json whose class name says door (BP_TeamDoor*, BP_GenericProximityDoor*, BP_GuardedDoor,
ElevatorDoor, deliverydoor1_bp ...), Outer PersistentLevel.  Each one must be in our level (label = source name, or RESTORED_ + source name), as an actor
that can do what the author's class does:
  team door (BP_TeamDoor*)            our class must be BP_TeamDoor_C (any map-own variant comes in as that twin, restore_bp_actors.py); the team, the
                                      lock state and the lock / open settings the author set must be equal (RED = author unset or NewEnumerator0, BLUE = NewEnumerator1)
  proximity / triggered / guarded     our class must be of the same family (BP_GenericProximityDoor*, BP_GenericTriggeredDoor*, BP_GuardedDoor*)
  any other door class                our class must not be a plain Actor / StaticMeshActor: a plain Actor carries the meshes but none of the opening logic,
                                      so the door stands shut (or open) for good; that is a FAIL naming the author's class
A door missing, doubled or only a stand-in is a problem; the caller prints DOOR-SET-CHECK FAIL.  Why (2026-12-26): FR-CYA went through the build with no door at all
(the Blueprint leg had never run on it), Kingscoast / Honeycomb / Chill_V2 / Aycombohon likewise or with plain Actors, and the gate read 'team: None' on every door."""
import re

DOOR_RE = re.compile(r"door", re.I)
SKIP_TYPES = {"StaticMeshActor", "BlockingVolume", "AmbientSound", "Brush", "Model", "Polys", "PlayerStart"}
SKIP_RE = re.compile(r"(Component|Property|Function|Class|Generated|Template|Spawner|SpawnShield|Lineup|Mover|Frame|Trigger$)", re.I)
PLAIN = {"Actor", "StaticMeshActor"}
SETTINGS = (("DefenderLockTime", "defender_lock_time", float), ("OpenOnceOnly", "open_once_only", bool), ("AlwaysOpenFromInside", "always_open_from_inside", bool),
            ("PermissionsEnabled", "permissions_enabled", bool), ("bRallyPointControlled", "rally_point_controlled", bool))


def family(t):
    if t.startswith("BP_TeamDoor"): return "team"
    if "ProximityDoor" in t: return "proximity"
    if "TriggeredDoor" in t: return "triggered"
    if "GuardedDoor" in t: return "guarded"
    return "other"


def team_of(v):
    return "BLUE" if v is not None and "Enumerator1" in str(v) else "RED"


def author_doors(exports):
    """[(name, type, props)] of the author's door actors; props is the Properties dict of the export."""
    out = []
    for e in exports or []:
        if not isinstance(e, dict) or e.get("Outer") != "PersistentLevel": continue
        t = str(e.get("Type") or "")
        if not t or t in SKIP_TYPES or not DOOR_RE.search(t) or SKIP_RE.search(t): continue
        out.append((str(e.get("Name")), t, e.get("Properties") or {}))
    return out


def find(name, ours):
    """our rows (dict label, cls, ...) whose label is the source name or RESTORED_<source name>"""
    return [o for o in ours if o["label"] in (name, "RESTORED_" + name)]


def problems(author, ours, unlocked=()):
    """author [(name, type, props)], ours [dict(label, cls, team, locked, defender_lock_time, ...)] -> [problem text]"""
    bad = []
    for name, t, pr in author:
        got = find(name, ours)
        if not got: bad.append("%s (%s) is not in the level" % (name, t)); continue
        if len(got) > 1: bad.append("%s (%s) is in the level %d times" % (name, t, len(got)))
        o = got[0]; fam = family(t); c = o.get("cls", "")
        if fam == "team":
            if c != "BP_TeamDoor_C": bad.append("%s: author class %s, ours %s: no door function" % (name, t, c)); continue
            want = False if any(name.startswith(u) and name[len(u):len(u) + 1] in ("", "_") for u in unlocked) else bool(pr.get("bStartsGameLocked", False))     # door_unlock.tsv: decided to start open
            if want != (o.get("locked") in (True, "True")): bad.append("%s: locked at the start: %s, ours %s" % (name, ("decided " if want != bool(pr.get("bStartsGameLocked", False)) else "author ") + str(want), o.get("locked")))
            if team_of(pr.get("MyTeam")) != o.get("team"): bad.append("%s: team: author %s, ours %s" % (name, team_of(pr.get("MyTeam")), o.get("team")))
            for ak, ok, ty in SETTINGS:
                if ak not in pr: continue
                av, ov = pr[ak], o.get(ok)
                if ov in (None, "?", "<unreadable>"): bad.append("%s: %s not readable in the level" % (name, ak)); continue
                if ty is float:
                    try: same = abs(float(av) - float(ov)) < 0.01
                    except Exception: same = False
                else: same = bool(av) == (ov in (True, "True"))
                if not same: bad.append("%s: %s: author %s, ours %s" % (name, ak, av, ov))
        elif fam in ("proximity", "triggered", "guarded"):
            key = {"proximity": "BP_GenericProximityDoor", "triggered": "BP_GenericTriggeredDoor", "guarded": "BP_GuardedDoor"}[fam]
            if not c.startswith(key): bad.append("%s: author class %s, ours %s: no door function" % (name, t, c))
        else:
            if c in PLAIN or not c: bad.append("%s: author class %s, ours a plain %s: no door function, no stock class stands in" % (name, t, c or "actor"))
    return bad


def verdict(author, ours, unlocked=()):
    bad = problems(author, ours, unlocked)
    if not author: return "DOOR-SET-CHECK OK 0 doors in the author's level"
    if not bad: return "DOOR-SET-CHECK OK %d doors, all in the level with the author's function, team and lock" % len(author)
    return "DOOR-SET-CHECK FAIL %d problem(s) in %d doors: %s" % (len(bad), len(author), "; ".join(bad[:6]) + (" ..." if len(bad) > 6 else ""))
