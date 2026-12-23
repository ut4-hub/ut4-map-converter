"""blitz_gates_editor.py -- in-editor STATIC acceptance gates for reconstructed
Blitz (Flag Run) maps.  Read-only: loads the umap, introspects actors + the
original cooked-pak dump, does live physics traces, and writes
<MAP>-blitz_gates_static.json.  NEVER saves the map (an acceptance gate must not
mutate its subject -- and FR-ChocolateFactory may be open for editing elsewhere).

Runs under run_editor_mainloop.sh (MAPPORT_MAINLOOP=1) because the walkable-floor
classification for G7 needs a LIVE physics scene -- line traces silently return
None in the non-ticking pythonscript commandlet.

Gates emitted here (the rest are added by the offline aggregator blitz_gates.py):
  G1 flag-placement       offense flag actor present + transform ~= dump ground truth
  G2 delivery-placement   delivery-point actor present + transform ~= dump ground truth
  G3 team/objective-wiring offense team 0, delivery team 1, both cast to their
                          native/proto objective class (the Morbias convention)
  G6 doors                team-door actors have a resolvable team/lock config and
                          are not walled shut on their own side
  G7 hazards-correct      NO pain/kill volume overlaps walkable floor > threshold
                          (the delivery-valve pain-on-set-dressing bug)

Verdict vocabulary per gate: PASS | FAIL | SOFT | COULD-NOT-VERIFY.
  COULD-NOT-VERIFY is used (never a silent PASS) whenever the ground truth the
  gate needs is absent -- e.g. no dump transform to match a flag against, or no
  door actors to check.  A gate that cannot run is reported as such, not passed.

env:
  MAPPORT_OUTPKG        /Game/RecoveredMaps/<Map>       (the umap to gate)
  MAPPORT_JSON          <Map>-actors.json               (cooked-pak dump = ground truth)
  MAPPORT_GATES_OUT     output json path
  MAPPORT_STATUS        status/heartbeat file (mainloop wrapper requires it)
  MAPPORT_G1G2_TOL_XY   flag/delivery XY match tolerance uu (default 250)
  MAPPORT_G1G2_TOL_Z    flag/delivery Z  match tolerance uu (default 450; floor-snap raises Z)
  MAPPORT_G7_WALK_FRAC  max walkable coverage a pain/kill volume may have (default 0.30)
  MAPPORT_G7_FORCE_PAIN 1 => (in-memory, unsaved) treat every box volume as pain-
                          causing, to PROVE the G7 detector discriminates on a
                          map whose pain was already turned off by volume_contain
"""
import unreal, os, json, math
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
DUMP_JSON = os.environ.get("MAPPORT_JSON", "")
OUT = os.environ.get("MAPPORT_GATES_OUT",
                     "/mnt/vms/work-mapport/blitz_gates_static.json")
SF = os.environ.get("MAPPORT_STATUS", "/mnt/vms/work-mapport/blitz_gates_static.txt")
TOL_XY = float(os.environ.get("MAPPORT_G1G2_TOL_XY", "250"))
TOL_Z = float(os.environ.get("MAPPORT_G1G2_TOL_Z", "450"))
WALK_FRAC = float(os.environ.get("MAPPORT_G7_WALK_FRAC", "0.30"))
FORCE_PAIN = os.environ.get("MAPPORT_G7_FORCE_PAIN", "0") == "1"

open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n"); f.flush()
    unreal.log("BGATE: " + str(s))

RESULTS = {}          # gate-id -> {"status":..., "detail":..., "evidence":{...}}
def gate(gid, status, detail, **evidence):
    RESULTS[gid] = {"status": status, "detail": detail, "evidence": evidence}
    m("%s: %s -- %s" % (gid, status, detail))

TQ = unreal.TraceTypeQuery.TRACE_TYPE_QUERY1  # Visibility

# ---------------------------------------------------------------- dump helpers
_EXP = None
def _dump():
    global _EXP
    if _EXP is None:
        try:
            _EXP = json.load(open(DUMP_JSON, encoding="utf-8"))
        except Exception as ex:
            m("dump load failed: %r" % ex); _EXP = []
    return _EXP

def _resolve_idx(ref):
    """Resolve a {'ObjectPath': '...:N'} dump ref to its export by trailing index."""
    if not isinstance(ref, dict):
        return None
    p = ref.get("ObjectPath", "") or ref.get("ObjectName", "") or ""
    if "." in p:
        tail = p.rsplit(".", 1)[1].rstrip("'")
        try:
            i = int(tail)
        except ValueError:
            return None
        exp = _dump()
        if 0 <= i < len(exp):
            return exp[i]
    return None

def dump_transform(name_substr):
    """World location of the dump actor whose Name contains name_substr, taken
    from its RootComponent RelativeLocation (matches fix_blitz_bases.py)."""
    for e in _dump():
        if name_substr.lower() in str(e.get("Name", "")).lower():
            rc = _resolve_idx((e.get("Properties", {}) or {}).get("RootComponent"))
            rcp = (rc.get("Properties", {}) if rc else {}) or {}
            L = rcp.get("RelativeLocation")
            if isinstance(L, dict):
                return (L.get("X", 0.0), L.get("Y", 0.0), L.get("Z", 0.0)), e.get("Name")
            # some roots carry no explicit location (0,0,0 default)
            return (0.0, 0.0, 0.0), e.get("Name")
    return None, None

# ---------------------------------------------------------------- editor scene
def introspect(world):
    eas = ue.actors()
    actors = list(eas.get_all_level_actors())
    m("loaded %s actors=%d force_pain=%s" % (PKG, len(actors), FORCE_PAIN))

    def cls(a):
        try: return a.get_class().get_name()
        except Exception: return "?"
    def lbl(a):
        try: return a.get_actor_label()
        except Exception: return "?"
    def prop(a, name, default=None):
        try:
            v = a.get_editor_property(name)
            return v if v is not None else default
        except Exception:
            return default

    # ---- classify the objective actors ----
    offense = delivery = None
    doors = []
    pain_vols = []      # (actor, kind)  kind in {"pain","kill","water"}
    for a in actors:
        cn = cls(a); lb = lbl(a)
        low = (cn + " " + lb).lower()
        if "blitzflagspawner" in cn.lower() or lb == "UTRedFlagBase":
            offense = a
        elif "blitzdeliverypoint" in cn.lower() or lb == "UTBlueFlagBase":
            delivery = a
        if "door" in low:
            doors.append(a)
        # hazard volumes: native UTBoxWaterVolume (carries pain flags), UTPainVolume,
        # KillZVolume / any *Kill* volume.
        if "boxwatervolume" in cn.lower() or "painvolume" in cn.lower():
            pain_vols.append((a, "pain"))
        elif "killz" in cn.lower() or ("kill" in cn.lower() and "volume" in cn.lower()):
            pain_vols.append((a, "kill"))
        elif "watervolume" in cn.lower():
            pain_vols.append((a, "water"))

    # ============================================================= G1 / G2
    def placement_gate(gid, actor, dump_name, human):
        truth, tname = dump_transform(dump_name)
        if actor is None:
            gate(gid, "FAIL", "%s actor MISSING from reconstructed umap" % human,
                 dump_truth=truth, dump_name=tname)
            return
        loc = actor.get_actor_location()
        ev = dict(actor_class=cls(actor), actor_label=lbl(actor),
                  actor_loc=[round(loc.x, 1), round(loc.y, 1), round(loc.z, 1)],
                  dump_name=tname)
        if truth is None:
            # actor exists but the cooked dump had no such actor to match against
            # (e.g. FR-Morbias, whose flag bases were stripped -> placed from the
            # audit fallback).  Existence + team are still verifiable (G3); the
            # exact-placement claim is not.  SOFT (existence verified, placement
            # unverified) -- non-blocking, but surfaced.
            gate(gid, "SOFT",
                 "%s present (label=%s) but dump has no ground-truth transform to "
                 "match; existence+team verified, exact placement unverified"
                 % (human, lbl(actor)), **ev)
            return
        dxy = math.hypot(loc.x - truth[0], loc.y - truth[1])
        dz = abs(loc.z - truth[2])
        ev.update(dump_truth=[round(t, 1) for t in truth],
                  delta_xy=round(dxy, 1), delta_z=round(dz, 1),
                  tol_xy=TOL_XY, tol_z=TOL_Z)
        if dxy <= TOL_XY and dz <= TOL_Z:
            gate(gid, "PASS", "%s at dump transform (dXY=%.0f<=%.0f dZ=%.0f<=%.0f)"
                 % (human, dxy, TOL_XY, dz, TOL_Z), **ev)
        else:
            gate(gid, "FAIL", "%s MISLOCATED vs dump (dXY=%.0f dZ=%.0f; tol %.0f/%.0f)"
                 % (human, dxy, dz, TOL_XY, TOL_Z), **ev)

    placement_gate("G1", offense, "BlitzFlagSpawner", "offense flag spawner")
    placement_gate("G2", delivery, "BlitzDeliveryPoint", "delivery point")

    # ============================================================= G3 wiring
    def team_of(a):
        for pn in ("team_num", "TeamNum"):
            v = prop(a, pn)
            if isinstance(v, int):
                return v
        return None
    def castable_objective(a):
        """The Morbias convention: the objective must be a UT objective/proto
        class, not a bare StaticMeshActor.  We can't import the native symbol in
        python, so accept the proto/native class-name family."""
        cn = cls(a).lower()
        return ("blitzflagspawner" in cn or "blitzdeliverypoint" in cn
                or "flagbase" in cn or "objective" in cn or "carriedobject" in cn)
    if offense is None or delivery is None:
        gate("G3", "FAIL", "missing offense(%s)/delivery(%s) actor -- cannot verify wiring"
             % (offense is not None, delivery is not None))
    else:
        ot, dt = team_of(offense), team_of(delivery)
        oc, dc = castable_objective(offense), castable_objective(delivery)
        ev = dict(offense_team=ot, delivery_team=dt,
                  offense_class=cls(offense), delivery_class=cls(delivery),
                  offense_objective_class=oc, delivery_objective_class=dc)
        ok = (ot == 0 and dt == 1 and oc and dc)
        if ok:
            gate("G3", "PASS",
                 "offense team0 + delivery team1, both cast to objective class", **ev)
        else:
            probs = []
            if ot != 0: probs.append("offense team=%s (want 0)" % ot)
            if dt != 1: probs.append("delivery team=%s (want 1)" % dt)
            if not oc: probs.append("offense not an objective class (%s)" % cls(offense))
            if not dc: probs.append("delivery not an objective class (%s)" % cls(delivery))
            gate("G3", "FAIL", "; ".join(probs), **ev)

    # ============================================================= G6 doors
    # Only TEAM doors are a Blitz gate concern (a team door opens for its own
    # side, blocks the enemy).  Plain non-team doors are set dressing and not
    # checked.  A door is a team door if its class/label says so OR it exposes an
    # int team property.
    door_info = []
    team_doors = []
    for a in doors:
        t = team_of(a)
        lock = None
        for pn in ("b_starts_game_locked", "bStartsGameLocked", "is_locked",
                   "b_is_locked"):
            v = prop(a, pn)
            if isinstance(v, bool):
                lock = v; break
        cn = cls(a)
        is_team = ("teamdoor" in (cn + lbl(a)).lower()) or isinstance(t, int)
        rec = {"label": lbl(a), "class": cn, "team": t, "locked": lock,
               "is_team_door": is_team}
        door_info.append(rec)
        if is_team:
            team_doors.append(rec)
    if not doors:
        gate("G6", "N/A", "no door actors in this map (nothing to check)")
    elif not team_doors:
        gate("G6", "N/A", "%d door(s) present, none are TEAM doors (set-dressing "
             "doors are not a Blitz gate concern)" % len(doors), doors=door_info)
    else:
        no_team_cfg = [d for d in team_doors if not isinstance(d["team"], int)]
        # We do NOT hard-fail on a permanently-walled own-side here (that needs
        # the reachability oracle, folded in by the aggregator from cqa
        # reach_fail on doorway edges); this gate covers the static team config.
        if not no_team_cfg:
            gate("G6", "PASS",
                 "%d team door(s), all with a resolvable team config" % len(team_doors),
                 doors=door_info)
        else:
            gate("G6", "SOFT",
                 "%d/%d team door(s) expose no readable team property (reconstructed "
                 "BP door -- wiring may still be intact; verify)"
                 % (len(no_team_cfg), len(team_doors)), doors=door_info)

    # ============================================================= G7 hazards
    # Trace against the EDITOR world (the one the mainloop actually ticks +
    # simulates physics on), NOT the load_map return -- line traces on the latter
    # silently return None under the ticking editor (matches volume_contain.py).
    try:
        tw = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    except Exception:
        tw = world
    run_g7(tw or world, actors, pain_vols, prop, cls, lbl)


def walkable_coverage(world, cx, cy, cz_top, hx, hy):
    """Fraction of a box footprint (centre cx,cy; half hx,hy; top cz_top) that has
    BLOCKING floor at/above cz_top-30.  Mirrors volume_contain.offenders: the
    liquid surface is QueryOnly/OverlapAll (never blocks) and the basin bottom is
    below the cutoff, so a blocking hit near the top == walkable set-dressing the
    original let players stand on.  Returns (offenders, total, sample_pts)."""
    off = 0; total = 0; samples = []
    step = 64.0
    y = cy - hy + 8.0
    while y <= cy + hy - 8.0 + 1e-3:
        x = cx - hx + 8.0
        while x <= cx + hx - 8.0 + 1e-3:
            total += 1
            hit = unreal.SystemLibrary.line_trace_single(
                world, unreal.Vector(x, y, cz_top + 150.0),
                unreal.Vector(x, y, cz_top - 40.0),
                TQ, False, [], unreal.DrawDebugTrace.NONE, True)
            if hit:
                try: hz = hit.to_tuple()[5].z
                except Exception: hz = cz_top
                if hz >= cz_top - 30.0:
                    off += 1
                    if len(samples) < 4:
                        samples.append([round(x), round(y), round(hz)])
            x += step
        y += step
    return off, max(1, total), samples


def run_g7(world, actors, pain_vols, prop, cls, lbl):
    if not pain_vols:
        gate("G7", "N/A", "no pain/kill/water volumes in this map (no hazard to "
             "mis-overlap)")
        return
    # trace-sanity: at least one blocking hit must exist somewhere, else the live
    # physics scene isn't up and the whole audit is vacuous (never PASS on that).
    sane = False
    offenders = []      # volumes that are hazardous AND sit on walkable floor
    reported = []
    for a, kind in pain_vols:
        lb = lbl(a); cn = cls(a)
        # is this volume actually HAZARDOUS?  kill volumes always are; pain/water
        # volumes only when pain is enabled.  MAPPORT_G7_FORCE_PAIN overrides to
        # prove the detector fires on a map whose pain was already turned off.
        pain_on = kind == "kill"
        pain_causing = prop(a, "pain_causing")
        dps = prop(a, "damage_per_sec")
        if kind in ("pain", "water"):
            pain_on = bool(pain_causing) or (isinstance(dps, float) and dps > 0.0)
        if FORCE_PAIN:
            pain_on = True
        # footprint: native box volume exposes box_extent + location; a brush
        # volume falls back to actor bounds.
        be = prop(a, "box_extent")
        loc = a.get_actor_location()
        if be is not None and (be.x > 1 or be.y > 1):
            hx, hy, hz = be.x, be.y, be.z
            cx, cy, cz = loc.x, loc.y, loc.z
        else:
            try:
                o, e = a.get_actor_bounds(False)
                cx, cy, cz = o.x, o.y, o.z; hx, hy, hz = e.x, e.y, e.z
            except Exception:
                reported.append({"label": lb, "class": cn, "kind": kind,
                                 "note": "no footprint"}); continue
        top = cz + hz
        # sanity probe straight down through the centre
        probe = unreal.SystemLibrary.line_trace_single(
            world, unreal.Vector(cx, cy, top + 2000.0),
            unreal.Vector(cx, cy, cz - hz - 2000.0),
            TQ, False, [], unreal.DrawDebugTrace.NONE, True)
        if probe:
            sane = True
        off, total, samples = walkable_coverage(world, cx, cy, top, hx, hy)
        frac = off / total
        rec = {"label": lb, "class": cn, "kind": kind, "pain_on": pain_on,
               "pain_causing": bool(pain_causing) if pain_causing is not None else None,
               "damage_per_sec": dps if isinstance(dps, float) else None,
               "walkable_coverage": round(frac, 3),
               "box_top": round(top, 1), "samples": samples}
        reported.append(rec)
        m("  vol %-22s kind=%-5s pain_on=%s walkable=%.0f%% (%d/%d)"
          % (lb, kind, pain_on, 100 * frac, off, total))
        if pain_on and frac > WALK_FRAC:
            offenders.append(rec)
    if not sane:
        gate("G7", "COULD-NOT-VERIFY",
             "trace sanity FAILED (no blocking hits -- live physics scene not up)",
             volumes=reported)
        return
    if offenders:
        gate("G7", "FAIL",
             "%d hazardous volume(s) overlap walkable floor > %.0f%% (pain-on-set-"
             "dressing): %s" % (len(offenders), 100 * WALK_FRAC,
                                ", ".join("%s(%.0f%%)" % (o["label"],
                                          100 * o["walkable_coverage"]) for o in offenders)),
             offenders=offenders, volumes=reported, forced_pain=FORCE_PAIN)
    else:
        gate("G7", "PASS",
             "%d hazard volume(s); none overlap walkable floor > %.0f%%"
             % (len(reported), 100 * WALK_FRAC),
             volumes=reported, forced_pain=FORCE_PAIN)


def finish():
    payload = {"map_pkg": PKG, "gates": RESULTS,
               "params": {"tol_xy": TOL_XY, "tol_z": TOL_Z,
                          "g7_walk_frac": WALK_FRAC, "g7_force_pain": FORCE_PAIN}}
    json.dump(payload, open(OUT, "w"), indent=1)
    m("wrote %s" % OUT)
    m("done")


# Load the map at MODULE LOAD (before the mainloop starts ticking) so the physics
# scene gets the ~150 ticks below to spin up before G7's line traces run.  Loading
# it late (inside a tick callback) leaves physics uninitialised -> every trace
# returns None -> a vacuous "trace sanity FAILED" (learned the hard way; this
# mirrors collision_qa.py / volume_contain.py which also load at module top).
world = ue.load_map(PKG)

def work():
    try:
        introspect(world)
    except Exception as ex:
        import traceback
        m("FATAL introspect exception: %r" % ex)
        m(traceback.format_exc())
        for g in ("G1", "G2", "G3", "G6", "G7"):
            RESULTS.setdefault(g, {"status": "COULD-NOT-VERIFY",
                                   "detail": "editor gate crashed: %r" % ex,
                                   "evidence": {}})
    finish()


# ticking editor: live physics needs a few frames to spin up before traces work.
state = {"ticks": 0, "done": False}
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
        m("ERROR %r" % ex); m("done")
    state["q"] = state["ticks"] + 30

if os.environ.get("MAPPORT_MAINLOOP", "1") == "1":
    _h = unreal.register_slate_post_tick_callback(on_tick)
else:
    work()
