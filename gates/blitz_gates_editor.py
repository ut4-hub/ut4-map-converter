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
                          G1/G2/G3: objectives are found BY CLASS in the dump and the map (blitz_objectives.py; the
                          author's actor names are free) and COUNTED (a second spawner / delivery point the source
                          does not have FAILS); on a map that is not Flag Run they are N/A
  C1 ctf-bases            CTF maps only: exactly one red + one blue flag base by class (or as many as the source has)
  C2 ctf-bases-on-nav     CTF maps only: every flag base has a nav poly under it (nav_probe.py's extent)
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
import unreal, os, json, math, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import blitz_objectives as bo
import mapsrc_truth as mst
import gate_helpers as gh

PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-ChocolateFactory")
# Flag Run gates (G1/G2/G3) apply to Flag Run maps only; a CTF map gets C1/C2 instead (MAPPORT_GAMETYPE, else name prefix)
GAME = bo.game_type(PKG.rsplit("/", 1)[-1], os.environ.get("MAPPORT_GAMETYPE") or None)
DUMP_JSON = os.environ.get("MAPPORT_JSON", "")
AUTH = mst.load(mst.mapsrc_json(PKG.rsplit("/", 1)[-1]))     # the author's flag/delivery/door data from mapsrc, or None
OUT = os.environ.get("MAPPORT_GATES_OUT",
                     (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/blitz_gates_static.json")
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/blitz_gates_static.txt")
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
    live_obj = {"spawner": [], "delivery": []}; live_bases = {"red": [], "blue": []}
    doors = []
    pain_vols = []      # (actor, kind)  kind in {"pain","kill","water"}
    for a in actors:
        cn = cls(a); lb = lbl(a)
        low = (cn + " " + lb).lower()
        k = bo.kind_of_class(cn)
        if k:
            live_obj[k].append(a)
        elif bo.base_kind_of_class(cn):
            team = a.get_editor_property("team_num") if cn.startswith("BP_CTFFlagBase") else None
            live_bases[bo.base_kind_of_class(cn, team)].append(a)
        if mst.is_door_actor(cn, lb)[0]:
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
    try:
        truth = bo.objectives(_dump())
    except Exception as ex:
        m("dump objectives: %r" % (ex,)); truth = {"spawner": [], "delivery": []}
    def placement_gate(gid, kind, human):
        src, liv = truth[kind], live_obj[kind]
        ev = dict(source=[dict(name=t["name"], cls=t["class"], loc=[round(x, 1) for x in t["loc"]]) for t in src],
                  live=[dict(label=lbl(a), cls=cls(a), loc=[round(a.get_actor_location().x, 1), round(a.get_actor_location().y, 1),
                                                            round(a.get_actor_location().z, 1)]) for a in liv],
                  tol_xy=TOL_XY, tol_z=TOL_Z)
        if not liv:
            gate(gid, "FAIL", "%s actor MISSING from reconstructed umap" % human, **ev); return
        if not src and AUTH is not None:
            a_locs = AUTH["flag" if kind == "spawner" else "delivery"]
            st, txt = mst.compare_points(a_locs, [[x["loc"][0], x["loc"][1], x["loc"][2]] for x in ev["live"]], TOL_XY, TOL_Z, human)
            if st != "SOFT":
                ev["source"] = "mapsrc"; ev["author"] = [[round(v, 1) for v in a] for a in a_locs if a]
                gate(gid, st, txt, **ev); return
        if not src:
            # the dump has no such actor BY CLASS (e.g. FR-Morbias, whose flag bases were stripped): existence + team
            # are still verifiable (G3); the placement is not.
            gate(gid, "SOFT", "%s present (%d) but the dump has no %s by class to match; existence+team verified, "
                 "exact placement unverified" % (human, len(liv), human), **ev); return
        if len(liv) != len(src):
            gate(gid, "FAIL", "%d %s actor(s) in the map, the source has %d" % (len(liv), human, len(src)), **ev); return
        worst = None; used = set()
        for t in src:
            best = None
            for i, a in enumerate(liv):
                if i in used: continue
                l = a.get_actor_location(); dxy = math.hypot(l.x - t["loc"][0], l.y - t["loc"][1]); dz = abs(l.z - t["loc"][2])
                if best is None or dxy + dz < best[0] + best[1]: best = (dxy, dz, i)
            used.add(best[2])
            if worst is None or best[0] + best[1] > worst[0] + worst[1]: worst = best
        ev.update(delta_xy=round(worst[0], 1), delta_z=round(worst[1], 1))
        if worst[0] <= TOL_XY and worst[1] <= TOL_Z:
            gate(gid, "PASS", "%d %s at the dump transform (dXY=%.0f<=%.0f dZ=%.0f<=%.0f)"
                 % (len(liv), human, worst[0], TOL_XY, worst[1], TOL_Z), **ev)
        else:
            gate(gid, "FAIL", "%s MISLOCATED vs dump (dXY=%.0f dZ=%.0f; tol %.0f/%.0f)"
                 % (human, worst[0], worst[1], TOL_XY, TOL_Z), **ev)

    if GAME == "FR":
        placement_gate("G1", "spawner", "offense flag spawner")
        placement_gate("G2", "delivery", "delivery point")
        offense = live_obj["spawner"][0] if live_obj["spawner"] else None
        delivery = live_obj["delivery"][0] if live_obj["delivery"] else None
    else:
        for g in ("G1", "G2", "G3"):
            gate(g, "N/A", "not Flag Run (game type %s)" % GAME)
    if GAME == "CTF":
        try:
            fb = bo.flag_bases(_dump()); n_src = {k: len(v) for k, v in fb.items()}
        except Exception:
            n_src = None
        ext = unreal.Vector(150.0, 150.0, 250.0); on = 0; rows = []
        for k in ("red", "blue"):
            for a in live_bases[k]:
                l = a.get_actor_location()
                try:
                    r = unreal.NavigationSystemV1.project_point_to_navigation(world, l, None, None, ext)
                    hit = (bool(r[0]) if isinstance(r, tuple) else (r is not None and r is not False))
                except Exception:
                    hit = False
                on += 1 if hit else 0
                rows.append(dict(team=k, label=lbl(a), cls=cls(a), loc=[round(l.x, 1), round(l.y, 1), round(l.z, 1)], on_nav=hit))
        n = {k: len(v) for k, v in live_bases.items()}
        ok1, why1 = bo.ctf_verdict(n_src, n, n["red"] + n["blue"])       # counts alone
        gate("C1", "PASS" if ok1 else "FAIL", "flag bases " + re.sub(r" on_nav=\d+/\d+", "", why1), bases=rows, source=n_src)
        if not rows:
            gate("C2", "FAIL", "no flag base to project onto the nav mesh")
        else:
            gate("C2", "PASS" if on == len(rows) else "FAIL", "flag bases on the nav mesh: %d/%d" % (on, len(rows)), bases=rows)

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
    if GAME != "FR":
        pass
    elif offense is None or delivery is None:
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
    def door_team(a):
        """BP_TeamDoor's team is the enum property MyTeam (my_team in python): RED 0, BLUE 1.  team_num never exists on a door, so every door read 'team: None'
        (2026-12-26): a gate that cannot read the value cannot tell a lost one from a set one."""
        v = prop(a, "my_team")
        if v is None:
            return team_of(a)
        try: return int(v.value)
        except Exception: pass
        sv = str(v).upper()
        return 1 if "BLUE" in sv or "ENUMERATOR1" in sv else 0 if ("RED" in sv or "ENUMERATOR0" in sv) else None
    for a in doors:
        t = door_team(a)
        lock = None
        for pn in ("b_starts_game_locked", "bStartsGameLocked", "is_locked",
                   "b_is_locked"):
            v = prop(a, pn)
            if isinstance(v, bool):
                lock = v; break
        cn = cls(a)
        is_team = mst.is_door_actor(cn, lbl(a), isinstance(t, int))[1]
        try:
            _l = a.get_actor_location(); _loc = [_l.x, _l.y, _l.z]
        except Exception:
            _loc = None
        rec = {"label": lbl(a), "class": cn, "team": t, "locked": lock,
               "is_team_door": is_team, "loc": _loc and [round(v, 1) for v in _loc]}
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
            st6, tx6 = (mst.compare_doors(AUTH["doors"], team_doors) if AUTH is not None else ("SOFT", ""))
            if AUTH is not None and AUTH["doors"] and st6 != "SOFT" or (AUTH is not None and AUTH["doors"] and tx6 and "tight limit" in tx6):
                gate("G6", st6, tx6, doors=door_info, source="mapsrc")
            else:
                gate("G6", "SOFT",
                     "%d/%d team door(s) expose no readable team property (reconstructed "
                     "BP door -- wiring may still be intact; verify)%s"
                     % (len(no_team_cfg), len(team_doors), (" -- mapsrc: " + tx6) if tx6 else ""), doors=door_info)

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


_OBJ_Q = None
def author_match(a, label, dps, entry_pain):
    """volume_parts.hazard_as_original for one of our volumes against the dump's volume of the same name (the Recon_Vol_ / RESTORED_ prefix is ours)"""
    global _OBJ_Q
    try:
        import volume_parts as VP
        if _OBJ_Q is None:
            _OBJ_Q = [v for v in (getattr(unreal.ObjectTypeQuery, "OBJECT_TYPE_QUERY%d" % i, None) for i in range(1, 33)) if isinstance(v, unreal.ObjectTypeQuery)]
        nm = label
        for pre in ("Recon_Vol_", "RESTORED_"):
            if nm.startswith(pre): nm = nm[len(pre):]
        au = VP.author_volume(_dump(), nm)
        tw = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
        path = a.get_path_name()
        def inside(p):
            got = unreal.SystemLibrary.sphere_overlap_actors(tw, unreal.Vector(*p), 2.0, _OBJ_Q, unreal.Volume, [])
            if isinstance(got, tuple): got = got[-1]
            return any(g.get_path_name() == path for g in (got or []))
        o, e = a.get_actor_bounds(False)
        return VP.hazard_as_original(au, ((o.x, o.y, o.z), (e.x, e.y, e.z)), inside, dps if isinstance(dps, float) else None, entry_pain)
    except Exception as ex:
        return False, "author check failed: %r" % (ex,)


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
            # a pain volume that deals no damage per second is harmless whatever its pain flag says (FR-U-Party: the reconstructed UTWaterVolumes are
            # UTPainVolumes with pain_causing set and damage_per_sec 0.0 = pools; G7 held the map for "pain on set dressing" on that flag alone)
            pain_on = (dps > 0.0) if isinstance(dps, float) else bool(pain_causing)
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
        off, total, samples = walkable_coverage(world, cx, cy, top, hx, hy)
        if gh.physics_seen(probe, off):
            sane = True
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
            # as in the original: the author's volume of the same name lies on that floor too and ours is inside it, with the author's damage and state
            ok_, why_ = author_match(a, lb, dps, prop(a, "entry_pain"))
            rec["author_match"] = why_
            if ok_:
                rec["as_in_the_original"] = True
                m("  vol %s: walkable %.0f%% but as in the original (%s)" % (lb, 100 * frac, why_))
            else:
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
    try:
        import collision_fingerprint as _cf
        _fp = _cf.fingerprint(_cf.collect(unreal, list(ue.actors().get_all_level_actors())))
    except Exception as ex:
        m("collision fingerprint not made: %r" % (ex,)); _fp = None
    payload = {"map_pkg": PKG, "gates": RESULTS, "collision_fp": _fp,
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
        for g in ("G1", "G2", "G3", "G6", "G7") + (("C1", "C2") if GAME == "CTF" else ()):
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
