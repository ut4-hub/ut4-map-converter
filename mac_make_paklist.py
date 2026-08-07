#!/usr/bin/env python3
"""Mac-side pak list builder for a converted map (run after the iterative cook).
usage: mac_make_paklist.py <Map> <closure.txt> <basepak.list> <cookedRoot> <out.txt>
Includes: all cooked RecoveredMaps files + cooked files of every closure package
not present in the base client pak (excluding /Engine/EditorResources).
Mount prefix: ../../../<cooked-relative-path> (verified UT4 Mac client layout)."""
import os, re, sys

def main(map_name, closure, basepak, cooked_root, out):
    base = set()
    for line in open(basepak):
        line = line.strip()
        if line:
            base.add(re.sub(r"\.(uasset|umap|uexp|ubulk)$", "", line))
    lines = []
    rm = os.path.join(cooked_root, "UnrealTournament/Content/RecoveredMaps")
    for f in sorted(os.listdir(rm)):
        lines.append('"%s/%s" "../../../UnrealTournament/Content/RecoveredMaps/%s"' % (rm, f, f))
    extra = 0
    for pkg in open(closure):
        pkg = pkg.strip()
        if not pkg or pkg.startswith(("/Game/RecoveredMaps", "/Engine/EditorResources")):
            continue
        rel = ("UnrealTournament/Content/" + pkg[6:]) if pkg.startswith("/Game/") else ("Engine/Content/" + pkg[8:])
        if rel in base:
            continue
        found = False
        for ext in (".uasset", ".uexp", ".ubulk", ".umap"):
            p = os.path.join(cooked_root, rel + ext)
            if os.path.exists(p):
                lines.append('"%s" "../../../%s%s"' % (p, rel, ext))
                found = True
        extra += found
    open(out, "w").write("\n".join(lines) + "\n")
    print("pak entries=%d extra_packages=%d" % (len(lines), extra))

if __name__ == "__main__":
    main(*sys.argv[1:6])
