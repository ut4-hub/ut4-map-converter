#!/usr/bin/env python3
"""cooked_pkg.py <cooked .umap/.uasset> ...   (read-only, plain Python)
Export table of a cooked 5.x package: count and serialized size per class.  Used by the navigation check on COOKED data."""
import struct, sys, collections


def fstring(b, o):
    n, = struct.unpack_from("<i", b, o); o += 4
    if n >= 0: return b[o:o + max(n - 1, 0)].decode("latin-1"), o + n
    return b[o:o - 2 * n - 2].decode("utf-16-le"), o - 2 * n


def read(path):
    b = open(path, "rb").read(); tag, legacy = struct.unpack_from("<Ii", b, 0)
    if tag != 0x9E2A83C1: raise ValueError("not a package: %s" % path)
    # the versioned head differs between engine versions: the package name (a "/..." FString or "None") ends it
    start, cv = 16, struct.unpack_from("<i", b, 48)[0]
    if legacy <= -9 and 0 < cv < 400: start = 52 + 20 * cv             # saved by the editor (uncooked): tag, versions, 20 byte hash, header size, custom versions
    for o in range(start, start + 200):
        n, = struct.unpack_from("<i", b, o)
        if 2 <= n < 1024 and b[o + 3 + n:o + 4 + n] == b"\0" and (b[o + 4:o + 5] == b"/" or b[o + 4:o + 3 + n] == b"None"): break
    else: raise ValueError("no package name in the head")
    name, o = fstring(b, o); head = struct.unpack_from("<24I", b, o); names = []
    nc, no = head[1], head[2]; p = no
    if not head[0] & 0x80000000:                                      # not PKG_FilterEditorOnly: a localization id string stands in the middle
        _, q = fstring(b, o + 20); head = head[:5] + struct.unpack_from("<19I", b, q)
    for _ in range(nc):
        s, p = fstring(b, p); p += 4; names.append(s)                 # 4 = the two 16-bit hashes
    for i in range(3, 20):                                            # ExportCount, ExportOffset, ImportCount, ImportOffset
        ec, eo, ic, io = head[i:i + 4]
        if 0 < ec < 1 << 22 and 0 < ic < 1 << 20 and no < io < eo < len(b) and (eo - io) in (32 * ic, 40 * ic): break
    else: raise ValueError("no export/import table found")
    def fn(at):
        i, k = struct.unpack_from("<II", b, at); return names[i] + ("_%d" % (k - 1) if k else "")
    isz = (eo - io) // ic                                             # 40 = with the package name
    imp = [fn(io + isz * i + 20) for i in range(ic)]
    imp_cls = [fn(io + isz * i + 8) for i in range(ic)]                # the class name of every import (StaticMesh, Material, Class ...)
    for size in range(60, 132, 4):                                    # entry size: every ObjectName valid, SerialOffsets ascending
        try: ends = [struct.unpack_from("<qq", b, eo + size * i + 28) for i in range(min(ec, 200))]
        except struct.error: continue
        if all(0 <= s < 1 << 32 for s, _ in ends) and all(ends[i][1] + ends[i][0] == ends[i + 1][1] for i in range(len(ends) - 1)): break
    else: raise ValueError("export entry size not found")
    out = []
    for i in range(ec):
        c, _, _, outer = struct.unpack_from("<iiii", b, eo + size * i); s, so = struct.unpack_from("<qq", b, eo + size * i + 28)
        out.append({"class": imp[-c - 1] if c < 0 else ("Class" if c == 0 else fn(eo + size * (c - 1) + 16)), "name": fn(eo + size * i + 16), "outer": outer, "size": s, "offset": so})
    return {"name": name, "names": names, "imports": imp, "import_classes": imp_cls, "exports": out, "header": len(b)}


if __name__ == "__main__":
    for f in sys.argv[1:]:
        d = read(f); n = collections.Counter(); z = collections.Counter()
        for e in d["exports"]: n[e["class"]] += 1; z[e["class"]] += e["size"]
        print("== %s exports=%d" % (f, len(d["exports"])))
        for c, k in n.most_common(): print("%7d %10d %s" % (k, z[c], c))
