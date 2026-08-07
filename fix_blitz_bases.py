"""Blitz (Flag Run) flag-base leg.

Places the two actors UTFlagRunGame requires, matching the SHIPPED FR-* map
convention exactly (verified against FR-Fort / FR-MeltDown):

  * UTBlitzFlagSpawner  -> TeamNum 0 (RED side).  This is the offense flag
    source.  Its carried_object_class (UTRedFlag) is what actually spawns the
    visible, pickup-able flag.
  * UTBlitzDeliveryPoint -> TeamNum 1 (BLUE side). The capture/delivery goal.

WHY THE TEAMS MATTER (root cause of "flag doesn't show up"):
  UTFlagRunGame::InitFlagForRound() DESTROYS the round flag unless
  IsTeamOnOffense(Flag->GetTeamNum()) is true, where
  IsTeamOnOffense(T) == (bRedToCap == (T==0)).  bRedToCap starts false and is
  flipped to TRUE at the start of round 1, so round 1 requires a TEAM-0 flag.
  The flag inherits the spawner's TeamNum, therefore the spawner MUST be team 0
  or the very first round's flag is silently Destroy()'d (== invisible, nobody
  can pick it up, bots have no objective).  A previous version of this leg had
  the spawner on team 1 (and delivery on team 0) -> that was the bug.
"""
import unreal, os
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/blitz_bases_status.txt")
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("BLITZBASE: " + str(s))

world = unreal.EditorLoadingAndSavingUtils.load_map(PKG)
eas = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)

# red_t = the offense (flag spawner / "UTRedFlagBase") transform.
# blue_t = the defense (delivery point / "UTBlueFlagBase") transform.
# Derive ONLY from the original generic red/blue flag bases (import_gameplay
# imports them at the source-dump transforms).  Do NOT trust the positions of
# any already-placed Blitz actors -- a prior run may have mis-placed them.
red_t = blue_t = None
for a in list(eas.get_all_level_actors()):
    n = a.get_class().get_name()
    lbl = a.get_actor_label()
    if n == "UTRedFlagBase_C":
        red_t = (a.get_actor_location(), a.get_actor_rotation())
        eas.destroy_actor(a); m("captured+removed generic red base (%s)" % lbl)
    elif n == "UTBlueFlagBase_C":
        blue_t = (a.get_actor_location(), a.get_actor_rotation())
        eas.destroy_actor(a); m("captured+removed generic blue base (%s)" % lbl)
    elif ("BlitzFlagSpawner" in n) or ("BlitzDeliveryPoint" in n):
        # Prior (possibly mis-placed) blitz actors -- discard, position untrusted.
        eas.destroy_actor(a); m("removed stale blitz actor %s (%s)" % (n, lbl))

# Morbias fidelity-audit transforms (fallback when bases already stripped):
#   RED (UTRedFlagBase)  = (0, 9500, 1500)   -> offense flag spawner, team 0
#   BLUE (UTBlueFlagBase) = (0, -8400, 512)  -> delivery point, team 1
if red_t is None:
    red_t = (unreal.Vector(0, 9500, 1500), unreal.Rotator(roll=0, pitch=0, yaw=-90))
    m("red/offense transform from audit fallback")
if blue_t is None:
    blue_t = (unreal.Vector(0, -8400, 512), unreal.Rotator(roll=0, pitch=0, yaw=90))
    m("blue/defense transform from audit fallback")
m("offense(red) at %s / defense(blue) at %s" % (red_t[0], blue_t[0]))

sp_cls = unreal.EditorAssetLibrary.load_blueprint_class("/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlitzFlagSpawner")
dp_cls = unreal.EditorAssetLibrary.load_blueprint_class("/Game/RestrictedAssets/Proto/UT3_Pickups/Flag/UTBlitzDeliveryPoint")
m("proto classes: spawner=%s delivery=%s" % (sp_cls is not None, dp_cls is not None))

def place(cls, t, team, label):
    act = eas.spawn_actor_from_class(cls, t[0], t[1])
    act.set_actor_label(label)
    try:
        act.set_editor_property("team_num", team)
    except Exception as ex:
        m("  set team_num %r" % ex)
    coc = None
    try: coc = act.get_editor_property("carried_object_class")
    except Exception: pass
    m("placed %s team=%d at (%.0f,%.0f,%.0f) carried_object_class=%s"
      % (label, team, t[0].x, t[0].y, t[0].z, coc.get_name() if coc else None))
    return act

# CANONICAL: spawner = team 0 at RED side; delivery = team 1 at BLUE side.
if sp_cls:
    place(sp_cls, red_t, 0, "UTRedFlagBase")
if dp_cls:
    place(dp_cls, blue_t, 1, "UTBlueFlagBase")

m("save_map ok=%s" % unreal.EditorLoadingAndSavingUtils.save_map(world, PKG))
m("done")
