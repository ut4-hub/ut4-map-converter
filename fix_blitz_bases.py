"""Blitz (Flag Run) objective leg.

Makes the built map hold exactly the source's Flag Run objectives:

  * UTBlitzFlagSpawner   (offense flag source; TeamNum 0 unless the source says otherwise)
  * UTBlitzDeliveryPoint (capture goal; TeamNum 1 unless the source says otherwise)

Ground truth is the source dump (MAPPORT_JSON), looked up BY CLASS (blitz_objectives.py): the author's actor names are
free (24 of the first 50 sources call them UTRedFlagBase_N / UTBlueFlagBase_N).  An objective that import_gameplay
already restored at the source transform is KEPT (only its team is made canonical); one missing is spawned at the
source transform; a Blitz objective actor at no source position is removed.  There is no fallback position: when the
dump gives no spawner or no delivery point (and the map holds no generic UTRedFlagBase/UTBlueFlagBase to convert),
the leg writes "OBJECTIVE-CHECK FAIL ..." and no "done" (convert_map.sh stops; rebake.sh repeats the line).

WHY THE TEAMS MATTER: UTFlagRunGame::InitFlagForRound() destroys the round flag unless
IsTeamOnOffense(Flag->GetTeamNum()); round 1 has red (team 0) on offense and the flag inherits the spawner's TeamNum.
"""
import unreal, os, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import blitz_objectives as bo
import loss_ok
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/blitz_bases_status.txt")
# MAPPORT_OBJECTIVES_CHECK=1: read-only verdict on the saved map (rebake.sh, before closure/cook): OK only when the map
# already holds exactly the source's objectives (nothing to place, nothing to remove); nothing is changed or saved.
CHECK = os.environ.get("MAPPORT_OBJECTIVES_CHECK", "") == "1"
DRY = CHECK or os.environ.get("MAPPORT_OBJECTIVES_DRYRUN", "") == "1"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("BLITZBASE: " + str(s))

world = ue.load_map(PKG)
eas = ue.actors()

try:
    truth = bo.objectives(json.load(open(os.environ.get("MAPPORT_JSON", ""), encoding="utf-8")))
except Exception as ex:
    truth = {"spawner": [], "delivery": []}
    m("dump not readable (%r)" % (ex,))
for k in ("spawner", "delivery"):
    for t in truth[k]:
        m("source %s %s (%s) at (%.1f,%.1f,%.1f) team=%s" % (k, t["name"], t["class"], t["loc"][0], t["loc"][1], t["loc"][2], t["team"]))

def vec(a):
    l = a.get_actor_location(); return (l.x, l.y, l.z)

# A map whose source has no Blitz objective but generic CTF bases: those give the transforms (and are replaced).
generic = {}
live, by_id = [], {}
for a in list(eas.get_all_level_actors()):
    n = a.get_class().get_name()
    if n in ("UTRedFlagBase_C", "UTBlueFlagBase_C"):
        generic["spawner" if n == "UTRedFlagBase_C" else "delivery"] = a
    kind = bo.kind_of_class(n)
    if kind:
        i = a.get_path_name(); by_id[i] = a
        live.append({"id": i, "kind": kind, "loc": vec(a)})
GENERIC_GONE = []
for kind, a in generic.items():
    if not truth[kind]:
        l, r = vec(a), a.get_actor_rotation()
        truth[kind].append({"name": a.get_actor_label(), "class": a.get_class().get_name(), "loc": l,
                            "rot": (r.pitch, r.yaw, r.roll), "team": None})
        m("source has no %s: transform from the generic base %s" % (kind, a.get_actor_label()))
        if not DRY: loss_ok.removed(a, 'fix_blitz_bases', 'generic %s base replaced by the source transform' % kind); eas.destroy_actor(a); GENERIC_GONE.append(kind)

CHANGED = GENERIC_GONE      # what this run altered in the level; an untouched level is not saved again (FR-Coastal 2026-12-25)
PROTO = {"spawner": "/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlitzFlagSpawner",
         "delivery": "/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlitzDeliveryPoint"}
def set_team(act, kind, t):
    team = t["team"] if t["team"] is not None else bo.DEFAULT_TEAM[kind]
    try:
        if act.get_editor_property("team_num") != team:
            if not DRY: act.set_editor_property("team_num", team); CHANGED.append("team")
            m("  team_num -> %d on %s" % (team, act.get_actor_label()))
    except Exception as ex:
        m("  team_num %r" % (ex,))
    return team

ok0, why0 = bo.verdict(truth, {"spawner": len(truth["spawner"]), "delivery": len(truth["delivery"])})
if not ok0:
    m("OBJECTIVE-CHECK FAIL " + why0)
else:
    keep, spawn, remove = bo.plan(truth, live)
    for t, i in keep:
        a = by_id[i]; kind = bo.kind_of_class(a.get_class().get_name())
        dz = vec(a)[2] - t["loc"][2]
        m("kept %s %s at the source transform (%.1f,%.1f,%.1f)%s team=%d" % (kind, a.get_actor_label(), t["loc"][0], t["loc"][1], t["loc"][2],
          "" if abs(dz) <= 1.5 else " Z %+.1f (floor snap)" % dz, set_team(a, kind, t)))
    for i in remove:
        a = by_id[i]; l = vec(a)
        m(("would remove" if DRY else "removed") + " %s %s at (%.1f,%.1f,%.1f): not a source position" % (a.get_class().get_name(), a.get_actor_label(), l[0], l[1], l[2]))
        if not DRY: loss_ok.removed(a, 'fix_blitz_bases', 'objective actor not at a source position'); eas.destroy_actor(a); CHANGED.append("removed")
    for kind, t in spawn:
        cls = ue.assets.load_blueprint_class(PROTO[kind])
        if cls is None:
            m("class %s did not load" % PROTO[kind]); continue
        if DRY:
            m("would place %s %s at (%.1f,%.1f,%.1f)" % (kind, t["name"], t["loc"][0], t["loc"][1], t["loc"][2])); continue
        act = eas.spawn_actor_from_class(cls, unreal.Vector(*t["loc"]), unreal.Rotator(roll=t["rot"][2], pitch=t["rot"][0], yaw=t["rot"][1]))
        act.set_actor_label("RESTORED_" + t["name"]); CHANGED.append("placed")
        m("placed %s %s at (%.1f,%.1f,%.1f) team=%d" % (kind, act.get_actor_label(), t["loc"][0], t["loc"][1], t["loc"][2], set_team(act, kind, t)))
    n = {"spawner": 0, "delivery": 0}
    for a in eas.get_all_level_actors():
        k = bo.kind_of_class(a.get_class().get_name())
        if k: n[k] += 1
    if CHECK:
        ok, why = (not spawn and not remove), why0
        if not ok: why = "map has %d objective actor(s) at no source position and lacks %d of the source's (run fix_blitz_bases.py on the map)" % (len(remove), len(spawn))
    else:
        ok, why = bo.verdict(truth, n) if not DRY else (True, "DRYRUN " + why0)
    if ok:
        if not DRY and CHANGED: m("save_map ok=%s" % ue.save_map(world, PKG))
        elif not DRY: m("nothing changed: level not saved")
        m("OBJECTIVE-CHECK OK " + why)
        m("done")
    else:
        m("OBJECTIVE-CHECK FAIL " + why)
        if CHECK: m("done")          # the check ran to its end: a FAIL is a verdict (gate G2 holds the map), not a step that did not run (FR-CYA 2026-12-26)
