#!/usr/bin/env python3
"""mapsrc_refs.py <dir> [...]   - asset references of every map source record (a dir holding map folders with mapsrc/ and, if
present, bundle/) below each <dir>.  Output, one line per map and asset:
  record <TAB> source pak sha256 <TAB> B|E <TAB> asset path <TAB> class <TAB> content hash or - <TAB> source bytes
B = the record carries the asset's own data (recovered from the map's pak: mesh geometry, texture, material, ...); the hash is
over the data files, so equal hash = equal content.  E = referenced package the record does not carry (class only, no content).
A bundle file whose target path cannot be read is named '?/<file name>' (path unverified).  Read only."""
import sys, os, json, re, hashlib
TARGET = re.compile(rb'"(?:target|path)"\s*:\s*"(/[^"]+)"')
def target_of(path):
    try:
        with open(path, "rb") as f: m = TARGET.search(f.read(4096))
        return m.group(1).decode("utf-8", "replace") if m else None
    except OSError: return None
def load(p):
    with open(p, encoding="utf-8", errors="replace") as f: return json.load(f)
def record(d, name):
    src = os.path.join(d, "mapsrc")
    sha = "-"
    try: sha = load(os.path.join(src, "provenance.json"))["source_pak"]["sha256"] or "-"
    except Exception: pass
    try: ext = load(os.path.join(src, "external.json"))["packages"]
    except Exception: return
    for p in ext:
        path = p.get("path") or ""
        if path and not path.startswith("/Script/"): print("\t".join((name, sha, "E", path.split(".")[0], p.get("class") or "-", "-", "0")))
    try: assets = load(os.path.join(src, "assets.json"))["assets"]
    except Exception: return
    groups = {}
    for a in assets:
        top, base = a["file"].split("/")[0], os.path.basename(a["file"])
        if top == "level": continue                                  # per-map level data
        stem = base[:-len(".png.meta.json")] if base.endswith(".png.meta.json") else os.path.splitext(base)[0]
        key = (a["file"].split("/")[1] if top == "mapsrc" else top, stem)
        groups.setdefault(key, []).append(a)
    for (kind, stem), files in sorted(groups.items()):
        path = next((a["path"] for a in files if a.get("path")), None)
        for a in files:
            if path: break
            if a["file"].endswith(".json"):
                path = target_of(os.path.join(d, a["file"] if a["file"].startswith("mapsrc/") else "bundle/" + a["file"]))
        data = sorted(a["sha256"] for a in files if not a["file"].endswith(".meta.json")) or sorted(a["sha256"] for a in files)
        h = data[0] if len(data) == 1 else hashlib.sha256("".join(data).encode()).hexdigest()
        print("\t".join((name, sha, "B", (path or "?/" + kind + "/" + stem).split(".")[0], kind, h, str(sum(a.get("size", 0) for a in files)))))
def main(roots):
    for root in roots:
        for d, subs, _ in os.walk(root):
            if "mapsrc" in subs and os.path.isfile(os.path.join(d, "mapsrc", "external.json")):
                record(d, os.path.basename(d)); subs[:] = []
            else: subs[:] = [s for s in subs if s not in (".git", "bundle")]
if __name__ == "__main__":
    main(sys.argv[1:])
