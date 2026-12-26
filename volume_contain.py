"""volume_contain.py -- TICKING-editor walkable-rim containment for pool volumes.

A contact-membership pool box must contain NO walkable floor inside its XY
footprint at surface height, or walking there hops (swim flicker) and the
overlap-based PainTimer ticks damage on dry land.  Runs under
run_editor_mainloop.sh (full editor; line traces need the live physics scene --
they silently return None in the pythonscript commandlet).

Audits every UTBoxWaterVolume with physics_on_contact=True: raycasts a grid
across the footprint; any BLOCKING hit at/above (top-30) is an offending
walkable point (the liquid surface is QueryOnly/OverlapAll and never blocks;
the basin bottom is below the cutoff).  Shrinks the offending side(s)
(+CONTAIN_PAD > capsule radius) and re-audits, up to 3 passes.  Saves only on
change.  MAPPORT_CONTAIN_APPLY=0 -> audit/report only.

env: MAPPORT_OUTPKG, MAPPORT_STATUS, MAPPORT_CONTAIN_APPLY, MAPPORT_VOLUME_CONTAIN_PAD
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/volume_contain.txt")
APPLY = os.environ.get("MAPPORT_CONTAIN_APPLY", "1") == "1"
PAD = float(os.environ.get("MAPPORT_VOLUME_CONTAIN_PAD", "60"))
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("VOLCONTAIN: " + str(s))

_TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1
OFFCOMP = {}
OFFPTS = []
state = {"ticks": 0, "done": False}
world = ue.load_map(PKG)

def offenders(world, cx, cy, cz, hx, hy, hz):
    top = cz + hz
    pts = []
    y = cy - hy + 8.0
    while y <= cy + hy - 8.0 + 1e-3:
        x = cx - hx + 8.0
        while x <= cx + hx - 8.0 + 1e-3:
            hit = unreal.SystemLibrary.line_trace_single(
                world, unreal.Vector(x, y, top + 150.0), unreal.Vector(x, y, top - 40.0),
                _TQ, False, [], unreal.DrawDebugTrace.NONE, True)
            if hit:
                try:
                    hz2 = hit.to_tuple()[5].z
                except Exception:
                    hz2 = top
                if hz2 >= top - 30.0:
                    pts.append((x, y))
                    key = int(round(hz2 / 10) * 10)
                    OFFCOMP[key] = OFFCOMP.get(key, 0) + 1
                    if len(OFFPTS) < 6:
                        OFFPTS.append((x, y, hz2))
            x += 64.0
        y += 64.0
    return pts

def work():
    eas = ue.actors()
    w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    # trace sanity: a known-any hit must exist somewhere in the level or the
    # audit is vacuous -- probe straight down over every volume centre
    changed = 0
    sane = False; nvol = 0
    for a in eas.get_all_level_actors():
        if a.get_class().get_name() != "UTBoxWaterVolume":
            continue
        nvol += 1
        lbl = a.get_actor_label()
        poc = a.get_editor_property("physics_on_contact")
        be = a.get_editor_property("box_extent")
        loc = a.get_actor_location()
        probe = unreal.SystemLibrary.line_trace_single(
            w, unreal.Vector(loc.x, loc.y, loc.z + be.z + 2000.0),
            unreal.Vector(loc.x, loc.y, loc.z - be.z - 2000.0),
            _TQ, False, [], unreal.DrawDebugTrace.NONE, True)
        if probe:
            sane = True
        # audit EVERY box volume (idempotent re-runs: a volume this leg already
        # demoted to centre-membership must still re-apply the pain-off);
        # columns audit 0 walkable coverage at their mid-air top and no-op.
        minx, maxx = loc.x - be.x, loc.x + be.x
        miny, maxy = loc.y - be.y, loc.y + be.y
        # DATA-DRIVEN MEMBERSHIP: measure how much of the footprint carries
        # BLOCKING walkable floor at/above the box top.  A real swim pool has a
        # clean footprint (or a thin overlapped rim); a "pool" whose footprint
        # is MOSTLY walkable floor is ankle-deep SET DRESSING the original map
        # let you WALK on (its brush volume used the engine-default
        # centre-membership, which a standing pawn never triggers).  E.g.
        # FR-ChocolateFactory's delivery-area chocolate: an ORIGINAL BSP floor
        # face (M_Shell_IND_Floor_A, stone physmat) at surface+8 spans 100% of
        # the volume -- contact membership there just makes walkers hop.
        total_cols = max(1, int((maxx - minx - 16) // 64 + 1) * int((maxy - miny - 16) // 64 + 1))
        first = offenders(w, (minx + maxx) / 2, (miny + maxy) / 2, loc.z,
                          (maxx - minx) / 2, (maxy - miny) / 2, be.z)
        frac = float(len(first)) / float(total_cols)
        m("%s footprint walkable coverage: %d/%d (%.0f%%)" % (lbl, len(first), total_cols, 100 * frac))
        if frac > 0.30:
            if APPLY:
                a.set_editor_property("physics_on_contact", False)
                # WALKABLE set-dressing must not HURT either: AUTPainVolume::PainTimer
                # is overlap-based (GetOverlappingActors), so even with centre
                # membership a pawn standing on the floor INSIDE the box footprint
                # takes damage ticks (reported at the delivery-area valves).  The
                # original brush hugged the liquid and excluded the floor; our box
                # approximation cannot, so disable pain for walkable volumes.
                try:
                    a.set_editor_property("pain_causing", False)
                except Exception as ex:
                    m("  WARN pain_causing not set (%r)" % ex)
                try:
                    a.set_editor_property("damage_per_sec", 0.0)
                except Exception as ex:
                    m("  WARN damage_per_sec not set (%r)" % ex)
                changed += 1
                m("APPLIED %s -> physics_on_contact=False, pain OFF (walkable set-dressing pool)" % lbl)
            continue
        final = None
        for it in range(3):
            off = offenders(w, (minx + maxx) / 2, (miny + maxy) / 2, loc.z,
                            (maxx - minx) / 2, (maxy - miny) / 2, be.z)
            m("%s pass %d: offending walkable points=%d box=x[%.0f..%.0f] y[%.0f..%.0f] top=%.0f"
              % (lbl, it, len(off), minx, maxx, miny, maxy, loc.z + be.z))
            if not off:
                final = (minx, maxx, miny, maxy)
                break
            req = {"W": 0.0, "E": 0.0, "S": 0.0, "N": 0.0}
            for (px, py) in off:
                d = {"W": px - minx, "E": maxx - px, "S": py - miny, "N": maxy - py}
                side = min(d, key=d.get)
                req[side] = max(req[side], d[side] + PAD)
            m("  shrink W=%.0f E=%.0f S=%.0f N=%.0f" % (req["W"], req["E"], req["S"], req["N"]))
            minx += req["W"]; maxx -= req["E"]; miny += req["S"]; maxy -= req["N"]
            if maxx - minx < 200 or maxy - miny < 200:
                m("  WARN hit minimum size")
                break
            final = (minx, maxx, miny, maxy)
        if APPLY and final:
            nminx, nmaxx, nminy, nmaxy = final
            ncx, ncy = (nminx + nmaxx) / 2.0, (nminy + nmaxy) / 2.0
            nhx, nhy = (nmaxx - nminx) / 2.0, (nmaxy - nminy) / 2.0
            if abs(ncx - loc.x) > 1 or abs(ncy - loc.y) > 1 or abs(nhx - be.x) > 1 or abs(nhy - be.y) > 1:
                a.set_editor_property("box_extent", unreal.Vector(nhx, nhy, be.z))
                a.set_actor_location(unreal.Vector(ncx, ncy, loc.z), False, False)
                changed += 1
                m("APPLIED %s -> half=(%.0f,%.0f,%.0f) centre=(%.0f,%.0f,%.0f)"
                  % (lbl, nhx, nhy, be.z, ncx, ncy, loc.z))
    for k in sorted(OFFCOMP, key=OFFCOMP.get, reverse=True)[:12]:
        m("OFFENDER z=%s x%d" % (k, OFFCOMP[k]))
    # classify sample offending points by containing actor bounds
    for (px, py, pz) in OFFPTS:
        cands = []
        for a2 in eas.get_all_level_actors():
            try:
                o2, e2 = a2.get_actor_bounds(False)
            except Exception:
                continue
            if (abs(px - o2.x) <= e2.x and abs(py - o2.y) <= e2.y
                    and abs(pz - o2.z) <= e2.z + 5):
                cands.append(a2.get_actor_label())
        m("OFFPT (%.0f,%.0f,z=%.0f) inside-bounds-of: %s" % (px, py, pz, cands[:8]))
    if nvol == 0:
        m("NA this map has no pool volume"); m("done")
        return
    if not sane:
        m("WARN trace sanity FAILED (no hits even through volume columns) -- audit VOID, nothing applied")
        return
    if changed and APPLY:
        ue.save_map(w, PKG)
        m("map saved (%d volume(s) resized)" % changed)
    m("done")

def on_tick(dt):
    state["ticks"] += 1
    if state["done"]:
        if state["ticks"] > state.get("q", 1 << 30):
            unreal.SystemLibrary.quit_editor()
        return
    if state["ticks"] < 150:
        return
    state["done"] = True
    try:
        work()
    except Exception as ex:
        m("ERROR %r" % ex)
        m("done")
    state["q"] = state["ticks"] + 30
_h = unreal.register_slate_post_tick_callback(on_tick)
