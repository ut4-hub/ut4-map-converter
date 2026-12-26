#!/usr/bin/env python3
"""soundwave_scan.py PAK...: list the SoundWave assets a pak ships.

Why: a dedicated server reads a SoundWave through the non-streaming path (format container), a client cook writes it through the
streaming path.  The same file cannot satisfy both, so a map pak that ships its own SoundWave crashes the server at load
(see headless.py / the FR-Loh-IV case).  Output: `pak<TAB>count<TAB>first assets`.  Exit 3 when any pak ships one."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pakindex


def soundwaves(pak):
    files = pakindex.list_pak(pak); out = []
    size = os.path.getsize(pak)
    for k in sorted(files):
        if not k.endswith(".uasset"):
            continue
        d = pakindex.read_file(pak, k)
        if d and b"Default__SoundWave" in d[:65536]:        # the CDO import: the package exports a SoundWave
            out.append(k.split("Content/", 1)[-1][:-7])
    return out


if __name__ == "__main__":
    bad = 0
    for p in sys.argv[1:]:
        w = soundwaves(p); bad += bool(w)
        print("%s\t%d\t%s" % (os.path.basename(p), len(w), ",".join(w[:3])))
    sys.exit(3 if bad else 0)
