#!/usr/bin/env python3
"""volume_props.py - the author's gameplay properties of a volume, from the dump, and the comparison with what the rebuilt volume
holds.  Pure Python; rebuild_volumes.py (editor) feeds it.  The property lists are what the dumps of the 111 built maps really
hold (swept 2026-12-25 over every <Map>-actors.json on host-a, 14-46 maps per class), not a guess:

  UTPainVolume / PainCausingVolume  DamagePerSec bEntryPain DamageType PainInterval bWaterVolume FluidFriction Priority
                                    TerminalVelocity bPhysicsOnContact BrakingDecelerationSwimming PawnEntryVelZScaling EntrySound
  UTWaterVolume                     Priority bPhysicsOnContact WaterCurrentDirection WaterCurrentSpeed BrakingDecelerationSwimming
                                    MaxRelativeSwimSpeed FluidFriction EntrySound ExitSound
  PhysicsVolume / UTCustomPhysicsVolume  Priority bPhysicsOnContact CustomGravityScaling
  KillZVolume                       Priority bPhysicsOnContact
  UTGameVolume                      TeamIndex bIsTeamSafeVolume bIsDefenderBase bIsWarningZone bReportDefenseStatus bIsNoRallyZone
                                    bPlayIncomingWarning bIsTeleportZone Priority RouteID bShowOnMinimap VolumeName
(TeamIndex + bIsTeamSafeVolume = the team / spawn-protection flags of the UT classes.)
Why: FR-ChocolateFactory's UTPainVolume_2 (75 damage/s, entry pain, 0.25 s) was rebuilt as a brush-fallback UTPainVolume by
reconstruct_volumes.py, which copies DamagePerSec only (and 25 when it is absent), and the volume-body step never ran for that
build: no body, no entry pain, no interval, no damage type.
"""
import re

PROPS = {
    "UTPainVolume": ["DamagePerSec", "bEntryPain", "DamageType", "PainInterval", "bWaterVolume", "FluidFriction", "Priority", "TerminalVelocity", "bPhysicsOnContact", "BrakingDecelerationSwimming", "PawnEntryVelZScaling"],
    "UTWaterVolume": ["bPainCausing", "Priority", "bPhysicsOnContact", "WaterCurrentDirection", "WaterCurrentSpeed", "BrakingDecelerationSwimming", "MaxRelativeSwimSpeed", "FluidFriction"],
    "PhysicsVolume": ["Priority", "bPhysicsOnContact"],
    "UTCustomPhysicsVolume": ["Priority", "bPhysicsOnContact", "CustomGravityScaling"],
    "KillZVolume": ["Priority", "bPhysicsOnContact"],
    "UTGameVolume": ["TeamIndex", "bIsTeamSafeVolume", "bIsDefenderBase", "bIsWarningZone", "bReportDefenseStatus", "bIsNoRallyZone", "bPlayIncomingWarning", "bIsTeleportZone", "Priority", "RouteID", "bShowOnMinimap"],
}
PROPS["PainCausingVolume"] = PROPS["UTPainVolume"]
PROPS["UTKillZVolume"] = PROPS["KillZVolume"]

def py_names(key):
    """UE python names for a C++ property: bEntryPain -> entry_pain; DamagePerSec -> damage_per_sec (then the C++ name itself)."""
    k = key[1:] if re.match(r"^b[A-Z]", key) else key
    snake = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", k).lower()
    return [snake, key]

def wanted(entry):
    """{key: value} of the author's gameplay properties of one dump export of a volume (only what the dump holds: the dump lists the
    non-default properties, so a missing key means 'class default')."""
    keys = PROPS.get(entry.get("Type"), [])
    p = entry.get("Properties") or {}
    w = {k: p[k] for k in keys if k in p}
    if entry.get("Type") == "UTWaterVolume":
        # the author's class is plain water: it never hurts and never sends a flag home.  Our stand-in is a UTPainVolume (bPainCausing
        # defaults to TRUE) and a pain-causing stand-in crashed the server: the first flag pickup on FR-AlphainSpain / FR-DormantCoast
        # (map-sized low water boxes) recursed AttachTo -> UTPainVolume::ActorEnteredVolume -> SendHome -> OnOverlapBegin until the stack
        # overflowed (16 of 16 bot runs; bPainCausing False or no volume = no crash; bWaterVolume / bPhysicsOnContact / damage 0 made no difference)
        w.setdefault("bPainCausing", False)
    return w

def norm(v):
    """comparable form: float -> rounded, bool, enum 'EFoo::Bar' -> 'Bar', class ref -> its name, vector -> tuple"""
    if isinstance(v, bool): return v
    if isinstance(v, (int, float)): return round(float(v), 3)
    if isinstance(v, str): return v.split("::")[-1]
    if isinstance(v, dict):
        if "ObjectName" in v:
            m = re.search(r"'([^'.]+)'?\s*$", str(v["ObjectName"])) or re.search(r"([A-Za-z0-9_]+)'?$", str(v["ObjectName"]))
            return m.group(1) if m else str(v["ObjectName"])
        if "X" in v: return tuple(round(float(v.get(a, 0.0)), 3) for a in "XYZ" if a in v)
    return v

def compare(want, got):
    """want: dump values; got: {key: current value} (a key missing from got = unreadable on this class).  -> (diff, unreadable) with
    diff = [(key, want, got)] for values that differ"""
    diff, unread = [], []
    for k, w in want.items():
        if k not in got: unread.append(k); continue
        if norm(w) != norm(got[k]): diff.append((k, w, got[k]))
    return diff, unread

def class_path(w):
    """class reference of the dump -> loadable path.  'UnrealTournament/Content/a/B.1' + "BlueprintGeneratedClass'B_C'" -> '/Game/a/B.B_C'
    (FR-Gardens01: the raw path never loaded, so DamageType stayed on the default); '/Script/X' and '/Game/..' paths stay."""
    op = re.sub(r"\.\d+$", "", str(w.get("ObjectPath", ""))); op = re.sub(r"^/?UnrealTournament/Content/", "/Game/", op)
    op = re.sub(r"^/?Engine/Content/", "/Engine/", op)
    return "%s.%s" % (op, norm(w))

NOCLASS = []      # filled by rebuild_volumes.py: DamageType classes that live only in the author's pak (death message / gib, not the damage)
CRITICAL = ("DamagePerSec", "bEntryPain", "TeamIndex", "bIsTeamSafeVolume")     # unreadable on a volume that has them in the dump = FAIL

def verdict(volumes, with_want, props, differ_before, set_ok, still, unreadable, missing=()):
    """The one status line.  FAIL = a value that is still different after the set (or could not be set), a critical property
    (CRITICAL) that cannot be read, or a dump volume with author properties that has no counterpart in the level.
    `unreadable` entries are "<label>.<key>", `missing` entries are dump volume names."""
    crit = [u for u in unreadable if u.rsplit(".", 1)[-1] in CRITICAL]
    st = "FAIL" if (still or crit or missing) else "OK"
    line = ("VOLUME-PROPS-CHECK %s volumes=%d with_author_props=%d props=%d differ_before=%d set=%d still_different=%d unreadable=%d critical_unreadable=%d missing_in_level=%d"
            % (st, volumes, with_want, props, differ_before, set_ok, len(still), len(unreadable), len(crit), len(missing)))
    if missing: line += " missing: " + ",".join(list(missing)[:5])
    if crit: line += " unreadable: " + ",".join(crit[:5])
    return line

def skipped(why):
    return "VOLUME-PROPS-CHECK FAIL skipped: %s" % why
