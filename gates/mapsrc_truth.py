"""The author's own Blitz objective and door data from a map's mapsrc (map.json, one JSON object per line), used by the static gate when the cooked-dump has none.
  flag spawner / delivery point: world location of the root component (the actor's RelativeLocation of its DummyRoot; these actors have no parent)
  BP_TeamDoor: world location of its root, bStartsGameLocked (default False), MyTeam (None when not set)
Pure python, no editor: compare_points / compare_doors return (status, text) with status PASS, FAIL or SOFT (SOFT = no author data, nothing compared)."""
import json, math, os

def mapsrc_json(map_name, env=None):
    env = os.environ if env is None else env
    p = env.get("MAPPORT_MAPSRC_JSON")
    if p: return p if os.path.isfile(p) else None
    d = env.get("MAPPORT_DATA")
    if not d: return None
    p = os.path.join(d, "mapsrc-out", map_name, "mapsrc", "map.json")
    return p if os.path.isfile(p) else None

def _loc(e):
    root = ((e.get("props") or {}).get("RootComponent") or {}).get("$ref")
    best = None
    for s in e.get("sub") or []:
        rl = (s.get("props") or {}).get("RelativeLocation")
        if not isinstance(rl, dict): continue
        if root and s.get("id") == root: return [rl["X"], rl["Y"], rl["Z"]]
        if best is None: best = [rl["X"], rl["Y"], rl["Z"]]
    return best

def load(path):
    """-> dict(flag=[[x,y,z]..], delivery=[..], doors=[dict(id,team,locked,loc)..]) or None when the file is missing or has no entries."""
    if not path or not os.path.isfile(path): return None
    out = dict(flag=[], delivery=[], doors=[]); n = 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip().rstrip(",")
            if not line.startswith("{"): continue
            try: e = json.loads(line)
            except Exception: continue
            n += 1
            c = str(e.get("class") or "").rsplit(".", 1)[-1]
            if "BlitzFlagSpawner" in c: out["flag"].append(_loc(e))
            elif "BlitzDeliveryPoint" in c: out["delivery"].append(_loc(e))
            elif c == "BP_TeamDoor_C":
                p = e.get("props") or {}
                out["doors"].append(dict(id=e.get("id"), team=p.get("MyTeam"), locked=bool(p.get("bStartsGameLocked", False)), loc=_loc(e)))
    return out if n else None

def is_door_actor(cls_name, label, has_int_team=False):
    """(is a door-like actor, is a TEAM door).  The CLASS decides: BP_TeamDeco* (spawn shields, weapon shields, crates, signs) is deco and never a door, whatever the author named the
    placed actor (FR-Fallen-v14: BP_TeamDeco_SpawnShield_C actors labelled BP_TeamDoor8/9/10 were counted as 3 extra team doors).  Any other class counts as before: 'teamdoor' in the class
    or label, or an int team property."""
    c = (cls_name or "").lower(); lb = (label or "").lower()
    if "teamdeco" in c: return False, False
    door = "door" in (c + " " + lb)
    return door, bool(door and ("teamdoor" in (c + lb) or has_int_team))

TIGHT_XY, TIGHT_Z = 25.0, 50.0      # "the same place": PASS; further than this but inside the gate's old limits = SOFT with the numbers; beyond = FAIL

def _grade(dxy, dz, tol_xy, tol_z):
    if dxy <= TIGHT_XY and dz <= TIGHT_Z: return "PASS"
    if dxy <= tol_xy and dz <= tol_z: return "SOFT"
    return "FAIL"

def compare_points(author, live, tol_xy, tol_z, human):
    """author, live: lists of [x,y,z]. Nothing from the author -> SOFT with no number; count different -> FAIL; every pair is graded by _grade (PASS only within 25/50 uu), the measured worst difference is in the text."""
    author = [a for a in author if a]
    if not author: return "SOFT", "no author %s in mapsrc to compare" % human
    if len(author) != len(live): return "FAIL", "%d %s in the map, the author has %d" % (len(live), human, len(author))
    used = set(); worst = (0.0, 0.0)
    for a in author:
        best = None
        for i, l in enumerate(live):
            if i in used: continue
            dxy = math.hypot(l[0] - a[0], l[1] - a[1]); dz = abs(l[2] - a[2])
            if best is None or dxy + dz < best[0] + best[1]: best = (dxy, dz, i)
        used.add(best[2])
        if best[0] + best[1] > worst[0] + worst[1]: worst = best[:2]
    g = _grade(worst[0], worst[1], tol_xy, tol_z)
    what = {"PASS": "at the author's place", "SOFT": "near the author's place but not the same (tight limit %.0f/%.0f)" % (TIGHT_XY, TIGHT_Z),
            "FAIL": "MISLOCATED vs the author"}[g]
    return g, "%d %s %s in mapsrc (measured dXY=%.1f dZ=%.1f; limits %.0f/%.0f, old %.0f/%.0f)" % (len(live), human, what, worst[0], worst[1], TIGHT_XY, TIGHT_Z, tol_xy, tol_z)

def compare_doors(author_doors, live_doors, tol_xy=250.0, tol_z=450.0):  # place graded like the points
    """live_doors: dicts with loc [x,y,z], locked (bool or None), team (int or None) for the BP_TeamDoor actors of the level.
    Count, place and starts-locked must agree; the team is compared only where the level exposes it."""
    if not author_doors: return "SOFT", "no BP_TeamDoor in mapsrc to compare"
    if len(author_doors) != len(live_doors): return "FAIL", "%d team door(s) in the map, the author has %d" % (len(live_doors), len(author_doors))
    used = set(); bad = []; loose = []; locked_n = 0; worst = (0.0, 0.0)
    for a in author_doors:
        best = None
        for i, l in enumerate(live_doors):
            if i in used or not l.get("loc") or not a.get("loc"): continue
            d = math.hypot(l["loc"][0] - a["loc"][0], l["loc"][1] - a["loc"][1]) + abs(l["loc"][2] - a["loc"][2])
            if best is None or d < best[0]: best = (d, i)
        if best is None: return "SOFT", "a door has no location, not compared"
        used.add(best[1]); l = live_doors[best[1]]
        dx = math.hypot(l["loc"][0] - a["loc"][0], l["loc"][1] - a["loc"][1]); dz = abs(l["loc"][2] - a["loc"][2])
        g = _grade(dx, dz, tol_xy, tol_z); worst = max(worst, (dx, dz))
        if g == "FAIL": bad.append("%s %.0f uu away" % (a["id"], dx))
        elif g == "SOFT": loose.append("%s %.1f/%.1f uu" % (a["id"], dx, dz))
        if l.get("locked") is None: return "SOFT", "the level exposes no starts-locked value for its doors, not compared"
        if bool(l["locked"]) != bool(a["locked"]): bad.append("%s starts locked: ours %s, author %s" % (a["id"], l["locked"], a["locked"]))
        if isinstance(l.get("team"), int) and a.get("team") is None and l["team"] != 0: bad.append("%s has a team, the author set none" % a["id"])
        locked_n += 1 if a["locked"] else 0
    if bad: return "FAIL", "team doors differ from the author's: " + "; ".join(bad[:6])
    if loose: return "SOFT", "team doors near but not at the author's places (%s; tight limit %.0f/%.0f); starts-locked identical" % ("; ".join(loose[:4]), TIGHT_XY, TIGHT_Z)
    return "PASS", "%d team door(s) at the author's places (worst dXY=%.1f dZ=%.1f), starts-locked identical (%d locked); team not readable in the level so not compared" % (len(author_doors), worst[0], worst[1], locked_n)
