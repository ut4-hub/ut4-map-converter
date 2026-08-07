#!/usr/bin/env python3
"""Dependency-completeness resolver for the UT4 map-reconstruction batch.

Offline (no editor): scans a CUE4Parse actors JSON dump for every external
package reference (/Game/..., /Engine/...), maps each to its cooked-pak path,
and checks it exists in the BASE CLIENT PAK listing. Anything missing will
produce a runtime "Failed to load ... not available" and an invisible mesh /
default material in the shipped map, so it must either be excluded from the
import or shipped in a shared-deps pak.

usage: deps_check.py <actors.json> <basepak.list> <out_report.json> [map-name] [waivers-file]
exit 0 = all resolvable (waived misses are reported but non-fatal);
exit 3 = missing deps (report lists them).
Self-references (the map's own package under /Game/maps/, its _BuiltData and
map-local screenshots) are excluded - they are the reconstructed package itself.
A waivers file (one package path per line, # comments) documents ACCEPTED losses
(e.g. decorative meshes that lived only inside the source pak); waived packages
are listed in the report under "waived" but do not fail the gate.

Pak-path mapping (verified against UnrealTournament-Mac.pak listing):
  /Game/X    -> UnrealTournament/Content/X.uasset
  /Engine/X  -> Engine/Content/X.uasset
Map-internal refs (same-package) and script refs are skipped.
"""
import json, re, sys, collections, os

def main(actors_json, basepak_list, out_report, map_name="", waivers_file=""):
    waivers = set()
    if waivers_file and os.path.exists(waivers_file):
        for line in open(waivers_file, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#"):
                waivers.add(line)
    dump = json.load(open(actors_json, encoding="utf-8"))
    base = set()
    for line in open(basepak_list, encoding="utf-8", errors="replace"):
        line = line.strip()
        if line:
            # index by path without extension for .uasset/.umap equivalence
            base.add(re.sub(r"\.(uasset|umap|uexp|ubulk)$", "", line))

    refs = collections.Counter()

    def walk(o):
        if isinstance(o, dict):
            op = o.get("ObjectPath")
            if isinstance(op, str):
                op = re.sub(r"\.\d+$", "", op)
                # normalize cooked-path form to /Game// /Engine/ package form
                if op.startswith("UnrealTournament/Content/"):
                    op = "/Game/" + op[len("UnrealTournament/Content/"):]
                elif op.startswith("Engine/Content/"):
                    op = "/Engine/" + op[len("Engine/Content/"):]
                if op.startswith(("/Game/", "/Engine/")):
                    refs[op] += 1
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(dump)

    def is_self_ref(pkg):
        if not map_name:
            return False
        base_name = pkg.rsplit("/", 1)[1]
        return (base_name in (map_name, map_name + "_BuiltData")
                or pkg.startswith("/Game/maps/") and map_name in pkg)

    missing, present, waived, selfrefs = [], [], [], []
    for pkg in sorted(refs):
        if pkg.startswith("/Game/"):
            pak = "UnrealTournament/Content/" + pkg[len("/Game/"):]
        else:
            pak = "Engine/Content/" + pkg[len("/Engine/"):]
        entry = {"package": pkg, "pak_path": pak + ".uasset", "ref_count": refs[pkg]}
        if pak in base:
            present.append(entry)
        elif is_self_ref(pkg):
            selfrefs.append(entry)
        elif pkg in waivers:
            waived.append(entry)
        else:
            missing.append(entry)

    report = {
        "actors_json": actors_json,
        "basepak_list": basepak_list,
        "external_refs_total": len(refs),
        "present": len(present),
        "self_refs_excluded": [e["package"] for e in selfrefs],
        "waived": waived,
        "missing": missing,
    }
    with open(out_report, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print("deps_check: %d external refs, %d present, %d waived, %d self, %d MISSING"
          % (len(refs), len(present), len(waived), len(selfrefs), len(missing)))
    for w in waived:
        print("  waived  %s (refs=%d)" % (w["package"], w["ref_count"]))
    for miss in missing:
        print("  MISSING %s (refs=%d)" % (miss["package"], miss["ref_count"]))
    return 3 if missing else 0

if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:6]))
