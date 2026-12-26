#!/usr/bin/env python3
"""cook_missing.py <cook log> <Content dir> [<map name>]: packages the cook called missing although their file is on disk.

COOK-MISSING-CHECK OK|FAIL n of m: the pak lacks n assets for a reason that is not the map's (a path cache that ignores case, a mount).
Packages that really have no file are the author's or stock references; the client check judges those.

A NAMED list of cosmetic-only kinds does not fail the check. They are counted and shown as cosmetic=n. A kind goes on the list only with
the evidence that the game needs nothing from it; nothing else is loosened:
  level-thumbnail   <dir>/Thumbnail_-_<anything>: the author's level summary picture (FR-Hill). import_gameplay.py relocates it into the
                    map namespace; the entry stays until that is proven on a full build.
  own-map-package   the author's original package of THIS map (basename = the map name, third argument, any case; FR-Hydrodam
                    .../Maps/hydrodam). The converted map is /Game/RecoveredMaps/<Map>; the old path is a leftover reference.
"""
import sys, re, os

def cosmetic(g, map_name=""):
    b = g.rsplit("/", 1)[-1]
    if b.startswith("Thumbnail_-_"):
        return "level-thumbnail"
    mn = map_name.lower()
    if mn and b.lower() in (mn, mn.replace("-", "_"), re.sub(r"^fr-", "", mn)):
        return "own-map-package"
    return None

def check(t, C, map_name=""):
    gone = sorted(set(re.findall(r"dependency on package /Game/(\S+) which does not exist", t)))
    on_disk = [g for g in gone if any(os.path.exists(os.path.join(C, g + e)) for e in (".uasset", ".umap"))]
    cos = [g for g in on_disk if cosmetic(g, map_name)]
    bad = [g for g in on_disk if not cosmetic(g, map_name)]
    return gone, bad, cos

if __name__ == "__main__":
    log, C = sys.argv[1:3]
    MAP = sys.argv[3] if len(sys.argv) > 3 else ""
    gone, bad, cos = check(open(log, encoding="utf-8", errors="replace").read(), C, MAP)
    print("COOK-MISSING-CHECK %s %d of %d packages called missing are on disk%s%s" % (
        "FAIL" if bad else "OK", len(bad), len(gone),
        ": " + " ".join(bad[:6]) if bad else "",
        "; cosmetic=%d (%s)" % (len(cos), " ".join("%s:%s" % (cosmetic(g, MAP), g.rsplit("/", 1)[-1]) for g in cos[:4])) if cos else ""))
