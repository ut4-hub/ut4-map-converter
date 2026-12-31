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
import json, re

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


# the only ways into a door class that somebody else has to call; a class with any other function (ReceiveTick, ReceiveBeginPlay, a custom event) may move by itself
CALLED_ONLY = re.compile(r"^(Activate|Deactivate|SetInstigator|UserConstructionScript|ExecuteUbergraph_.*|.*__UpdateFunc|.*__FinishedFunc)$")


def waits_for_a_call(class_dump):
    """class_dump: the export list of the door's Blueprint class.  True when it is a direct child of Actor that binds no overlap / hit event and has
    no function the engine runs by itself: it moves only when something else calls Activate."""
    cls = next((e for e in class_dump or [] if e.get("Type") == "BlueprintGeneratedClass"), None)
    if not cls or "'Actor'" not in str((cls.get("SuperStruct") or {}).get("ObjectName")): return False
    if (cls.get("Properties") or {}).get("DynamicBindingObjects"): return False
    return all(CALLED_ONLY.match(str(e.get("Name"))) for e in class_dump if e.get("Type") == "Function")


def inert(author, exports, class_dumps, level_script):
    """names of the author's doors that nothing in the author's map can open (FR-CYA DoorCtru_Dice): family "other", a class that only waits for a call
    (class_dumps {type: export list}), no property of another actor names the door, and the level blueprint's bytecode (level_script: the text of
    level_funcs.json; None = not dumped, then nothing is inert) names neither the door nor its class.  A plain actor standing in the placed pose IS
    the author's door then."""
    out = []
    if not level_script: return out
    for name, t, _pr in author:
        if family(t) != "other" or not waits_for_a_call(class_dumps.get(t)): continue
        word = re.compile(r"(?<![A-Za-z0-9])(%s(?![A-Za-z0-9])|%s)" % (re.escape(name), re.escape(t)))
        if word.search(level_script): continue
        ref = re.compile(r"PersistentLevel\.%s(?![A-Za-z0-9_])" % re.escape(name))
        if any(ref.search(json.dumps(e.get("Properties") or {})) for e in exports
               if isinstance(e, dict) and e.get("Name") != name and e.get("Outer") != name and e.get("Type") != "Level"): continue
        out.append(name)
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


def verdict(author, ours, unlocked=(), still=()):
    """still: inert()'s names - they must be in the level like every door, but need no door function"""
    held = [a for a in author if a[0] in still and len(find(a[0], ours)) == 1]
    bad = problems([a for a in author if a not in held], ours, unlocked)
    if not author: return "DOOR-SET-CHECK OK 0 doors in the author's level"
    note = "; %d of them the author's map never opens (no caller): %s" % (len(held), ", ".join(a[0] for a in held)) if held else ""
    if not bad: return "DOOR-SET-CHECK OK %d doors, all in the level with the author's function, team and lock%s" % (len(author), note)
    return "DOOR-SET-CHECK FAIL %d problem(s) in %d doors: %s" % (len(bad), len(author), "; ".join(bad[:6]) + (" ..." if len(bad) > 6 else ""))
