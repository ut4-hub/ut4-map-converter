#!/usr/bin/env python3
"""volume_client.py <client stdout.log>

Do the map's volumes exist for the cooked game?  A volume imported through T3D has no physics body until the convert's
volume step ran (rebuild_volumes.py); in the cooked map its BrushComponent then has BrushBodySetup = None and the volume
does nothing: blocking volumes do not block, team-safe / kill / pain / zone volumes never fire.  The client run lists them
with the console command `getall BrushComponent BrushBodySetup`; this reads that list and prints ONE line:

  VOLUME-CLIENT OK volumes=N dead=0
  VOLUME-CLIENT FAIL volumes=N dead=K UTGameVolume=8/8 BlockingVolume=29/29 ...     (dead/all per class)
  VOLUME-CLIENT UNKNOWN <why>                                                       (no list in the log; a row lost to a cut log line that no list has; lists that differ)

Exit 0 / 1 / 3.  Classes whose shape has no effect in the game are left out (IGNORE).
"""
import collections, re, sys
IGNORE = re.compile(r"^(Brush|ABrush|LightmassImportanceVolume|LightmassCharacterIndirectDetailVolume|NavMeshBoundsVolume|"
                    r"PrecomputedVisibility\w*|\w*PostProcess\w*|AudioVolume|CullDistanceVolume|LevelStreamingVolume|NavModifierVolume|"
                    r"VolumetricLightmapDensityVolume|DefaultPhysicsVolume|GroupActor|LevelBounds)$")
ROW = re.compile(r"\d+\) BrushComponent \S*?PersistentLevel\.([^.\s]+)\.\S*?BrushBodySetup = (\S*)")
def cls(actor):
    """the class part of an actor name: UTGameVolume2_0 / Recon_Vol_KillZVolume_1 / RESTORED_UTPainVolume_3 -> the ...Volume word"""
    a = re.sub(r"^(RESTORED_|Recon_Vol_|Recon_)", "", actor)
    m = re.match(r"[A-Za-z_]*?Volume(?=\d|_|$)", a)
    return m.group(0) if m else re.sub(r"[_\d]+$", "", a)
ROWN = re.compile(r"(?:^|[^\d])(\d+)\) BrushComponent \S*?PersistentLevel\.([^.\s]+)\.\S*?BrushBodySetup = (\S*)")
ROWU = re.compile(r"Level\.([^.\s]+)\.\S*?BrushBodySetup = (\S*)\s*$")    # a row that lost its start (number and the first letters of "PersistentLevel") to another thread's output
ROWV = re.compile(r"BrushBodySetup = /Script/\S*?PersistentLevel\.([^.\s]+)\.BrushComponent\d*\.\S*'\s*$")
def lists(text):
    """the console command's lists in the log, each: (highest running number + 1, {actor: has a body setup}, rows seen).  A new list starts when the running number goes down.
    A row whose line was cut (no number, or a value that is cut off) counts as a row of the list when its actor name and a complete value survived, else as a LOST row."""
    out = []; cur = None; last = -1
    for l in text.splitlines():
        if "CsvExecCommand" in l or "BrushBodySetup" not in l: continue
        m = ROWN.search(l)
        if m:
            n, a, v = int(m.group(1)), m.group(2), m.group(3)
            if cur is None or n <= last: cur = {"n": 0, "rows": {}, "lost": 0}; out.append(cur)
            last = n; cur["n"] = max(cur["n"], n + 1)
            if v == "None" or v.endswith("'"): cur["rows"][a] = v != "None"
            else: cur["lost"] += 1
            continue
        m = ROWU.search(l)
        if m and cur is not None and (m.group(2) == "None" or m.group(2).endswith("'")): cur["rows"][m.group(1)] = m.group(2) != "None"; cur["unnumbered"] = cur.get("unnumbered", 0) + 1; continue
        # a row cut before the actor name: a body setup that exists lives under the actor ("...PersistentLevel.<Actor>.BrushComponent0.BodySetup_0'"), so a complete value names it
        m = ROWV.search(l)
        if m and cur is not None: cur["rows"][m.group(1)] = True; cur["unnumbered"] = cur.get("unnumbered", 0) + 1
    return out
def main(path):
    try: text = open(path, errors="replace").read()
    except OSError as e: print("VOLUME-CLIENT UNKNOWN no log (%s)" % e.strerror); return 3
    ls = lists(text)
    if not ls or not any(L["rows"] for L in ls): print("VOLUME-CLIENT UNKNOWN the client listed no brush components"); return 3
    # The union of the lists by actor name must be complete: as many actors as the longest list has running numbers.  A row lost in one list (cut by another thread's log line) is
    # filled from the other list; a row lost in every list, lists that differ in their actors, or an actor that has a body setup in one list and none in another = UNKNOWN, never OK.
    seen = {}; conflict = []
    for L in ls:
        for a, ok in L["rows"].items():
            if a in seen and seen[a] != ok: conflict.append(a)
            seen[a] = ok if a not in seen else (seen[a] and ok)
    need = max(L["n"] for L in ls)
    if conflict: print("VOLUME-CLIENT UNKNOWN %d list(s): %s has a body setup in one list and none in another" % (len(ls), conflict[0])); return 3
    if len(seen) != need:
        print("VOLUME-CLIENT UNKNOWN %d list(s) of %s rows (running numbers): %d distinct volumes after the union (%s)" % (len(ls), "/".join(str(L["n"]) for L in ls), len(seen), "a row was lost in every list" if len(seen) < need else "the lists differ")); return 3
    allc, dead = collections.Counter(), collections.Counter()
    for a, ok in seen.items():
        c = cls(a)
        if IGNORE.match(c): continue
        allc[c] += 1; dead[c] += not ok
    n, k = sum(allc.values()), sum(dead.values())
    print(("VOLUME-CLIENT %s volumes=%d dead=%d %s" % ("FAIL" if k else "OK", n, k, " ".join("%s=%d/%d" % (c, dead[c], allc[c]) for c, _ in dead.most_common() if dead[c]))).strip())
    return 1 if k else 0
if __name__ == "__main__": sys.exit(main(sys.argv[1]))
