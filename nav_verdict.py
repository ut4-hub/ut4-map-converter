"""nav_verdict.py: the verdict of nav_probe.py as a pure function (tested without an editor).

verdict(starts_on, others_on, min_ratio, err=False) -> (kind, extra)
  starts_on / others_on: one bool per probe point (True = a nav poly within the query extent); starts = player starts, others = flag bases / spawners / delivery points.
  kind  "NA"    no points or the projection failed
        "FAIL"  fewer than min_ratio of all points on the mesh, or NO player start on the mesh (the objectives alone cannot make a map playable: FR-SteakIsland 2026-12-26,
                all 11 starts off the mesh, the 2 flag bases on it; bots stood in their start rooms)
        "OK"    otherwise; extra = "n of m player starts off the navigation mesh" when some (not all) starts are off (a warning, never a hold)
"""

def verdict(starts_on, others_on, min_ratio=0.5, err=False):
    pts = list(starts_on) + list(others_on)
    if err or not pts:
        return "NA", ""
    if sum(pts) < min_ratio * len(pts):
        return "FAIL", ""
    if starts_on and not any(starts_on):
        return "FAIL", "no player start is on the navigation mesh (0 of %d)" % len(starts_on)
    off = len(starts_on) - sum(starts_on)
    return "OK", ("%d of %d player starts off the navigation mesh" % (off, len(starts_on))) if off else ""
