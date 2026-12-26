#!/usr/bin/env python3
"""volume_box_check.py - does a rebuilt volume have the box the source brush has?  Pure Python (reconstruct_volumes.py feeds it).
Why: FR-Megapheus-v01's five KillZVolumes (thin slabs 51600 x 3450 x 54500 uu at yaw +-45) were rebuilt as the world AABB of the rotated slab, a
38926 x 38926 box over the whole arena: every pawn in a kill volume, FLOOR-CHECK FALL 1115 of 1638, no jump links (2026-12-26).  The AABB of the
oriented box and of the inflated box are the same numbers, so the check needs the rotation as well as the bounds.
expected(size, rot) -> world AABB half extents of the oriented box; problems(...) -> list of text, empty = the built volume matches the source."""
import math, itertools

def _rot(p, y, r, x, yy, z):
    p, r = -p, -r  # Unreal: positive pitch lifts +X, positive roll lowers +Y; yaw as usual (checked against Rotator.RotateVector, 12 random cases)
    cr, sr = math.cos(math.radians(r)), math.sin(math.radians(r)); cp, sp = math.cos(math.radians(p)), math.sin(math.radians(p))
    cy, sy = math.cos(math.radians(y)), math.sin(math.radians(y))
    y1, z1 = yy * cr - z * sr, yy * sr + z * cr; x2, z2 = x * cp + z1 * sp, -x * sp + z1 * cp
    return x2 * cy - y1 * sy, x2 * sy + y1 * cy, z2

def expected_half(size, rot):
    p, y, r = rot or (0.0, 0.0, 0.0)
    pts = [_rot(p, y, r, sx * size[0] / 2, sy * size[1] / 2, sz * size[2] / 2) for sx, sy, sz in itertools.product((-1, 1), repeat=3)]
    return [max(abs(q[i]) for q in pts) for i in range(3)]

def _dyaw(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)

def problems(name, center, size, rot, got_origin, got_half, got_rot, tol=8.0):
    """center/size/rot = what the source brush says; got_* = what the spawned actor reports (bounds origin, bounds half extent, (pitch,yaw,roll))."""
    out = []; eh = expected_half(size, rot)
    for i, a in enumerate("xyz"):
        if abs(got_origin[i] - center[i]) > tol: out.append("%s: centre %s %.0f, source %.0f" % (name, a, got_origin[i], center[i]))
        if abs(got_half[i] - eh[i]) > tol + 0.005 * eh[i]: out.append("%s: half extent %s %.0f, source oriented box %.0f" % (name, a, got_half[i], eh[i]))
    want = rot or (0.0, 0.0, 0.0)
    for i, a in enumerate(("pitch", "yaw", "roll")):
        if _dyaw(got_rot[i], want[i]) > 0.5: out.append("%s: %s %.1f, source %.1f (the box is not rotated like the source brush)" % (name, a, got_rot[i], want[i]))
    return out

def inside(center, size, rot, pt):
    """is the world point inside the oriented box (centre, local size, (pitch, yaw, roll))?  The inverse rotation of _rot, tolerance 0."""
    p, y, r = rot or (0.0, 0.0, 0.0)
    x, yy, z = pt[0] - center[0], pt[1] - center[1], pt[2] - center[2]
    cy, sy = math.cos(math.radians(-y)), math.sin(math.radians(-y)); x1, y1 = x * cy - yy * sy, x * sy + yy * cy
    cp, sp = math.cos(math.radians(-p)), math.sin(math.radians(-p)); x2, z2 = x1 * cp + z * sp, -x1 * sp + z * cp
    cr, sr = math.cos(math.radians(-r)), math.sin(math.radians(-r)); y3, z3 = y1 * cr - z2 * sr, y1 * sr + z2 * cr
    return abs(x2) <= size[0] / 2 and abs(y3) <= size[1] / 2 and abs(z3) <= size[2] / 2

SWIM_DAMAGE = ("UTWaterVolume", "UTPainVolume", "KillZVolume", "UTBoxWaterVolume")
IMPORTED = ("PainCausingVolume", "PhysicsVolume", "UTCustomPhysicsVolume", "UTKillZVolume")   # made by the T3D import, or by reconstruct_volumes.py when the level lacks them

def set_problems(expected, skipped, actual, expected_other=()):
    """VOLUME-SET-CHECK: expected = names of the dump's KillZ / pain / water volumes, skipped = names the volume leg left out on purpose (water a pain box covers),
    actual = [(label, class)] of every volume of those classes in the level.  Every expected one exists once as Recon_Vol_<name>; nothing else of these classes stands there
    (an old, too big box left beside the new one would still make swimmers swim: LostMemories).  expected_other = names of the dump's PainCausingVolume / PhysicsVolume /
    UTCustomPhysicsVolume / UTKillZVolume: each exists once as <name>, RESTORED_<name> or Recon_Vol_<name>, and no other volume of these classes stands there."""
    want = {"Recon_Vol_" + n for n in expected if n not in skipped}
    seen = {}; other = {}
    for lab, cls in actual:
        if cls in SWIM_DAMAGE: seen[lab] = seen.get(lab, 0) + 1
        elif cls in IMPORTED and lab != "DefaultPhysicsVolume":
            k = lab[len("RESTORED_"):] if lab.startswith("RESTORED_") else lab[len("Recon_Vol_"):] if lab.startswith("Recon_Vol_") else lab
            other[k] = other.get(k, 0) + 1
    out = ["missing %s" % n for n in sorted(want) if n not in seen]
    out += ["extra %s (%s)" % (l, "twice" if seen[l] > 1 and l in want else "not in the author's data") for l in sorted(seen) if l not in want or seen[l] > 1]
    wo = set(expected_other)
    out += ["missing %s" % n for n in sorted(wo) if n not in other]
    out += ["extra %s (%s)" % (l, "twice" if other[l] > 1 and l in wo else "not in the author's data") for l in sorted(other) if l not in wo or other[l] > 1]
    return out


WATER_AUTHOR = ("UTWaterVolume", "UTBoxWaterVolume", "PhysicsVolume", "UTCustomPhysicsVolume")
PAIN_AUTHOR = ("UTPainVolume", "PainCausingVolume")

def pain_problems(label, cls, dmg, pain, author_type, author_dmg):
    """VOLUME-SET-CHECK, pain side: a UTPainVolume / PainCausingVolume that stands for the author's water (no pain) has bPainCausing False and damage 0
    (else it sends a dropped flag home: AlphainSpain / DormantCoast crash); one that stands for the author's pain volume has the author's damage,
    the class default 1.0 where the dump lacks it.  Returns a list of text."""
    if cls not in PAIN_AUTHOR: return []
    if author_type in WATER_AUTHOR:
        return ["%s: stands for the author's %s but hurts (bPainCausing %s, damage %g)" % (label, author_type, pain, dmg)] if (pain or abs(dmg) > 0.01) else []
    if author_type in PAIN_AUTHOR:
        want = 1.0 if author_dmg is None else float(author_dmg)
        return ["%s: damage %g, the author's %g" % (label, dmg, want)] if abs(dmg - want) > 0.01 else []
    return []


def coverage_problems(label, share, need=0.90):
    """VOLUME-SET-CHECK size side: of the author's own zone (points of its hull) at least `need` lies inside ours (Nova_WIP2: a default 200 cube, 3 percent of the cylinder)"""
    return ["%s: covers only %.0f percent of the author's zone (need %.0f)" % (label, 100 * share, 100 * need)] if share < need else []

MIN_SURFACE_SHARE = 0.5

def surface_clip_share(size, sex, sey):
    """share of the volume's xy footprint that a flat liquid-surface mesh (half extents sex, sey) covers when the volume is clipped to it (reconstruct_volumes.extend_to_surface).
    Nemphis-V5 UTWaterVolume4 (1861 x 2312), Villa River_Water, U-Party UTWaterVolume2_3 and Heist+ BoxBrush279 were clipped to a small mesh found inside the footprint (1 percent of the zone left)."""
    a = size[0] * size[1]
    return 1.0 if a <= 0 else min(1.0, (2.0 * min(sex, size[0] / 2.0)) * (2.0 * min(sey, size[1] / 2.0)) / a)

def box_overlap_share(ca, sa, cb, sb):
    """share of box a (centre, full size; axis-aligned) that lies inside box b.  FR-Kingscoast01 2026-12-26: six pools passed surface_clip_share (55 to 87 percent) and lost up to
    45 percent of the author's water to the clip, the inset and the surface mesh's own centre; a pawn there falls onto the sea floor instead of swimming."""
    v = 1.0
    for k in range(3):
        if sa[k] <= 0: continue
        lo, hi = max(ca[k] - sa[k] / 2.0, cb[k] - sb[k] / 2.0), min(ca[k] + sa[k] / 2.0, cb[k] + sb[k] / 2.0)
        v *= max(0.0, hi - lo) / sa[k]
    return v

def surface_clip_ok(size, sex, sey, need=MIN_SURFACE_SHARE):
    """clip to the surface only where the surface is (about) the pool: the matched mesh covers at least `need` of the volume's footprint, else the author's box stays"""
    return surface_clip_share(size, sex, sey) >= need

def water_flag_problems(label, cls, water, author_type, author_water):
    """VOLUME-SET-CHECK: a UTPainVolume / PainCausingVolume that stands for the author's pain volume has the author's bWaterVolume (where the dump lacks it: the class default, True for UTPainVolume, False for PainCausingVolume).  CastleTest03: the author's False, ours True = the pawn swims.  water None = not read = a finding."""
    if cls not in PAIN_AUTHOR or author_type not in PAIN_AUTHOR: return []
    # the class default where the dump lacks the key: UTPainVolume's constructor sets bWaterVolume true (UTPainVolume.cpp), the engine's PainCausingVolume leaves it false (FR-Railroads)
    want = (author_type == "UTPainVolume") if author_water is None else bool(author_water)
    if water is None: return ["%s: bWaterVolume not read" % label]
    return ["%s: bWaterVolume %s, the author's %s (the pawn %s)" % (label, water, want, "swims where it should not" if water else "does not swim")] if bool(water) != want else []
