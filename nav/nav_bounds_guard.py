#!/usr/bin/env python3
"""nav_bounds_guard.py - two read-only checks around the path graph build (pure Python, no editor).

  bounds <actors.json> <label>...   the NavMeshBoundsVolumes in the level (their actor labels) against the map's own volumes in the dump.
                                    The box this converter derives from every static mesh ("NavMeshBounds_Arena") is only the last resort:
                                    when the author's volumes are in the dump it must not be the one in the level.
                                      NAV-BOUNDS-CHECK OK|FAIL|NA ...
  nodes <ours> <nav.json.gz>        the new graph's path node count against the author's (PathNodes in the map source's nav.json.gz):
                                    more than 2x or less than 0.5x of it is a WARN, never a FAIL on the count alone.
                                      NAV-NODES-CHECK OK|WARN|NA ...
Why: FR-Decimatus-Beta005W went into the graph step with the arena box (240 Tuu3, 140 x the volume of a normal map; 6754 nodes against the
author's 451) and the step ran into its 3600 s limit.  The same box was in 31 other levels (built before the author's volumes were used)."""
import sys, json, gzip, math

ARENA_LABEL = "NavMeshBounds_Arena"
EXT_CAP = 200000.0                    # same cap as build_navmesh.py: no playable axis is wider than this (half extent)


def source_volumes(path):
    """Half extents (x, y, z) of the usable NavMeshBoundsVolumes of the dump (the export list of the map's package), [] when unreadable."""
    try:
        exports = json.load(open(path, encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(exports, list):
        return []
    vols = set(e.get("Name") for e in exports if isinstance(e, dict) and e.get("Type") == "NavMeshBoundsVolume")
    out = []
    for e in exports:
        if not isinstance(e, dict) or e.get("Type") != "BrushComponent" or e.get("Outer") not in vols:
            continue
        P = e.get("Properties") or {}
        ref = P.get("BrushBodySetup") or {}
        try:
            bs = exports[int((ref.get("ObjectPath") or "").rsplit(".", 1)[1])]
        except Exception:
            continue
        if not isinstance(bs, dict) or bs.get("Type") != "BodySetup":
            continue
        S = P.get("RelativeScale3D") or {}
        sc = (S.get("X", 1.0), S.get("Y", 1.0), S.get("Z", 1.0))
        pts = []
        for ce in (((bs.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or []):
            for v in (ce.get("VertexData") or []):
                p = (float(v.get("X", 0)) * sc[0], float(v.get("Y", 0)) * sc[1], float(v.get("Z", 0)) * sc[2])
                if all(math.isfinite(c) for c in p):
                    pts.append(p)
        if len(pts) < 4:
            continue
        half = tuple((max(p[i] for p in pts) - min(p[i] for p in pts)) / 2.0 for i in range(3))
        if min(half) < 1.0 or max(half) > EXT_CAP:
            continue
        out.append(half)
    return out


DROP_MARGIN = 200.0        # an objective or start counts as covered only when the box reaches this far below it (the floor lies at or under the point)


def extend_boxes(boxes, points):
    """boxes [(name, centre (x, y, z), rot (pitch, yaw, roll), half (x, y, z))], points [(label, (x, y, z))] -> (new boxes, findings).
    A point whose x and y lie inside an unrotated box but whose floor lies below the bottom of it (FR-Thatcher_003: the author's volume ends at z -850, the delivery
    floor is -940, no nav polygon in the whole bowl) makes that box reach DROP_MARGIN below the point.  Findings: [(label, point, old_bottom, new_bottom)].
    A point outside every box in x and y, or under a rotated box, is not moved here (the caller's starts-inside test judges the boxes as a whole)."""
    out, found = [list(b) for b in boxes], []
    for label, p in points:
        for b in out:
            c, rot, half = b[1], b[2], b[3]
            if any(abs(r) > 0.5 for r in rot): continue
            if abs(p[0] - c[0]) > half[0] or abs(p[1] - c[1]) > half[1]: continue
            bottom, top = c[2] - half[2], c[2] + half[2]
            want = p[2] - DROP_MARGIN
            if want >= bottom or p[2] > top: continue
            nb = want                                   # new bottom, the top stays
            b[1] = (c[0], c[1], (nb + top) / 2.0); b[3] = (half[0], half[1], (top - nb) / 2.0)
            found.append((label, p, bottom, nb))
            break
    return [tuple(b) for b in out], found


def bounds_verdict(labels, src_halves):
    labels = list(labels)
    if not labels:
        return "NAV-BOUNDS-CHECK NA the level has no NavMeshBoundsVolume yet"
    if not src_halves:
        return "NAV-BOUNDS-CHECK NA the dump has no usable NavMeshBoundsVolume of the author (%d in the level)" % len(labels)
    big = max(src_halves, key=lambda h: h[0] * h[1] * h[2])
    if ARENA_LABEL in labels:
        return ("NAV-BOUNDS-CHECK FAIL the level carries %s although the map source has %d NavMeshBoundsVolume(s) (largest half %s): the graph would be built over "
                "the whole arena box; refresh the bounds (build_navmesh.py) first" % (ARENA_LABEL, len(src_halves), [round(x) for x in big]))
    return "NAV-BOUNDS-CHECK OK %d volume(s) in the level, none is the arena box; the source has %d" % (len(labels), len(src_halves))


def author_nodes(path):
    try:
        d = json.load(gzip.open(path))
        for o in d.get("objects", []):
            if "UTRecastNavMesh" in str(o.get("class", "")):
                return len((o.get("props") or {}).get("PathNodes") or [])
    except Exception:
        pass
    return None


def count_verdict(ours, author):
    if not ours or not author:
        return "NAV-NODES-CHECK NA nodes ours=%s author=%s" % (ours, author)
    r = ours / float(author)
    if r > 2.0 or r < 0.5:
        return "NAV-NODES-CHECK WARN path nodes ours=%d author=%d (x%.2f, outside 0.5 .. 2.0)" % (ours, author, r)
    return "NAV-NODES-CHECK OK path nodes ours=%d author=%d (x%.2f)" % (ours, author, r)


def main(a):
    if len(a) >= 2 and a[0] == "bounds":
        print(bounds_verdict(a[2:], source_volumes(a[1])))
    elif len(a) == 3 and a[0] == "nodes":
        print(count_verdict(int(a[1]) if a[1].isdigit() else 0, author_nodes(a[2])))
    else:
        print(__doc__); return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
