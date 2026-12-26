#!/usr/bin/env python3
"""pak_read.py <pak> [list | cat <name> | extract <dir> [substring]]  - read-only reader for UE pak v10/11/12 with a full directory index
(UnrealPak -Extract does not open paks on Linux here).  Raises PakError for anything it cannot read; a caller never treats that as fine."""
import struct, sys, os, zlib
MAGIC = 0x5A6F12E1
class PakError(Exception): pass
def _fstr(b, p):
    n = struct.unpack_from("<i", b, p)[0]; p += 4
    if n == 0: return "", p
    if n < 0: n = -n; return b[p:p + 2 * n].decode("utf-16-le").rstrip("\0"), p + 2 * n
    return b[p:p + n].decode("utf-8", "replace").rstrip("\0"), p + n
def _decode(blob, o):
    bits, = struct.unpack_from("<I", blob, o); o += 4
    method = (bits >> 23) & 0x3f; nblk = (bits >> 6) & 0xffff; enc = (bits >> 22) & 1; bsz = bits & 0x3f
    if bsz == 0x3f: bsz, = struct.unpack_from("<I", blob, o); o += 4
    else: bsz <<= 11
    def rd(small):
        nonlocal o
        if small: v, = struct.unpack_from("<I", blob, o); o += 4
        else: v, = struct.unpack_from("<Q", blob, o); o += 8
        return v
    off = rd(bits >> 31 & 1); usz = rd(bits >> 30 & 1); csz = rd(bits >> 29 & 1) if method else usz
    blocks = []
    if method and (nblk > 1 or (nblk == 1 and enc)):
        for _ in range(nblk): blocks.append(struct.unpack_from("<I", blob, o)[0]); o += 4
    return dict(offset=off, usize=usz, csize=csz, method=method, nblk=nblk, bsize=bsz, enc=enc, blocks=blocks)
class Pak:
    def __init__(self, path):
        self.path = path; size = os.path.getsize(path)
        if size < 300: raise PakError("too small")
        self.f = open(path, "rb"); self.f.seek(size - 221); foot = self.f.read(221)
        magic, ver, off, isz = struct.unpack_from("<IIqq", foot, 17)
        if magic != MAGIC: raise PakError("no v11/12 footer")
        if foot[16]: raise PakError("encrypted index")
        if ver < 10: raise PakError("pak version %d" % ver)
        self.version = ver; self.f.seek(off); idx = self.f.read(isz)
        self.mount, p = _fstr(idx, 0)
        nent, seed = struct.unpack_from("<iQ", idx, p); p += 12
        hph = struct.unpack_from("<i", idx, p)[0]; p += 4
        if hph: p += 36
        hfd = struct.unpack_from("<i", idx, p)[0]; p += 4
        if not hfd: raise PakError("no full directory index")
        fo, fs = struct.unpack_from("<qq", idx, p); p += 36
        n, = struct.unpack_from("<i", idx, p); p += 4; self.blob = idx[p:p + n]
        self.f.seek(fo); fd = self.f.read(fs)
        q = 0; nd, = struct.unpack_from("<i", fd, q); q += 4; self.ent = {}
        pre = self.mount.replace("../../../", "")
        for _ in range(nd):
            d, q = _fstr(fd, q); nf, = struct.unpack_from("<i", fd, q); q += 4
            for _ in range(nf):
                fn, q = _fstr(fd, q); eo, = struct.unpack_from("<i", fd, q); q += 4
                if eo < 0: raise PakError("non-encoded entry")
                name = (pre + "/" + d + "/" + fn).replace("//", "/").replace("//", "/").lstrip("/")
                self.ent[name] = _decode(self.blob, eo)
    def names(self): return sorted(self.ent)
    def read(self, name):
        e = self.ent[name]; self.f.seek(e["offset"])
        hdr = 8 + 8 + 8 + 4 + 20 if True else 0
        # in-file header: offset,csize,usize (8 each), method (4), hash (20), [count 4 + 16/block], flags 1, blocksize 4
        hdr = 24 + 4 + 20 + ((4 + 16 * e["nblk"]) if e["method"] else 0) + 1 + 4
        if e["method"] == 0:
            self.f.seek(e["offset"] + hdr); d = self.f.read(e["usize"])
        else:
            if e["enc"]: raise PakError("encrypted entry")
            self.f.seek(e["offset"]); head = self.f.read(hdr); out = []
            if e["nblk"] == 1 and not e["blocks"]: spans = [(hdr, e["csize"])]
            else:
                spans = []; cur = hdr
                for s in e["blocks"]: spans.append((cur, s)); cur += s
            for o, s in spans:
                self.f.seek(e["offset"] + o); c = self.f.read(s)
                if e["method"] != 1: raise PakError("compression method index %d" % e["method"])
                out.append(zlib.decompress(c))
            d = b"".join(out)
        if len(d) != e["usize"]: raise PakError("size mismatch for %s" % name)
        return d
if __name__ == "__main__":
    pk = Pak(sys.argv[1]); cmd = sys.argv[2] if len(sys.argv) > 2 else "list"
    if cmd == "list":
        for n in pk.names(): print(n, pk.ent[n]["usize"])
    elif cmd == "cat": sys.stdout.buffer.write(pk.read(sys.argv[3]))
    elif cmd == "extract":
        sub = sys.argv[4] if len(sys.argv) > 4 else ""
        for n in pk.names():
            if sub in n:
                t = os.path.join(sys.argv[3], n); os.makedirs(os.path.dirname(t), exist_ok=True); open(t, "wb").write(pk.read(n))
