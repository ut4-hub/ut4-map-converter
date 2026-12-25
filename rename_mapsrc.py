#!/usr/bin/env python3
"""rename_mapsrc.py <mapsrc-out/OldName> <NewName> [--out DIR] [--no-bundle-dir]

Makes a RENAMED COPY of an extracted mapsrc folder (the original is never written), so that a build from the copy
(build_from_mapsrc.sh) produces /Game/RecoveredMaps/<NewName>.

Why only these places: the build takes the map name from mapsrc/map.json "name" (build_from_mapsrc.sh -> $MAP ->
MAPPORT_OUTPKG, <Map>-actors.json, <Map>.umap, the pak name).  The level package named inside map.json ("package",
object paths like "CTF-Utulek:PersistentLevel.X") is NOT the output name: the import legs split object references at
":PersistentLevel." and do not read the package leaf, and the extraction itself keeps the pak's package name in
<Map>__utcc<id> maps.  So the bundle CONTENT (and therefore its sha256 in bundle.json) stays byte-identical.

Changed in the copy:
  folder name                       <NewName>/
  bundle archive file name          <NewName>.mapsrc-bundle.tar.gz       (not hashed by name)
  mapsrc/map.json    "name"
  mapsrc/provenance.json "map"      (+ "renamed_from"; provenance.json is outside the records' mapsrc_text_sha256)
  mapsrc/bundle.json "file" and the oci ref tag (<lower-cased name>-v1, same rule as mapsrc.oci_tag)
Not changed: bundle/ and the tar contents, assets.json, index.json, external.json, original.pak.sha256 (pak file name),
"package", source_url.
"""
import argparse, json, os, re, shutil, sys

OCI_BAD = re.compile(r"[^a-z0-9._-]+")
OK_NAME = re.compile(r"^[A-Za-z0-9_.+-]+$")     # rebake.sh refuses anything else


def oci_tag(name, version=1):
    return OCI_BAD.sub("-", name.lower()) + "-v%d" % version


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def write(p, s):
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("new")
    ap.add_argument("--out", help="parent directory of the copy (default: next to src)")
    ap.add_argument("--no-bundle-dir", action="store_true", help="do not copy the unpacked bundle/ directory (the tar is enough)")
    a = ap.parse_args()
    src = os.path.abspath(a.src.rstrip("/"))
    new = a.new
    if not OK_NAME.match(new):
        sys.exit("FATAL: name %r has a character the build cannot pass on (allowed: A-Za-z0-9_.+-)" % new)
    S = os.path.join(src, "mapsrc")
    if not os.path.isfile(os.path.join(S, "map.json")):
        sys.exit("FATAL: %s has no mapsrc/map.json" % src)
    out_parent = os.path.abspath(a.out or os.path.dirname(src))
    dst = os.path.join(out_parent, new)
    if os.path.exists(dst):
        sys.exit("FATAL: %s exists" % dst)
    if dst == src or (dst + os.sep).startswith(src + os.sep):
        sys.exit("FATAL: the copy must not be the source or inside it")
    # old name = map.json "name", read from the head of the file (map.json is large)
    head = read(os.path.join(S, "map.json"))
    m = re.search(r'^ "name": ("(?:[^"\\]|\\.)*"),$', head, re.M)
    if not m:
        sys.exit("FATAL: no top-level \"name\" line in map.json")
    old = json.loads(m.group(1))
    if old == new:
        sys.exit("FATAL: same name")
    bj = json.loads(read(os.path.join(S, "bundle.json")))
    oldtar = bj["file"]
    if not os.path.isfile(os.path.join(src, oldtar)):
        sys.exit("FATAL: bundle archive %s missing next to mapsrc/" % oldtar)

    ignore = shutil.ignore_patterns("bundle") if a.no_bundle_dir else None
    os.makedirs(out_parent, exist_ok=True)
    shutil.copytree(src, dst, ignore=ignore)
    D = os.path.join(dst, "mapsrc")

    # 1. map.json: only the header "name" (the first match; any later line starting like it is actor data)
    p = os.path.join(D, "map.json"); s = read(p)
    s2 = s.replace(m.group(0), ' "name": %s,' % json.dumps(new, ensure_ascii=False), 1)
    assert s2 != s
    write(p, s2)

    # 2. provenance.json (same layout as mapsrc.dump_json)
    p = os.path.join(D, "provenance.json"); pr = json.loads(read(p))
    if pr.get("map") != old:
        sys.exit("FATAL: provenance map %r != map.json name %r" % (pr.get("map"), old))
    pr["map"] = new; pr["renamed_from"] = old
    with open(p, "w", encoding="utf-8") as f:
        json.dump(pr, f, sort_keys=True, ensure_ascii=False, indent=1); f.write("\n")

    # 3. bundle archive + bundle.json (sha256 / size / files unchanged: the bytes are the same)
    newtar = "%s.mapsrc-bundle.tar.gz" % new
    os.rename(os.path.join(dst, oldtar), os.path.join(dst, newtar))
    p = os.path.join(D, "bundle.json"); b = json.loads(read(p))
    b["file"] = newtar
    ref = b["oci"]["ref"]
    b["oci"]["ref"] = ref.rsplit(":", 1)[0] + ":" + oci_tag(new)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(b, f, sort_keys=True, ensure_ascii=False, indent=1); f.write("\n")

    print("renamed copy: %s -> %s" % (src, dst))
    print("  map.json name %r -> %r; bundle %s; oci %s" % (old, new, newtar, b["oci"]["ref"]))


if __name__ == "__main__":
    main()
