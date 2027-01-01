#!/usr/bin/env python3
"""pak_hashes.py <pak> [...]   - one line per pak entry: pak <TAB> entry <TAB> stored bytes <TAB> unpacked bytes <TAB> sha1.
The sha1 and sizes are the ones `UnrealPak -List` prints (the hash covers the stored, possibly compressed, bytes).
Reads UE 4.x (version 3-6) and UE 5.x (version 10/11) indexes; no UnrealPak needed, read only.  Paths can also come on stdin
(one per line) when the only argument is "-".  A pak it cannot read gives one line: pak <TAB> !ERROR <TAB> reason."""
import struct, sys, os
MAGIC = 0x5A6F12E1
def fstr(b, p):
    n = struct.unpack_from("<i", b, p)[0]; p += 4
    if n < 0: return b[p:p - 2 * n].decode("utf-16-le").rstrip("\0"), p - 2 * n
    return b[p:p + n].decode("utf-8", "replace").rstrip("\0"), p + n
def record(b, p, ver):
    """an unencoded FPakEntry -> (offset, size, usize, sha1 hex, next position)"""
    off, size, usize, method = struct.unpack_from("<qqqI", b, p); p += 28
    sha = b[p:p + 20].hex(); p += 20
    if ver >= 3:
        if method: n = struct.unpack_from("<i", b, p)[0]; p += 4 + 16 * n
        p += 5
    return off, size, usize, sha, p
def entries(path):
    total = os.path.getsize(path)
    with open(path, "rb") as f:
        f.seek(max(0, total - 300)); tail = f.read()
        at = tail.rfind(struct.pack("<I", MAGIC))
        if at < 0: raise ValueError("no pak footer")
        _, ver, off, isz = struct.unpack_from("<IIqq", tail, at)
        if ver >= 4 and at and tail[at - 1]: raise ValueError("encrypted index")
        if not (3 <= ver <= 6 or ver >= 10): raise ValueError("pak version %d" % ver)
        f.seek(off); idx = f.read(isz)
        mount, p = fstr(idx, 0)
        mount = mount.replace("../../../", "")
        join = lambda name: (mount + name).replace("//", "/").lstrip("/")
        if ver < 10:
            n = struct.unpack_from("<i", idx, p)[0]; p += 4
            for _ in range(n):
                name, p = fstr(idx, p)
                _o, size, usize, sha, p = record(idx, p, ver)
                yield join(name), size, usize, sha
            return
        _count, _seed = struct.unpack_from("<iQ", idx, p); p += 12
        has = struct.unpack_from("<i", idx, p)[0]; p += 4
        if has: p += 36
        if not struct.unpack_from("<i", idx, p)[0]: raise ValueError("no full directory index")
        p += 4
        fo, fs = struct.unpack_from("<qq", idx, p); p += 36
        elen = struct.unpack_from("<i", idx, p)[0]; p += 4
        enc = idx[p:p + elen]; p += elen
        nplain = struct.unpack_from("<i", idx, p)[0]; p += 4
        plain = []
        for _ in range(nplain):
            o, size, usize, sha, p = record(idx, p, ver); plain.append((o, size, usize))
        f.seek(fo); fd = f.read(fs)
        q = 4; files = []
        for _ in range(struct.unpack_from("<i", fd, 0)[0]):
            d, q = fstr(fd, q); nf = struct.unpack_from("<i", fd, q)[0]; q += 4
            for _ in range(nf):
                name, q = fstr(fd, q); loc = struct.unpack_from("<i", fd, q)[0]; q += 4
                if loc < 0:
                    if loc == -2147483648: continue      # deleted record
                    files.append((plain[-loc - 1], join(d.lstrip("/") + name))); continue
                fl = struct.unpack_from("<I", enc, loc)[0]; r = loc + 4
                if fl & 0x3f == 0x3f: r += 4
                def num(bit):
                    nonlocal r
                    small = fl & (1 << bit)
                    v = struct.unpack_from("<I" if small else "<Q", enc, r)[0]; r += 4 if small else 8
                    return v
                o = num(31); usize = num(30); size = num(29) if (fl >> 23) & 0x3f else usize
                files.append(((o, size, usize), join(d.lstrip("/") + name)))
        for (o, size, usize), name in sorted(files):       # the sha1 sits in the header in front of each file's data
            f.seek(o + 28); yield name, size, usize, f.read(20).hex()
def main(argv):
    paths = [l.rstrip("\n") for l in sys.stdin] if argv == ["-"] else argv
    for pak in paths:
        try:
            rows = list(entries(pak))
        except Exception as e:
            print("%s\t!ERROR\t%s: %s" % (pak, type(e).__name__, e)); continue
        for name, size, usize, sha in rows:
            print("%s\t%s\t%d\t%d\t%s" % (pak, name, size, usize, sha))
if __name__ == "__main__":
    main(sys.argv[1:])
