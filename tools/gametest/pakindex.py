"""pakindex.py: list the files of a UE pak (v10+ full directory index; no engine tools needed).  Used by headless.py to find
the map a pak carries and to scan paks for asset kinds.  `pakindex.py PAK [substring]`."""
import struct, sys


def _fs(b, o):
    n = struct.unpack_from("<i", b, o)[0]; o += 4
    if n < 0:
        n = -n; return b[o:o + 2 * n].decode("utf-16").rstrip("\0"), o + 2 * n
    return b[o:o + n].decode().rstrip("\0"), o + n


def parse(read_at, size):
    """read_at(offset, length) -> bytes.  Returns (mount point, {path: encoded entry offset}, encoded entries bytes)."""
    t = read_at(size - 400, 400)
    p = t.find(struct.pack("<I", 0x5A6F12E1))
    if p < 0:
        raise ValueError("not a pak")
    ver, off, isz = struct.unpack_from("<IQQ", t, p + 4)
    idx = read_at(off, isz)
    mount, o = _fs(idx, 0)
    n, seed, has_ph = struct.unpack_from("<iQi", idx, o); o += 16
    if has_ph: o += 36
    has_fd = struct.unpack_from("<i", idx, o)[0]; o += 4
    if not has_fd:
        raise ValueError("pak has no full directory index")
    fo, fsz = struct.unpack_from("<QQ", idx, o); o += 36
    el = struct.unpack_from("<i", idx, o)[0]; o += 4
    enc = idx[o:o + el]
    d = read_at(fo, fsz); files = {}; o = 0
    nd = struct.unpack_from("<i", d, o)[0]; o += 4
    for _ in range(nd):
        dn, o = _fs(d, o); nf = struct.unpack_from("<i", d, o)[0]; o += 4
        for _ in range(nf):
            fn, o = _fs(d, o); eo = struct.unpack_from("<i", d, o)[0]; o += 4
            files[(mount + dn + fn).replace("../../../", "")] = eo
    return mount, files, enc


def entry(enc, eo):
    """(file offset, uncompressed size, stored size, compression method, blocks) of an encoded entry."""
    v = struct.unpack_from("<I", enc, eo)[0]; o = eo + 4
    def rd(w32):
        return (struct.unpack_from("<I", enc, o)[0], 4) if w32 else (struct.unpack_from("<Q", enc, o)[0], 8)
    off, k = rd(v >> 31 & 1); o += k
    us, k = rd(v >> 30 & 1); o += k
    meth = v >> 23 & 63; cs = us
    if meth:
        cs, k = rd(v >> 29 & 1); o += k
    return off, us, cs, meth, v >> 6 & 0xffff


def list_pak(path):
    import os
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        def read_at(o, n):
            f.seek(o); return f.read(n)
        return parse(read_at, size)[1]


if __name__ == "__main__":
    for k in sorted(list_pak(sys.argv[1])):
        if len(sys.argv) < 3 or sys.argv[2] in k: print(k)


def read_file(path, name):
    """Bytes of an uncompressed file in the pak (assets are stored uncompressed except bulk data), else None."""
    import os
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        def read_at(o, n):
            f.seek(o); return f.read(n)
        mount, files, enc = parse(read_at, size)
        off, us, cs, meth, nb = entry(enc, files[name])
        if meth:
            return None
        return read_at(off + 53, us)
