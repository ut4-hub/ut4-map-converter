#!/usr/bin/env python3
"""Robust /Game package listing of a cooked pak via UnrealPak -List.

Community paks vary in MOUNT POINT: some list entries as
"UnrealTournament/Content/X.uasset" (mount "../../../"), others as
"Content/X.uasset" (mount "../../../UnrealTournament/").  The old inline
  UnrealPak -List | grep -oE "UnrealTournament/Content/..."
silently produced an EMPTY list for the second form, which disabled the
pak-asset recovery leg [2.5] for most of the batch (map screenshots,
mesh-internal materials/textures never recovered - caught by the
self_audit completeness census).  This helper joins each entry to the pak's
declared mount point first, so ANY mount layout yields the right packages.

usage: pak_pkgs.py <pak> <out.txt> [UnrealPak-binary]
"""
import os, re, subprocess, sys

def main(pak, out, unrealpak=None):
    unrealpak = unrealpak or os.path.expanduser(
        "~/workspace/ue58/Engine/Binaries/Linux/UnrealPak")
    r = subprocess.run([unrealpak, pak, "-List"], capture_output=True, text=True)
    mount, pkgs = "", set()
    for line in r.stdout.splitlines():
        m = re.search(r'mount point "([^"]+)"', line)
        if m:
            mount = m.group(1)
        m = re.search(r'Display: "([^"]+)" offset:', line)
        if not m:
            continue
        full = re.sub(r"^(\.\./)+", "", mount + m.group(1)).lstrip("/")
        for pre, root in (("UnrealTournament/Content/", "/Game/"),
                          ("Engine/Content/", "/Engine/")):
            if full.startswith(pre) and full.endswith((".uasset", ".umap")):
                pkgs.add(root + full[len(pre):].rsplit(".", 1)[0])
    with open(out, "w") as f:
        f.write("\n".join(sorted(pkgs)) + ("\n" if pkgs else ""))
    print("pak_pkgs: %d packages (mount %r) -> %s" % (len(pkgs), mount, out))
    return 0 if pkgs else 1

if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
