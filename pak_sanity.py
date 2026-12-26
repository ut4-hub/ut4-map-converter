#!/usr/bin/env python3
"""pak_sanity.py <pak> --linux <linux pak or -> [--linux-size BYTES] [--reason TEXT]
The publish check for a Windows or Mac map pak (publish-win.sh, publish_ready.sh): exit 0 = fine (one line "OK ..."); exit 1 = REFUSE (one line says why, naming the pak).  Refuses a pak that
  - cannot be read (not a pak, an index this reader does not know): never published on a guess,
  - has no .umap,
  - has no BuiltData file (name contains _BuiltData) although the Linux pak has one,
  - lacks a package (.uasset/.umap) that the Linux pak has and the original game does not (--stock or PAK_SANITY_STOCK: pristine sums, "<path>\\t<sha256>"): floors and walls of FR-Aquarium
    were missing on Windows and Mac for that reason (2026-12-26); without the list such packages are only reported (NOTE),
  - is under 50 % of the Linux pak's size without a reason (--reason gives a written one: platform paks may legitimately be smaller).
The Linux pak is read from a file (--linux) or only its size is given (--linux-size) plus --linux-has-builtdata.  FR-Heist+ Windows was public with 500 bytes and one entry (2026-12-26)."""
import argparse, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pak_list
a = argparse.ArgumentParser(); a.add_argument("pak"); a.add_argument("--linux", default="-"); a.add_argument("--linux-size", type=int, default=0)
a.add_argument("--linux-has-builtdata", action="store_true"); a.add_argument("--reason", default=""); a.add_argument("--stock", default=os.environ.get("PAK_SANITY_STOCK", ""))
o = a.parse_args(); name = os.path.basename(o.pak)
def refuse(t): print("REFUSE %s: %s" % (name, t)); sys.exit(1)
try: e = pak_list.entries(o.pak)
except (pak_list.PakError, OSError, ValueError, IndexError, __import__("struct").error) as x: refuse("cannot read the pak (%s)" % x)
if not any(n.endswith(".umap") for n in e): refuse("no .umap among its %d entries" % len(e))
lin_bd = o.linux_has_builtdata; lsize = o.linux_size; le = []; note = ""
if o.linux != "-":
    try: le = pak_list.entries(o.linux); lin_bd = lin_bd or any("_builtdata" in n for n in le); lsize = lsize or os.path.getsize(o.linux)
    except (pak_list.PakError, OSError, ValueError, IndexError, __import__("struct").error) as x: refuse("cannot read the Linux pak to compare (%s)" % x)
if lin_bd and not any("_builtdata" in n for n in e): refuse("no BuiltData although the Linux pak has it (lighting would be missing)")
C = "unrealtournament/content/"
def own(names): return {n[n.index(C) + len(C):].rsplit(".", 1)[0] for n in names if C in n and n.endswith((".uasset", ".umap"))}
lack = sorted(own(le) - own(e))
if lack:
    try: stock = {l.split("\t")[0].rsplit(".", 1)[0].lower() for l in open(o.stock, encoding="utf-8") if "\t" in l} if o.stock else set()
    except OSError: stock = set()
    if stock:
        lack = [x for x in lack if x not in stock]
        # the converter's own replacement materials (they lie in the hand-off; a platform cook that does not use one leaves it out): looks at most, told and not refused
        soft = [x for x in lack if x.startswith("recoveredmaps/matfix/") or re.match(r"recoveredmaps/m_recovered[a-z]*$", x)]; lack = [x for x in lack if x not in soft]
        if soft: note = "; NOTE %d replacement material(s) of the converter are only in the Linux pak: %s" % (len(soft), ", ".join(os.path.basename(x) for x in soft[:3]))
        if lack: refuse("%d package(s) of the map are missing that the Linux pak has, e.g. %s" % (len(lack), ", ".join(os.path.basename(x) for x in lack[:4])))
    else: print("NOTE %s: %d package(s) of the Linux pak are not in it; no list of original files to judge them" % (name, len(lack)))
size = os.path.getsize(o.pak)
if lsize and size < 0.5 * lsize and not o.reason.strip(): refuse("%d bytes is under 50%% of the Linux pak's %d bytes and no reason is given" % (size, lsize))
print("OK %s: %d entries, %d bytes%s" % (name, len(e), size, note))
