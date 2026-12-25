#!/usr/bin/env python3
"""Mac-side pak list builder for a converted map (run after the iterative cook).
usage: mac_make_paklist.py <Map> <closure.txt> <basepak.list> <cookedRoot> <out.txt>

Includes cooked files of every closure package not present in the base client
pak (excluding /Engine/EditorResources), plus THIS map's own RecoveredMaps
artifacts and the shared CollFix/MatFix clone dirs.

IMPORTANT: never blanket-include the whole cooked RecoveredMaps dir. The cooked
tree is shared by ALL converted maps, so a blanket walk embeds STALE copies of
every other map's umap into this pak; map paks share the same pak order, so a
stale copy in another map's pak SHADOWS the real map pak's fresh umap in the
client (this exact bug shipped stale FR-Horus umaps inside the Station/RAILROADS
paks and made Horus fixes silently not load).

Mount prefix: ../../../<cooked-relative-path> (verified UT4 Mac client layout)."""
import os, re, sys

def main(map_name, closure, basepak, cooked_root, out):
    base = set()
    for line in open(basepak):
        line = line.strip()
        if line:
            base.add(re.sub(r"\.(uasset|umap|uexp|ubulk)$", "", line))
    lines = []
    seen = set()

    def add(full, relpath):
        if relpath in seen:
            return
        seen.add(relpath)
        lines.append('"%s" "../../../%s"' % (full, relpath))

    # 1) closure-driven: every closure package (INCLUDING /Game/RecoveredMaps
    #    ones: the map pkg itself, CollFix clones, landscape/BSP meshes, SS_)
    extra = 0
    for pkg in open(closure):
        pkg = pkg.strip()
        if not pkg or pkg.startswith("/Engine/EditorResources"):
            continue
        rel = ("UnrealTournament/Content/" + pkg[6:]) if pkg.startswith("/Game/") else ("Engine/Content/" + pkg[8:])
        if rel in base:
            continue
        found = False
        for ext in (".uasset", ".uexp", ".ubulk", ".umap"):
            p = os.path.join(cooked_root, rel + ext)
            if os.path.exists(p):
                add(p, rel + ext)
                found = True
        extra += found

    # 2) belt-and-braces walk of RecoveredMaps FILTERED to this map's own
    #    artifacts + the shared clone dirs (harmless duplicates across paks).
    safe = map_name.replace("-", "_")
    own_prefixes = (map_name + ".", safe + ".", "SS_" + safe, "SM_" + safe + "_", "MI_" + safe + "_")
    rm = os.path.join(cooked_root, "UnrealTournament/Content/RecoveredMaps")
    for root, _dirs, files in os.walk(rm):
        for f in sorted(files):
            full = os.path.join(root, f)
            rel = os.path.relpath(full, rm).replace(os.sep, "/")
            if not (rel.startswith(("CollFix/", "MatFix/")) or f.startswith(own_prefixes)):
                continue
            add(full, "UnrealTournament/Content/RecoveredMaps/" + rel)

    open(out, "w").write("\n".join(lines) + "\n")
    print("pak entries=%d extra_packages=%d" % (len(lines), extra))

if __name__ == "__main__":
    main(*sys.argv[1:6])
