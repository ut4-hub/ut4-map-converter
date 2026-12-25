#!/usr/bin/env python3
"""volume_client.py <client stdout.log>

Do the map's volumes exist for the cooked game?  A volume imported through T3D has no physics body until the convert's
volume step ran (rebuild_volumes.py); in the cooked map its BrushComponent then has BrushBodySetup = None and the volume
does nothing: blocking volumes do not block, team-safe / kill / pain / zone volumes never fire.  The client run lists them
with the console command `getall BrushComponent BrushBodySetup`; this reads that list and prints ONE line:

  VOLUME-CLIENT OK volumes=N dead=0
  VOLUME-CLIENT FAIL volumes=N dead=K UTGameVolume=8/8 BlockingVolume=29/29 ...     (dead/all per class)
  VOLUME-CLIENT UNKNOWN <why>                                                       (no list in the log)

Exit 0 / 1 / 3.  Classes whose shape has no effect in the game are left out (IGNORE).
"""
import collections, re, sys
IGNORE = re.compile(r"^(Brush|ABrush|LightmassImportanceVolume|LightmassCharacterIndirectDetailVolume|NavMeshBoundsVolume|"
                    r"PrecomputedVisibility\w*|PostProcessVolume|AudioVolume|CullDistanceVolume|LevelStreamingVolume|NavModifierVolume|"
                    r"VolumetricLightmapDensityVolume|DefaultPhysicsVolume|GroupActor|LevelBounds)$")
ROW = re.compile(r"\d+\) BrushComponent \S*?PersistentLevel\.([^.\s]+)\.\S*?BrushBodySetup = (\S*)")
def cls(actor):
    """the class part of an actor name: UTGameVolume2_0 / Recon_Vol_KillZVolume_1 / RESTORED_UTPainVolume_3 -> the ...Volume word"""
    a = re.sub(r"^(RESTORED_|Recon_Vol_|Recon_)", "", actor)
    m = re.match(r"[A-Za-z_]*?Volume(?=\d|_|$)", a)
    return m.group(0) if m else re.sub(r"[_\d]+$", "", a)
def main(path):
    try: text = open(path, errors="replace").read()
    except OSError as e: print("VOLUME-CLIENT UNKNOWN no log (%s)" % e.strerror); return 3
    seen = {}
    for l in text.splitlines():
        if "CsvExecCommand" in l: continue
        m = ROW.search(l)
        if m: seen[m.group(1)] = m.group(2) not in ("None", "")
    if not seen: print("VOLUME-CLIENT UNKNOWN the client listed no brush components"); return 3
    allc, dead = collections.Counter(), collections.Counter()
    for a, ok in seen.items():
        c = cls(a)
        if IGNORE.match(c): continue
        allc[c] += 1; dead[c] += not ok
    n, k = sum(allc.values()), sum(dead.values())
    print(("VOLUME-CLIENT %s volumes=%d dead=%d %s" % ("FAIL" if k else "OK", n, k, " ".join("%s=%d/%d" % (c, dead[c], allc[c]) for c, _ in dead.most_common() if dead[c]))).strip())
    return 1 if k else 0
if __name__ == "__main__": sys.exit(main(sys.argv[1]))
