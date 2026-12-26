#!/usr/bin/env python3
"""handoff_own_packages.py <hand-off dir> <content dir> <closure.txt> <cooked Content dir or -> <pristine sums> [Linux pak]
Every package the map uses that is NOT a file of the original game must be in the hand-off, whatever folder it lies in.  Authors keep their own meshes and materials under
RestrictedAssets/ too, and the converter writes its rebuilt meshes (<name>_N) beside them; the hand-off left that whole folder out as "stock", so the Windows and Mac paks lacked floors,
bridges and walls that Linux has (FR-Aquarium 34 files, FR-LostMemories 134, 2026-12-26).
Wanted = packages of the closure and of the Linux cook, minus RecoveredMaps/ (staged and checked by stage_handoff.sh itself), minus the paths of the original game (pristine sums: "<path>\\t<sha256>").
Copied from the content dir when the hand-off lacks them.  A package of the Linux COOK that is in neither: printed as MISSING, exit 5.  One that only the closure names: a note (nothing cooked it).
The Linux cook is read from the cooked Content dir; when that is gone or empty (cleaned up for space), from the file list of the Linux pak (pak_list.py); neither = exit 8, never "complete".
Original files CHANGED by the conversion (a mesh whose material now is a rebuilt one, FR-Meltup rocks) are staged too, but only when the Linux pak ships them and this tree's file differs from
the pristine sum: the tree is shared, so another map's change of a file this map does not ship must not travel.  Listed in <hand-off>/CHANGED_STOCK.txt (one path per line).
No usable list of original files = exit 7: nothing can be told apart then."""
import hashlib, os, shutil, sys

def stem(p): return p.rsplit(".", 1)[0]

_ls = {}
def real_case(root, rel):
    """the spelling on disk of a lower-case path below root (without the ending); the path itself when it is not there"""
    d = root; out = []
    for part in rel.split("/"):
        if d not in _ls:
            try: _ls[d] = {n.lower(): n for n in os.listdir(d)}
            except OSError: _ls[d] = {}
        n = _ls[d].get(part.lower())
        if n is None: return stem(rel)
        out.append(n); d = os.path.join(d, n)
    return stem("/".join(out))

def changed_stock(hand, content, pak, osum):
    """stage the original files that the Linux pak ships and that differ from the original here; returns their paths"""
    out = []; k = "unrealtournament/content/"
    if not (pak and os.path.isfile(pak) and os.path.getsize(pak)): print("note: no Linux pak here: changed original files cannot be told"); return out
    sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
    import pak_list
    try: names = pak_list.entries(pak)
    except Exception as x: print("note: the Linux pak cannot be read (%s): changed original files cannot be told" % x); return out
    for n in sorted(names):
        rel = n[n.index(k) + len(k):] if k in n else ""
        if not rel.endswith((".uasset", ".umap")) or rel not in osum: continue
        real = real_case(content, rel) + rel[rel.rindex("."):]; s = os.path.join(content, real)
        if not os.path.isfile(s) or not os.path.getsize(s): continue
        with open(s, "rb") as f: h = hashlib.sha256(f.read()).hexdigest()
        if h != osum[rel]:
            d = os.path.join(hand, "Content", real); os.makedirs(os.path.dirname(d), exist_ok=True); shutil.copyfile(s, d); out.append(real)
    if out:
        with open(os.path.join(hand, "CHANGED_STOCK.txt"), "w") as f: f.write("".join(x + "\n" for x in out))
    print("CHANGED-STOCK %d original file(s) changed by the conversion are in the hand-off" % len(out))
    return out

def main(a):
    if len(a) not in (5, 6): sys.exit(__doc__)
    hand, content, closure, cooked, sums = a[:5]; pak = a[5] if len(a) == 6 else ""
    try: osum = {l.split("\t")[0].lower(): l.split("\t")[1].strip() for l in open(sums, encoding="utf-8") if "\t" in l}
    except OSError: osum = {}
    orig = {stem(p) for p in osum}
    if len(orig) < int(os.environ.get("HANDOFF_MIN_PRISTINE", "10000")):
        print("OWN-PACKAGES FAIL: no usable list of original files (%s, %d entries)" % (sums, len(orig))); return 7
    def want(r): return not r.startswith("RecoveredMaps/") and r.lower() not in orig
    clo = {l.strip()[len("/Game/"):] for l in open(closure, encoding="utf-8") if l.startswith("/Game/")}
    ck = set()
    if cooked != "-" and os.path.isdir(cooked):
        for r, _, fs in os.walk(cooked):
            for f in fs:
                if f.endswith((".uasset", ".umap")): ck.add(stem(os.path.relpath(os.path.join(r, f), cooked)))
    changed = changed_stock(hand, content, pak, osum)
    src = "the Linux cook"
    if not ck:
        if not (pak and os.path.isfile(pak)): print("OWN-PACKAGES FAIL: neither a Linux cook (%s) nor a Linux pak here: cannot tell what is complete" % cooked); return 8
        sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
        import pak_list
        try: names = pak_list.entries(pak)
        except Exception as x: print("OWN-PACKAGES FAIL: cannot read the Linux pak (%s)" % x); return 8
        k = "unrealtournament/content/"; low = {c.lower(): c for c in clo}; src = "the Linux pak"
        for n in names:                                     # stored in lower case: the real spelling comes from the closure or from the tree
            if k in n and n.endswith((".uasset", ".umap")): r = stem(n[n.index(k) + len(k):]); ck.add(low.get(r) or (real_case(content, n[n.index(k) + len(k):]) if want(r) and not r.startswith("recoveredmaps/") else r))
        ck = {r for r in ck if not r.lower().startswith("recoveredmaps/")}
        if not ck and not names: print("OWN-PACKAGES FAIL: the Linux pak lists nothing"); return 8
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
    print("OWN-PACKAGES %s: %d copied, %d already there, %d missing (against %s)" % ("FAIL" if miss else "OK", copied, have, len(miss), src))
    return 5 if miss else 0

if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
