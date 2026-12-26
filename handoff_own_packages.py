#!/usr/bin/env python3
"""handoff_own_packages.py <hand-off dir> <content dir> <closure.txt> <cooked Content dir or -> <pristine sums>
Every package the map uses that is NOT a file of the original game must be in the hand-off, whatever folder it lies in.  Authors keep their own meshes and materials under
RestrictedAssets/ too, and the converter writes its rebuilt meshes (<name>_N) beside them; the hand-off left that whole folder out as "stock", so the Windows and Mac paks lacked floors,
bridges and walls that Linux has (FR-Aquarium 34 files, FR-LostMemories 134, 2026-12-26).
Wanted = packages of the closure and of the Linux cook, minus RecoveredMaps/ (staged and checked by stage_handoff.sh itself), minus the paths of the original game (pristine sums: "<path>\\t<sha256>").
Copied from the content dir when the hand-off lacks them.  A package of the Linux COOK that is in neither: printed as MISSING, exit 5.  One that only the closure names: a note (nothing cooked it).
No usable list of original files = exit 7: nothing can be told apart then."""
import os, shutil, sys

def stem(p): return p.rsplit(".", 1)[0]

def main(a):
    if len(a) != 5: sys.exit(__doc__)
    hand, content, closure, cooked, sums = a
    try: orig = {stem(l.split("\t")[0]).lower() for l in open(sums, encoding="utf-8") if "\t" in l}
    except OSError: orig = set()
    if len(orig) < int(os.environ.get("HANDOFF_MIN_PRISTINE", "10000")):
        print("OWN-PACKAGES FAIL: no usable list of original files (%s, %d entries)" % (sums, len(orig))); return 7
    def want(r): return not r.startswith("RecoveredMaps/") and r.lower() not in orig
    clo = {l.strip()[len("/Game/"):] for l in open(closure, encoding="utf-8") if l.startswith("/Game/")}
    ck = set()
    if cooked != "-" and os.path.isdir(cooked):
        for r, _, fs in os.walk(cooked):
            for f in fs:
                if f.endswith((".uasset", ".umap")): ck.add(stem(os.path.relpath(os.path.join(r, f), cooked)))
    copied = have = 0; miss = []; note = []
    for r in sorted(x for x in clo | ck if want(x)):
        found = False
        for e in (".uasset", ".umap"):
            d = os.path.join(hand, "Content", r + e); s = os.path.join(content, r + e)
            if os.path.isfile(d) and os.path.getsize(d): found = True; have += 1; break
            if os.path.isfile(s) and os.path.getsize(s):
                os.makedirs(os.path.dirname(d), exist_ok=True); shutil.copyfile(s, d); found = True; copied += 1; break
        if not found: (miss if r in ck else note).append(r)
    for r in note[:20]: print("note: in the closure, not in this tree, not cooked for Linux: " + r)
    for r in miss: print("MISSING from this host's Content: %s (cooked into the Linux pak)" % r)
    print("OWN-PACKAGES %s: %d copied, %d already there, %d missing" % ("FAIL" if miss else "OK", copied, have, len(miss)))
    return 5 if miss else 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
