#!/usr/bin/env python3
"""volume_parts.py - a water / pain / kill volume with the author's EXACT convex parts, not one box around them.  Pure Python (hull_geom only).

Why: reconstruct_volumes.py built every UTWaterVolume / UTPainVolume / KillZVolume as ONE oriented box around all of the author's convex parts.  Where the author's
shape is not a box, ours kills or floods places that are safe and dry in the original: FudgeFactory's water has 8 parts and fills 29 percent of our box, public Coastal
has 14 author path points inside our kill boxes but outside the author's shape (pawns die within 2 frames), Nemphis-V5 27, Invictus-Beta009W 4, Foundry-WIP6's octagon
UTPainVolume8 (a box with 300 x 300 uu cut off each corner).  A volume that is not a box is imported as a brush of its own parts (T3D, the way faithful_restore.py
imports the other volumes); rebuild_volumes.py / MAP REBUILD gives the body.

parts_of(...)   the author's parts in the brush component's local frame (scale applied), plus its location and rotation
is_box(parts)   one part with 6 axis-aligned faces: the old oriented-box path stays for these
brush_polys     T3D polygons of the parts (shared interior faces dropped)
t3d_block       the T3D actor text
in_parts        is a world point inside any of the parts (the author's or ours: same function for both sides of VOLUME-PARTS-CHECK)
check_points    author points: inside the author's parts <-> inside ours; a wrongly covered walkable point in kill / pain = FAIL, in water = WARN"""
import math
import hull_geom

def dedupe_pts(pts, tol=0.25):
    out = []
    for p in pts:
        if not any(max(abs(p[q] - o[q]) for q in range(3)) <= tol for o in out):
            out.append(p)
    return out

def hull_faces(pts):
    raw = hull_geom.hull_faces(pts)
    faces = []
    for nrm, poly in raw:
        ded = []
        for p in poly:
            if p in ded: continue
            if not ded or max(abs(p[q] - ded[-1][q]) for q in range(3)) > 0.05: ded.append(p)
        if len(ded) >= 2 and max(abs(ded[0][q] - ded[-1][q]) for q in range(3)) <= 0.05: ded.pop()
        if len(ded) >= 3: faces.append((nrm, ded))
    return faces

def _clean(h):
    return dedupe_pts([tuple(float(c) for c in p) for p in h])

def is_box(parts, tol=0.0005):
    """exactly one part whose hull has 6 faces, each normal along an axis (a box in the brush's own frame)"""
    if len(parts) != 1: return False
    pts = _clean(parts[0])
    if len(pts) < 4: return False
    fs = hull_faces(pts)
    if len(fs) != 6: return False
    return all(max(abs(n[0]), abs(n[1]), abs(n[2])) >= 1.0 - tol for n, _poly in fs)

def brush_polys(hulls):
    """T3D polygon text + count for hulls (brush-local point lists).  Faces shared by two hulls (coplanar, opposite) are interior -> dropped."""
    allf = []
    for hi, pts in enumerate(hulls):
        pts = _clean(pts)
        if len(pts) < 4: continue
        for nrm, poly in hull_faces(pts): allf.append((hi, nrm, poly))
    def fkey(nrm, poly, flip):
        s = -1.0 if flip else 1.0
        c = [sum(p[q] for p in poly) / len(poly) for q in range(3)]
        return (round(s * nrm[0], 2), round(s * nrm[1], 2), round(s * nrm[2], 2), round(c[0], 0), round(c[1], 0), round(c[2], 0), len(poly))
    keys = {}
    for idx, (hi, nrm, poly) in enumerate(allf): keys.setdefault(fkey(nrm, poly, False), []).append(idx)
    drop = set()
    for idx, (hi, nrm, poly) in enumerate(allf):
        for j in keys.get(fkey(nrm, poly, True), []):
            if allf[j][0] != hi: drop.add(idx); drop.add(j)
    out, n = [], 0
    for idx, (hi, nrm, poly) in enumerate(allf):
        if idx in drop: continue
        out.append("            Begin Polygon")
        out.append("               Normal   %.6f,%.6f,%.6f" % nrm)
        for p in poly: out.append("               Vertex   %.6f,%.6f,%.6f" % p)
        out.append("            End Polygon")
        n += 1
    return "\n".join(out), n

def t3d_block(class_path, name, label, parts, loc, rot):
    """one Begin Actor ... End Actor block: the volume, its brush (the parts) and the brush component's place (the form faithful_restore.py writes)"""
    polys, n = brush_polys(parts)
    if n < 4: return None
    mname = "Model_" + "".join(c if c.isalnum() or c == "_" else "_" for c in name)
    L = ["      Begin Actor Class=%s Name=%s" % (class_path, name),
         "         Begin Brush Name=%s" % mname, "            Begin PolyList", polys, "            End PolyList", "         End Brush",
         "         Begin Object Name=\"BrushComponent0\"", "            Brush=Model'\"%s\"'" % mname,
         "            RelativeLocation=(X=%.6f,Y=%.6f,Z=%.6f)" % tuple(loc),
         "            RelativeRotation=(Pitch=%.6f,Roll=%.6f,Yaw=%.6f)" % (rot[0], rot[2], rot[1]),
         "         End Object", "         Brush=Model'\"%s\"'" % mname, "         BrushType=\"Brush_Add\"",
         "         SpawnCollisionHandlingMethod=ESpawnActorCollisionHandlingMethod::AlwaysSpawn",
         "         ActorLabel=\"%s\"" % label, "      End Actor"]
    return "\n".join(L)

def _inv_rot(pt, rot):
    """world offset (already minus the location) -> brush-local frame: the inverse of volume_box_check._rot"""
    p, y, r = rot
    p, r = -p, -r  # Unreal sign of pitch and roll (see volume_box_check._rot)
    x, yy, z = pt
    cy, sy = math.cos(math.radians(-y)), math.sin(math.radians(-y)); x1, y1 = x * cy - yy * sy, x * sy + yy * cy
    cp, sp = math.cos(math.radians(-p)), math.sin(math.radians(-p)); x2, z2 = x1 * cp + z * sp, -x1 * sp + z * cp
    cr, sr = math.cos(math.radians(-r)), math.sin(math.radians(-r)); y3, z3 = y1 * cr - z2 * sr, y1 * sr + z2 * cr
    return x2, y3, z3

def planes_of(parts):
    """[[(normal, offset), ...] per part]"""
    out = []
    for h in parts:
        pts = _clean(h)
        if len(pts) < 4: continue
        out.append([(n, max(n[0] * p[0] + n[1] * p[1] + n[2] * p[2] for p in poly)) for n, poly in hull_faces(pts)])
    return out

def in_parts(planes, loc, rot, pt, tol=0.5):
    q = _inv_rot((pt[0] - loc[0], pt[1] - loc[1], pt[2] - loc[2]), rot)
    return any(all(n[0] * q[0] + n[1] * q[1] + n[2] * q[2] <= d + tol for n, d in pl) for pl in planes)

def check_points(author, ours, points, kind):
    """author / ours = (planes, loc, rot).  points = [(label, (x, y, z))].  A point inside ours but outside the author's = wrongly covered; the reverse = lost.
    Returns (fail, warn, lost): kind 'water' -> the wrongly covered ones are WARN, 'kill' / 'pain' -> FAIL."""
    wrong, lost = [], []
    for lab, p in points:
        a = in_parts(author[0], author[1], author[2], p); o = in_parts(ours[0], ours[1], ours[2], p)
        if o and not a: wrong.append((lab, p))
        elif a and not o: lost.append((lab, p))
    if kind == "water": return [], wrong, lost
    return wrong, [], lost

def _fwd_rot(pt, rot):
    """brush-local offset -> world offset (volume_box_check._rot: yaw about z after pitch about y after roll about x)"""
    p, y, r = rot
    p, r = -p, -r  # Unreal sign of pitch and roll (see volume_box_check._rot)
    x, yy, z = pt
    cr, sr = math.cos(math.radians(r)), math.sin(math.radians(r)); cp, sp = math.cos(math.radians(p)), math.sin(math.radians(p)); cy, sy = math.cos(math.radians(y)), math.sin(math.radians(y))
    y1, z1 = yy * cr - z * sr, yy * sr + z * cr; x2, z2 = x * cp + z1 * sp, -x * sp + z1 * cp
    return x2 * cy - y1 * sy, x2 * sy + y1 * cy, z2

def _rot_fwd(pt, rot, loc):
    d = _fwd_rot(pt, rot)
    return d[0] + loc[0], d[1] + loc[1], d[2] + loc[2]
