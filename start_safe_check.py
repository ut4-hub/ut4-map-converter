#!/usr/bin/env python3
"""start_safe_check.py <Map-actors.json> [<Map>_rebuildvols.txt]   (pure python, read-only, offline from the author's dump)

START-SAFE-CHECK: a player start that lies inside a kill or pain volume must be saved by a team-safe volume.

FR-BrokenStreet: the author's red start rooms (5 UTTeamPlayerStarts) lie inside the author's big KillZVolume_1 box and are saved only by the red
team-safe volume UTGameVolume11.  A pawn is in ONE physics volume (the one with the strictly highest priority), so the start is safe only when
a team-safe volume of the start's OWN team covers it and out-ranks the kill / pain volume.  Per start inside a kill / pain volume (every part of the
author's exact convex parts, volume_parts.in_parts, tolerance 1 uu) there must be a UTGameVolume with
  - bIsTeamSafeVolume and TeamIndex == the start's TeamNum (a start without team: any team),
  - the start inside its exact parts,
  - a hull in the dump (without parts our pipeline builds no body for it),
  - a priority STRICTLY above the hazard's.  The priority counts as the build sets it: volume_priority.plan() (rebuild_volumes.py raises a team volume to
    kill + 1 where the starts lie in both); a priority the build does not raise stays the author's.
Hazards: classes containing KillZ, and UTPainVolume / PainCausingVolume with DamagePerSec > 0 (and bPainCausing not False).  Flag bases and other
spawns are not judged (only PlayerStart classes).

BODY: "VOLUME-BODIES samples=0" is NOT proof of a missing body (the probe samples flat top faces of pawn-blocking BlockingVolumes only; kill, pain and
team volumes with samples=0 work in the editor overlap test and the client).  So the guard defines the body on the dump (a hull for the safe volume)
and reads the build's status only for what is reliable: VOLUME-BODIES FAIL and VOLUME-PRIORITY-CHECK FAIL fail when a start depends on them;
samples=0 is a WARN ("unsure"), never a FAIL.

Output lines:  START-SAFE-CHECK FAIL <start> in <volume> ...   (one per start and hazard, exit 1)
               START-SAFE-CHECK WARN ...  /  START-SAFE-CHECK OK starts=N in_hazard=k
"""
import json, re, sys
import volume_parts as VP
import volume_priority as vpri
import killz_rule as kr

TOL = 1.0


def _is_hazard(e):
    t = e.get("Type") or ""
    P = e.get("Properties") or {}
    if "KillZ" in t:
        return True
    if t in ("UTPainVolume", "PainCausingVolume"):
        d = P.get("DamagePerSec")
        return isinstance(d, (int, float)) and d > 0 and P.get("bPainCausing") is not False
    return False


def world_parts(exports, e):
    """(planes, location, rotation) of the author's exact convex parts of a volume, or None without a hull"""
    bc = kr._ref(exports, (e.get("Properties") or {}).get("BrushComponent")) or {}
    bp = bc.get("Properties") or {}
    L, S, R = bp.get("RelativeLocation") or {}, bp.get("RelativeScale3D") or {}, bp.get("RelativeRotation") or {}
    bs = kr._ref(exports, bp.get("BrushBodySetup")) or {}
    parts = []
    for ce in (((bs.get("Properties") or {}).get("AggGeom") or {}).get("ConvexElems") or []):
        pts = [(float(v.get("X", 0)) * S.get("X", 1.0), float(v.get("Y", 0)) * S.get("Y", 1.0), float(v.get("Z", 0)) * S.get("Z", 1.0))
               for v in (ce.get("VertexData") or [])]
        if len(pts) >= 4:
            parts.append(pts)
    pl = VP.planes_of(parts) if parts else []
    if not pl:
        return None
    return (pl, (L.get("X", 0.0), L.get("Y", 0.0), L.get("Z", 0.0)), (R.get("Pitch", 0.0), R.get("Yaw", 0.0), R.get("Roll", 0.0)))


def _in(wp, pt):
    return VP.in_parts(wp[0], wp[1], wp[2], pt, TOL)


def _team(e):
    """TeamNum of a start; None = a start without a team (PlayerStart): any team's safe volume will do"""
    if (e.get("Type") or "") == "PlayerStart":
        return None
    v = (e.get("Properties") or {}).get("TeamNum", 0)
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def check(exports, status_text="", planned=None):
    """-> (level, [lines]); level FAIL | WARN | OK.  planned = {volume: priority the build sets}; default volume_priority.plan(exports)."""
    if planned is None:
        try:
            planned = {c["volume"]: c["new"] for c in vpri.plan(exports)}
        except Exception:
            planned = {}
    lv = [e for e in exports if e.get("Outer") == "PersistentLevel"]
    pos = vpri.starts(exports)
    steam = {e["Name"]: _team(e) for e in lv if "PlayerStart" in (e.get("Type") or "")}
    hz = [(e, world_parts(exports, e)) for e in lv if _is_hazard(e)]
    hz = [(e, wp) for e, wp in hz if wp]
    safe = [(e, world_parts(exports, e)) for e in lv if e.get("Type") == "UTGameVolume" and (e.get("Properties") or {}).get("bIsTeamSafeVolume")]
    fails, n_in = [], 0
    for sn in sorted(pos):
        p = pos[sn]
        t = steam.get(sn)
        for he, hwp in hz:
            if not _in(hwp, p):
                continue
            n_in += 1
            hp = vpri._prio(he)
            why, ok = [], False
            for ge, gwp in safe:
                gt = int((ge.get("Properties") or {}).get("TeamIndex", 0) or 0)
                if t is not None and gt != t:
                    if gwp and _in(gwp, p):
                        why.append("%s covers it but is team %d (start team %d)" % (ge["Name"], gt, t))
                    continue
                if gwp is None:
                    why.append("%s has no hull in the dump (no body)" % ge["Name"]); continue
                if not _in(gwp, p):
                    continue
                gp = planned.get(ge["Name"], vpri._prio(ge))
                if gp > hp:
                    ok = True; break
                why.append("%s covers it but priority %d is not above %d" % (ge["Name"], gp, hp))
            if not ok:
                fails.append("START-SAFE-CHECK FAIL %s in %s (team %s, at %.0f,%.0f,%.0f): %s" % (
                    sn, he["Name"], "-" if t is None else t, p[0], p[1], p[2],
                    "; ".join(why) or "no team-safe volume of its team covers it"))
    warns = []
    if n_in:
        for pat, what in ((r"^VOLUME-BODIES FAIL", "VOLUME-BODIES FAIL"), (r"^VOLUME-PRIORITY-CHECK FAIL", "VOLUME-PRIORITY-CHECK FAIL")):
            if re.search(pat, status_text or "", re.M):
                fails.append("START-SAFE-CHECK FAIL %d start(s) lie inside a kill / pain volume and the build reports %s" % (n_in, what))
        if re.search(r"^VOLUME-BODIES \w+ .*samples=0\b", status_text or "", re.M):
            warns.append("START-SAFE-CHECK WARN %d start(s) inside a kill / pain volume; VOLUME-BODIES samples=0 does not prove a body either way (the probe covers BlockingVolume tops only): the body is judged on the author's hull" % n_in)
    if fails:
        return "FAIL", fails
    if warns:
        return "WARN", warns
    return "OK", ["START-SAFE-CHECK OK starts=%d in_hazard=%d" % (len(pos), n_in)]


def summary(lines):
    """one line for the buildwarn / status (the first finding and how many more)"""
    f = [l for l in lines if l.startswith("START-SAFE-CHECK FAIL")]
    if not f:
        return lines[0]
    return f[0] + (" (+%d more)" % (len(f) - 1) if len(f) > 1 else "")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.stderr.write(__doc__.split("\n")[0] + "\n"); sys.exit(2)
    ex = json.load(open(sys.argv[1], encoding="utf-8"))
    st = open(sys.argv[2], errors="ignore").read() if len(sys.argv) > 2 else ""
    lvl, out = check(ex, st)
    for l in out:
        print(l)
    sys.exit(1 if lvl == "FAIL" else 0)
