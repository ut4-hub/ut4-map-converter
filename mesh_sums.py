"""mesh_sums.py - the packages a collision check loads must be the ones the pak was built with (2026-12-26: scratch copies of 11 RiverCity meshes were
the unrepaired ones, 12-25 16:42 instead of 12-26 06:32; the check blamed the level for 26 nodes without floor).

  mesh_sums.py make <content_root> <closure.txt> <out>      one line per package of the closure that exists under the root:  <sha256>  <package>
                                                            (staging writes it beside SHA256SUMS as MESHSUMS.txt, from the tree the pak was cooked from)
  mesh_sums.py verify <content_root> <MESHSUMS.txt> [skip substring | @file of packages ...]         prints  MESH-SUMS OK n  or  MESH-SUMS DIFF d of n: <first packages>  (exit 0 / 3); a package that is not
                                                            in the root counts as MISSING (exit 3).  No sums file = "MESH-SUMS NA" (exit 0, nothing was compared).
  Only the package's files (.uasset .uexp .ubulk .uptnl .umap) are summed; engine packages (/Engine, /Script) are not."""
import hashlib, os, sys
EXTS = (".uasset", ".uexp", ".ubulk", ".uptnl", ".umap")


def package_sum(root, pkg):
    rel = pkg[len("/Game/"):] if pkg.startswith("/Game/") else pkg.lstrip("/")
    h = hashlib.sha256(); n = 0
    for e in EXTS:
        p = os.path.join(root, rel + e)
        if os.path.isfile(p):
            h.update(e.encode()); n += 1
            with open(p, "rb") as f:
                for blk in iter(lambda: f.read(1 << 20), b""): h.update(blk)
    return h.hexdigest() if n else None


def make(root, closure_path, out_path):
    lines = []
    for l in open(closure_path, encoding="utf-8"):
        pkg = l.strip()
        if not pkg.startswith("/Game/"): continue
        s = package_sum(root, pkg)
        if s: lines.append("%s  %s" % (s, pkg))
    open(out_path, "w", encoding="utf-8").write("\n".join(sorted(lines, key=lambda x: x.split("  ", 1)[1])) + "\n")
    return len(lines)


def verify_text(root, sums_text, skip=()):
    """(status, n, bad) with status OK|DIFF; bad = [(package, 'MISSING'|'DIFF')]."""
    bad = []; n = 0
    skipsub = [k for k in skip if not k.startswith("@")]
    skipset = set()
    for k in skip:
        if k.startswith("@"): skipset.update(x.strip() for x in open(k[1:], encoding="utf-8") if x.strip())   # @file: exact packages (the hand-off's own files: SHA256SUMS covers them)
    for l in sums_text.splitlines():
        if "  " not in l: continue
        h, pkg = l.split("  ", 1)
        if pkg.strip() in skipset or any(k in pkg for k in skipsub): continue                 # the level itself (its lights/nav are saved later; the fingerprint judges it)
        n += 1
        s = package_sum(root, pkg.strip())
        if s is None: bad.append((pkg.strip(), "MISSING"))
        elif s != h.strip(): bad.append((pkg.strip(), "DIFF"))
    return ("DIFF" if bad else "OK"), n, bad


def main(argv):
    if len(argv) >= 5 and argv[1] == "make":
        print("MESH-SUMS written %d" % make(argv[2], argv[3], argv[4])); return 0
    if len(argv) >= 4 and argv[1] == "verify":
        if not os.path.isfile(argv[3]):
            print("MESH-SUMS NA no sums file (%s): the scratch meshes were not compared with the build's" % argv[3]); return 0
        st, n, bad = verify_text(argv[2], open(argv[3], encoding="utf-8").read(), argv[4:])
        if st == "OK": print("MESH-SUMS OK %d" % n); return 0
        print("MESH-SUMS DIFF %d of %d: %s" % (len(bad), n, "; ".join("%s %s" % (p, w) for p, w in bad[:6]))); return 3
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
