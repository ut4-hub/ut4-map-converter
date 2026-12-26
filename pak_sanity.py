#!/usr/bin/env python3
"""pak_sanity.py <pak> --linux <linux pak or -> [--linux-size BYTES] [--reason TEXT]
The publish check for a Windows or Mac map pak (publish-win.sh, publish_ready.sh): exit 0 = fine (one line "OK ..."); exit 1 = REFUSE (one line says why, naming the pak).  Refuses a pak that
  - cannot be read (not a pak, an index this reader does not know): never published on a guess,
  - has no .umap,
  - has no BuiltData file (name contains _BuiltData) although the Linux pak has one,
  - is under 50 % of the Linux pak's size without a reason (--reason gives a written one: platform paks may legitimately be smaller).
The Linux pak is read from a file (--linux) or only its size is given (--linux-size) plus --linux-has-builtdata.  FR-Heist+ Windows was public with 500 bytes and one entry (2026-12-26)."""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pak_list
a = argparse.ArgumentParser(); a.add_argument("pak"); a.add_argument("--linux", default="-"); a.add_argument("--linux-size", type=int, default=0)
a.add_argument("--linux-has-builtdata", action="store_true"); a.add_argument("--reason", default="")
o = a.parse_args(); name = os.path.basename(o.pak)
def refuse(t): print("REFUSE %s: %s" % (name, t)); sys.exit(1)
try: e = pak_list.entries(o.pak)
except (pak_list.PakError, OSError, ValueError, IndexError, __import__("struct").error) as x: refuse("cannot read the pak (%s)" % x)
if not any(n.endswith(".umap") for n in e): refuse("no .umap among its %d entries" % len(e))
lin_bd = o.linux_has_builtdata; lsize = o.linux_size
if o.linux != "-":
    try: le = pak_list.entries(o.linux); lin_bd = lin_bd or any("_builtdata" in n for n in le); lsize = lsize or os.path.getsize(o.linux)
    except (pak_list.PakError, OSError, ValueError, IndexError, __import__("struct").error) as x: refuse("cannot read the Linux pak to compare (%s)" % x)
if lin_bd and not any("_builtdata" in n for n in e): refuse("no BuiltData although the Linux pak has it (lighting would be missing)")
size = os.path.getsize(o.pak)
if lsize and size < 0.5 * lsize and not o.reason.strip(): refuse("%d bytes is under 50%% of the Linux pak's %d bytes and no reason is given" % (size, lsize))
print("OK %s: %d entries, %d bytes" % (name, len(e), size))
