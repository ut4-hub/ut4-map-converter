#!/usr/bin/env python3
"""lift_cols.py - lift travel columns for collision_qa.py and patch_nofloor.py (pure Python; the editor scripts hand it what they
read).  A node on a lift's travel column has "no floor" when the lift is parked low; it must neither fail FLOORNODE-CHECK nor get a
HolePatch collider.  Until now a lift was found by CLASS NAME only (Generic_Lift, UTLift...).  A map's own Blueprint lift (a class
of its own that derives from Generic_Lift, or any actor with a "Lift Destination") has another class name and was not found.  Now:
  1. class name OR any parent class name matches LIFT_RE;
  2. the actor has a destination property (DEST_PROPS) with a nonzero vector;
  3. the author's own UTReachSpec_Lift records of the dump (LiftCenter -> LiftExitLoc, world positions), whatever the class.
Column = (x0, y0, x1, y1, zbottom, ztop) like the old LIFT_COLS."""
import re
LIFT_RE = re.compile(r"(Generic_?Lift|UTLiftAuto|UTLift|Elevator)", re.I)
DEST_PROPS = ("Lift Destination", "lift_end_offset", "LiftEndOffset", "lift_destination")
DEFAULT_RISE = 512.0

STOCK_LIFT = "/Game/RestrictedAssets/Blueprints/Lift/Generic_Lift"
STOCK_LIFT_PARTS = ("Lift Destination", "Lift Move", "Mesh", "Top Preview")

def has_stock_lift_parts(props):
    """props: the dump's properties of a placed actor.  True for a map's own copy of Generic_Lift (FR-Lifted01 Generic_Lift_2way):
    a destination, the lift timeline, the lift mesh and the top preview.  Such a class is not in the tree (its graph is not
    recoverable), so it is placed as the stock lift with the author's values - a plain actor would be no lift at all."""
    return all(k in (props or {}) for k in STOCK_LIFT_PARTS)

def is_own_lift(export, asset_exists):
    """a placed actor of a map's own copy of Generic_Lift: the parts of it, and a /Game class that is not in the tree."""
    pkg = str((export or {}).get("ClassPath") or "").split(".", 1)[0]
    return pkg.startswith("/Game/") and has_stock_lift_parts(export.get("Properties")) and not asset_exists(pkg)

def class_is_lift(chain):
    """chain: class names, the actor's class first, then its parents."""
    return any(LIFT_RE.search(str(n)) for n in chain if n)

def dest_vector(get_prop):
    """get_prop(name) -> (x,y,z) or None (raises are the caller's problem to swallow).  First nonzero destination property."""
    for pn in DEST_PROPS:
        try: v = get_prop(pn)
        except Exception: v = None
        if v is not None and abs(v[0]) + abs(v[1]) + abs(v[2]) > 1.0: return v
    return None

def column(loc, off):
    """loc (x,y,z) lift home, off (x,y,z) or None (-> 512 up, as before)."""
    ox, oy, oz = off if off is not None else (0.0, 0.0, DEFAULT_RISE)
    return (loc[0], loc[1], loc[0] + ox, loc[1] + oy, min(loc[2], loc[2] + oz) - 60.0, max(loc[2], loc[2] + oz) + 120.0)

def actor_column(loc, chain, get_prop):
    """-> a column when the actor is a lift by class chain or by destination property, else None."""
    off = dest_vector(get_prop)
    if not (class_is_lift(chain) or off is not None): return None
    return column(loc, off)

def reachspec_columns(dump):
    """Columns from the author's UTReachSpec_Lift records (LiftCenter -> LiftExitLoc)."""
    out, seen = [], set()
    for e in dump or []:
        if e.get("Type") != "UTReachSpec_Lift": continue
        p = e.get("Properties") or {}
        c, x = p.get("LiftCenter"), p.get("LiftExitLoc")
        if not (isinstance(c, dict) and isinstance(x, dict) and "X" in c and "X" in x): continue
        key = (round(c["X"]), round(c["Y"]), round(c["Z"]), round(x["X"]), round(x["Y"]), round(x["Z"]))
        if key in seen: continue
        seen.add(key)
        out.append((c["X"], c["Y"], x["X"], x["Y"], min(c["Z"], x["Z"]) - 60.0, max(c["Z"], x["Z"]) + 120.0))
    return out

def in_column(cols, x, y, z, r=500.0):
    for (x0, y0, x1, y1, zb, zt) in cols:
        if zb <= z <= zt and ((abs(x - x0) <= r and abs(y - y0) <= r) or (abs(x - x1) <= r and abs(y - y1) <= r)): return True
    return False
