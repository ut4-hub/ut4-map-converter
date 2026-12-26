#!/usr/bin/env python3
"""Compute the set of /Game asset packages an actor dump references that do NOT
exist in the project content tree -> the list the dumper `recover` pass must pull
out of the source pak (missing meshes/materials/textures = the black/no-floor
holes).  Pure Python (no editor).  Generic for the whole batch.

usage: recover_list.py <actors.json> <proj_content_dir> <out.txt> [pak_pkgs.txt]

The optional 4th arg is the FULL package listing of the source pak: everything
the pak carries that the tree lacks gets recovered (this is how material
TEXTURES - never referenced by actors directly - are pulled out).
"""
import json, os, re, sys

def main(js, content, out, pak_pkgs=None):
    exports = json.load(open(js, encoding="utf-8"))
    cands = set()

    def add(objpath):
        if not objpath:
            return
        p = re.sub(r"\.\d+$", "", str(objpath))
        p = re.sub(r"^/?UnrealTournament/Content/", "/Game/", p)
        if not p.startswith("/Game/"):
            return
        cands.add(p)

    for e in exports:
        p = e.get("Properties", {}) or {}
        sm = p.get("StaticMesh")
        if isinstance(sm, dict):
            add(sm.get("ObjectPath"))
        for arrk in ("OverrideMaterials",):
            arr = p.get(arrk)
            if isinstance(arr, list):
                for om in arr:
                    if isinstance(om, dict):
                        add(om.get("ObjectPath"))
        # decal / single material refs
        for k in ("DecalMaterial", "Material"):
            mv = p.get(k)
            if isinstance(mv, dict):
                add(mv.get("ObjectPath"))

    if pak_pkgs:
        for line in open(pak_pkgs):
            line = line.strip()
            if line.startswith("/Game/") and not line.endswith(("_BuiltData",)):
                cands.add(line)
    # MAPPORT_RECOVER_ALL=1: also include pak packages already present in the
    # tree - the import leg skips existing meshes/textures but (with
    # MAPPORT_MAT_UPGRADE=1) REBUILDS materials from their pak dumps, replacing
    # earlier flat substitutes with texture-wired PBR instances.
    include_present = os.environ.get("MAPPORT_RECOVER_ALL", "0") == "1"
    missing = []
    for c in sorted(cands):
        rel = c[len("/Game/"):]
        if include_present or not os.path.exists(os.path.join(content, rel + ".uasset")):
            missing.append(c)
    with open(out, "w") as f:
        f.write("\n".join(missing) + ("\n" if missing else ""))
    print("candidates=%d missing=%d -> %s" % (len(cands), len(missing), out))

if __name__ == "__main__":
    main(*sys.argv[1:5])
