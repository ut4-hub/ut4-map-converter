#!/usr/bin/env python3
"""qa_findings.py <work dir> <Map>   (pure python, read-only)

The build's own QA as HOLDING findings.  The convert writes its verdicts into per-leg status files that no worker
reads (<Map>_cqa.txt, <Map>_patchnf.txt, <Map>_land.txt); a rebake does not repeat those legs.  This prints them as
status lines; buildwarn_lines.sh adds the FAIL ones to the findings of every build (fresh build and rebake alike), so
they reach claims/<Map>/buildwarn and the map is held.

  FLOORNODE-CHECK FAIL n of N author path nodes have no pawn floor: <name>(x,y,z) ...     (first 3 names)
      n = nodes_nofloor of the LAST collision QA run (collision_qa.py "ORIGINAL-WALKABLE oracle": the author's
      UTPathNode / reach-spec points, pawn sweep 150 above to 300 below).  When hole patches were placed and have
      been removed since (<Map>_holepatch_rm.txt newer than the patch run), the patched nodes count again.
      Reviewed case: claims/<Map>/acceptfloornodes (first line = reason; applied by batch59_check.sh).
  FLOORNODE-CHECK OK 0 of N author path nodes without pawn floor
  HOLEPATCH-CHECK FAIL k invisible HolePatch colliders in the map stand in for missing ground: (x,y) ...
      patch_nofloor.py's old behaviour (MAPPORT_HOLEPATCH=1), or a map built before the leg became report-only.
      They go with a re-convert (or patch_nofloor.py MAPPORT_HOLEPATCH=remove); a rebake from lights keeps them.
  LANDSCAPE-CHECK FAIL ...      import_landscape.py's verdict, repeated
  KILLZ-CHECK FAIL ...          auto_killz.py's verdict (<Map>_killz.txt), repeated
  BVHULL-CHECK FAIL ...         rebuild_bv_from_hulls.py's verdict (<Map>_bvh.txt), repeated
  AUTHORHULL-CHECK FAIL ...     spline_bodies.py: the hidden body made from a recovered mesh's author hull is not hit by a trace (not a spline)
  SPLINEBODY-CHECK FAIL ...     spline_bodies.py (<Map>_splinebodies.txt): a trace down the middle of an author body of a spline mesh component misses it
                                (no author spline data = NOT-JUDGED line in that file, no finding)
  BSP-MATERIAL-CHECK FAIL ...   rebuild_bsp_textured.py's verdict (<Map>_bsptex.txt): more than 2 % (MAPPORT_BSP_MATERIAL_FAIL_SHARE) of the polys that name an author
      material ended on the fallback material (the walls show one sandstone texture); every game type, CTF and DM too
  SUBLEVEL-CHECK FAIL n streaming sublevel(s) ...   the source World streams other levels (LevelStreaming* exports in <Map>-actors.json); the dumper
      and every leg read the PERSISTENT level only, so what those levels hold (landscape, meshes, BSP: FR-RuinCombat_FlagRun_Demo streams
      FR-Ruins_Landscape and its whole play area at z 14000-16000 is missing: 302 of 303 deaths were falls) is not in the map.
  START-SAFE-CHECK FAIL <start> in <volume> ...   start_safe_check.py (<Map>-actors.json, <Map>_rebuildvols.txt): a start inside a kill / pain volume that no team-safe
      volume of its own team covers with a strictly higher priority; VOLUME-BODIES samples=0 is only a WARN there
Nothing is printed for a map without these status files (a found-source map has no convert legs).
exit 0 always; the lines are the result.
"""
import os, re, sys

def last(path, pat):
    out = None
    try:
        for line in open(path, errors="ignore"):
            if re.search(pat, line):
                out = line.strip()
    except OSError:
        return None
    return out

SUBLEVEL_RE = re.compile(r'"Type": "(LevelStreaming\w*)"((?:(?!"Type":).){0,3000})')
WORLDASSET_RE = re.compile(r'"WorldAsset": "([^"]+)"')

def sublevels(path):
    """[(streaming class, world asset)] of the LevelStreaming* exports in the level dump (text scan: the dump is tens of MB)"""
    out = []
    try:
        with open(path, errors="ignore") as f:
            for mo in SUBLEVEL_RE.finditer(f.read()):
                wa = WORLDASSET_RE.search(mo.group(2))
                # "MergedSublevel" is written by merge_sublevels.py (extract stage) into every LevelStreaming export it merged
                if wa: out.append((mo.group(1), wa.group(1), '"MergedSublevel"' in mo.group(2)))
    except OSError:
        pass
    return out

def standin_share(W, M):
    """The stand-in share of a map's BSP, as a NOTE for the ready record and the release tool (never a hold): polys on the fallback (rebuild_bsp_textured.py,
    BSP-MATERIAL-CHECK) plus polys on materials that exist under the right name but with stand-in content (matstandin.py check ... bsp_polys=a/b).  The two sets
    cannot overlap (the fallback bucket is the grey fallback material, the matstandin ones are named author materials), so every poly counts once.  By polys, not by
    area.  Returns None when there is no bsptex status; from 5 percent 'some', from 76 percent 'many'."""
    bt = os.path.join(W, M + "_bsptex.txt")
    if not os.path.exists(bt):
        return None
    tot = fb = 0
    for l in open(bt, errors="ignore"):
        g = re.match(r"materials used=\d+ dropped-below-z=\d+ polys=(\d+)", l)
        if g and not tot: tot = int(g[1])
        g = re.match(r"BSP-MATERIAL-CHECK \w+ (\d+) of \d+ polys", l)
        if g: fb = int(g[1])
    if not tot:
        return None
    st = 0; ms = last(os.path.join(W, M + "_matstandin.txt"), r"MATERIAL-STANDIN-CHECK")
    g = re.search(r"bsp_polys=(\d+)/(\d+)", ms or "")
    if g: st = int(g[1])
    pct = 100.0 * min(tot, fb + st) / tot
    sent = "many walls and floors show a stand-in material." if pct >= 76.0 else ("some walls and floors show a stand-in material." if pct >= 5.0 else "")
    return {"pct": round(pct, 1), "polys": tot, "fallback_polys": fb, "stand_in_content_polys": st, "sentence": sent,
            "basis": "BSP polys (not area); fallback by name + stand-in content under the right name, each poly once"}


def findings(W, M):
    out = []
    p = lambda suffix: os.path.join(W, M + suffix)
    cqa, pnf, rm, land = p("_cqa.txt"), p("_patchnf.txt"), p("_holepatch_rm.txt"), p("_land.txt")
    # ---- hole patches in the map
    patched = []; placed = 0
    if os.path.exists(pnf):
        lines = [l.strip() for l in open(pnf, errors="ignore")]
        for l in lines:
            mo = re.match(r"patched \((-?\d+),\s*(-?\d+)\)", l)
            if mo: patched.append("(%s,%s)" % mo.groups())
            mo = re.match(r"placed (\d+) patches", l)
            if mo: placed = int(mo.group(1))
    # a status left over from an earlier convert of this map says nothing about the map as it is now: the patch leg
    # runs after the QA gate (<Map>_qa.txt, leg 15) of its own convert
    qa = p("_qa.txt")
    if placed and os.path.exists(qa) and os.path.getmtime(pnf) < os.path.getmtime(qa):
        placed = 0; patched = []
    removed = False
    if placed and os.path.exists(rm) and os.path.getmtime(rm) >= os.path.getmtime(pnf):
        r = re.match(r"HOLEPATCH removed=(\d+) saved=(\w+)", last(rm, r"^HOLEPATCH removed=\d+") or "")
        if r and int(r.group(1)) == 0:
            placed = 0; patched = []           # the removal leg looked: the map holds no patch
        elif r and r.group(2) == "True":
            removed = True; placed = int(r.group(1))
            if os.path.exists(cqa) and os.path.getmtime(cqa) > os.path.getmtime(rm):
                placed = 0; patched = []; removed = False      # the floor QA ran again after the removal (repair mode): it speaks for itself
    # ---- author path nodes without pawn floor
    q = last(cqa, r"^QA-COLLISION:") if os.path.exists(cqa) else None
    mo = re.search(r"nodes_nofloor=(\d+)/(\d+)", q or "")
    if mo:
        n, N = int(mo.group(1)), int(mo.group(2))
        names = []
        mh = re.search(r"nodes_hazard=(\d+) nodes_nosource=(\d+)", q)
        nhaz, nsrc = (int(mh.group(1)), int(mh.group(2))) if mh else (0, 0)
        extra = " (%d more in an author hazard volume: not counted)" % nhaz if nhaz else ""
        mp = re.search(r"nodes_placeholder=(\d+) nodes_air=(\d+)(?: nodes_solid=(\d+))?", q)
        if mp and (int(mp.group(1)) or int(mp.group(2)) or int(mp.group(3) or 0)):      # counted apart, never silently OK (source_floor.py)
            extra += " (placeholder z: %d, mid-air jump points: %d, inside the author's own solid: %d: counted apart, not tested as floor)" % (int(mp.group(1)), int(mp.group(2)), int(mp.group(3) or 0))
        for line in open(cqa, errors="ignore"):
            m2 = re.match(r"NODE-FAIL (\S+) \((-?\d+),\s*(-?\d+),\s*(-?\d+)\)", line)
            if m2: names.append("%s(%s,%s,%s)" % (m2.group(1).replace("UTPathNode_", "n"), m2.group(2), m2.group(3), m2.group(4)))
        if placed and removed:
            n += placed; names += ["patched%s" % c for c in patched]
            tail = " (%d of them carried a hole patch until it was removed; QA not repeated)" % placed
        else:
            tail = ""
        srcnames = []
        if nsrc:
            for line in open(cqa, errors="ignore"):
                m3 = re.match(r"NODE-NOSOURCE (\S+) \((-?\d+),\s*(-?\d+),\s*(-?\d+)\)", line)
                if m3: srcnames.append("%s(%s,%s,%s)" % (m3.group(1).replace("UTPathNode_", "n"), m3.group(2), m3.group(3), m3.group(4)))
        rv = p("_rebuildvols.txt")      # the volume bodies step of the same repair (rebake.sh [1b/7]): a check older than it saw volumes without bodies (FR-Cheops n362 on BlockingVolume3_3: 19 bodies at the check, 21 after)
        if n > 0 and os.path.exists(cqa) and os.path.exists(rv) and os.path.getmtime(cqa) < os.path.getmtime(rv):
            extra += " (STALE: this collision check ran before the volume bodies step of the same repair; repeat it: rebake.sh does so after [1b/7])"
        if n > 0:
            out.append("FLOORNODE-CHECK FAIL %d of %d author path nodes have no pawn floor: %s%s%s" % (n, N, " ".join(names[:3]), tail, extra))
        else:
            out.append("FLOORNODE-CHECK OK 0 of %d author path nodes without pawn floor%s" % (N, extra))
        if nsrc:      # the source has no floor there either: a human looks (FR-MiddlePoint 40 of 40); accept with claims/<Map>/acceptfloornodes
            out.append("FLOORNODE-NOSOURCE-CHECK FAIL %d of %d author path nodes have no floor in the source either (no BSP plane, landscape or mesh bounds under them) - needs a look: %s" % (nsrc, N, " ".join(srcnames[:3])))
    elif os.path.exists(cqa):
        out.append("FLOORNODE-CHECK NA %s_cqa.txt has no QA-COLLISION verdict line" % M)
    if placed and not removed:
        out.append("HOLEPATCH-CHECK FAIL %d invisible HolePatch colliders in the map stand in for missing ground: %s" % (placed, " ".join(patched[:2])))
    # ---- landscape leg
    l = last(land, r"^LANDSCAPE-CHECK") if os.path.exists(land) else None
    if l and l.startswith("LANDSCAPE-CHECK FAIL"):
        out.append(l[:300])
    # ---- kill height leg (auto_killz.py): a kill plane above a floor a player stands on.  The ready gate (ready_record.py
    # killz_gate) holds it too; here it also reaches claims/<Map>/buildwarn, so a repair or rebuild path that never calls the gate holds it.
    kz = p("_killz.txt")
    l = last(kz, r"^KILLZ-CHECK") if os.path.exists(kz) else None
    if l and l.startswith("KILLZ-CHECK FAIL"):
        out.append(l[:300])
    # ---- blocking volumes rebuilt from baked hulls (rebuild_bv_from_hulls.py): a hull that gave no faces has no collision
    bv = p("_bvh.txt")
    l = last(bv, r"^BVHULL-CHECK") if os.path.exists(bv) else None
    if l and l.startswith("BVHULL-CHECK FAIL"):
        out.append(l[:300])
    # ---- spline mesh bodies of the author (spline_bodies.py): a body the trace down its middle does not hit holds the pak
    sb = p("_splinebodies.txt")
    l = last(sb, r"^SPLINE-BODIES") if os.path.exists(sb) else None
    if l:
        mo = re.search(r"check failures=(\d+)", l)
        if mo and int(mo.group(1)) > 0:
            out.append("SPLINEBODY-CHECK FAIL %d spline body check(s) failed: %s" % (int(mo.group(1)), l[:200]))
    elif os.path.exists(sb) and not any(re.match(r"^done", x) for x in open(sb, errors="ignore")):
        out.append("SPLINEBODY-CHECK FAIL the spline_bodies leg did not finish (see %s_splinebodies.log)" % M)
    # ---- the author's hulls of recovered meshes (spline_bodies.py, AUTHOR-HULLS line): a body the trace does not hit holds the pak
    l = last(sb, r"^AUTHOR-HULLS ") if os.path.exists(sb) else None
    mo = re.search(r"check failures=(\d+)", l) if l else None
    if mo and int(mo.group(1)) > 0:
        first = last(sb, r"^AUTHOR-HULL-CHECK FAIL") or ""
        out.append("AUTHORHULL-CHECK FAIL %d author collision hull(s) of recovered meshes not hit, e.g. %s" % (int(mo.group(1)), first[23:160]))
    # ---- the BSP shell lost polys on the way (rebuild_bsp_textured.py: BSP-CHECK FAIL)
    bt = p("_bsptex.txt")
    l = last(bt, r"^BSP-CHECK") if os.path.exists(bt) else None
    if l and l.startswith("BSP-CHECK FAIL"):
        out.append(l[:300])
    # ---- the BSP walls show the fallback material instead of the author's (rebuild_bsp_textured.py: BSP-MATERIAL-CHECK FAIL, more than 2 % of the polys that name an author material)
    l = last(bt, r"^BSP-MATERIAL-CHECK") if os.path.exists(bt) else None
    if l and l.startswith("BSP-MATERIAL-CHECK FAIL"):
        out.append(l[:300])
    # ---- a visible mesh without a material slot (floor_check.py SLOT-CHECK): the terrain draws as the grey-blue default checkerboard
    fc = p("_floorcheck.txt")
    l = last(fc, r"^SLOT-CHECK") if os.path.exists(fc) else None
    if l and l.startswith("SLOT-CHECK FAIL"):
        out.append(l[:300])
    # ---- trigger doors left shut or blocked after the repair (open_trigger_doors.py: DOORS-CHECK FAIL)
    dd = p("_doors.txt")
    l = last(dd, r"^DOORS-CHECK") if os.path.exists(dd) else None
    if l and l.startswith("DOORS-CHECK FAIL"):
        out.append(l[:300])
    # ---- a StaticMeshActor without a mesh stays invisible (floor_check.py NOMESH-CHECK, run at the end of the build; 14 fans of FR-Flux_UT4, 6 rocks of the published FR-FaceClassic-v04)
    l = last(fc, r"^NOMESH-CHECK") if os.path.exists(fc) else None
    if l and l.startswith("NOMESH-CHECK FAIL"):
        out.append(l[:300])
    # ---- streaming sublevels: not dumped, not converted
    sl = [x for x in sublevels(p("-actors.json")) if not x[2]]          # merged ones are in the map (merge_sublevels.py)
    if sl:
        out.append("SUBLEVEL-CHECK FAIL %d streaming sublevel(s) of the source are not in the map (only the persistent level is converted): %s" % (len(sl), " ".join(a.rsplit("/", 1)[-1].split(".")[0] for _, a, _m in sl[:3])))
    # ---- a start inside a kill / pain volume without a team-safe volume of its team above it (start_safe_check.py: FR-BrokenStreet's red rooms inside the kill slab)
    try:
        if os.path.exists(p("-actors.json")):
            import json, start_safe_check as ssc
            rv = p("_rebuildvols.txt")
            lvl, ls = ssc.check(json.load(open(p("-actors.json"), encoding="utf-8")), open(rv, errors="ignore").read() if os.path.exists(rv) else "")
            if lvl == "FAIL":
                out.append(ssc.summary(ls)[:400])
    except Exception as ex:
        out.append("START-SAFE-CHECK FAIL the check could not run: %r" % (ex,))
    return [s.replace(";", ",") for s in out]      # ';' separates findings in claims/<Map>/buildwarn

if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.stderr.write("usage: qa_findings.py <work dir> <Map>\n"); sys.exit(2)
    for s in findings(sys.argv[1], sys.argv[2]):
        print(s)
