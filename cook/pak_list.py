#!/usr/bin/env python3
"""pak_list.py <pak> [--json]   - the entry names of a UE pak (version 10/11, full directory index), without UnrealPak.
Names are returned as stored with the mount point joined ("../../../UnrealTournament/Content/X.uasset" -> "unrealtournament/content/x.uasset", lower case).
Raises PakError for anything it cannot read (older index layouts, encrypted index); the caller treats that as 'cannot judge', never as 'fine'."""
import struct, sys, os
MAGIC = 0x5A6F12E1
class PakError(Exception): pass
def _fstr(b, p):
    n = struct.unpack_from("<i", b, p)[0]; p += 4
    if n == 0: return "", p
    if n < 0: n = -n; s = b[p:p + 2 * n].decode("utf-16-le").rstrip("\0"); return s, p + 2 * n
    return b[p:p + n].decode("utf-8", "replace").rstrip("\0"), p + n
def entries(path):
    size = os.path.getsize(path)
    if size < 300: raise PakError("too small (%d bytes)" % size)
    with open(path, "rb") as f:
        f.seek(size - 221 - 0); foot = f.read(221)
        # footer v11: guid16 enc1 magic4 ver4 off8 size8 hash20 names160
        magic, ver, off, isz = struct.unpack_from("<IIqq", foot, 17)
        if magic != MAGIC: raise PakError("no pak footer (v11 layout) in %s" % path)
        if foot[16]: raise PakError("encrypted index")
        if ver < 10: raise PakError("pak version %d" % ver)
        f.seek(off); idx = f.read(isz)
    mount, p = _fstr(idx, 0)
    nent, seed = struct.unpack_from("<iQ", idx, p); p += 12
    has_ph = struct.unpack_from("<i", idx, p)[0]; p += 4
    if has_ph: p += 8 + 8 + 20
    has_fd = struct.unpack_from("<i", idx, p)[0]; p += 4
    if not has_fd: raise PakError("no full directory index")
    fo, fs = struct.unpack_from("<qq", idx, p)
    with open(path, "rb") as f: f.seek(fo); fd = f.read(fs)
    q = 0; nd = struct.unpack_from("<i", fd, q)[0]; q += 4; out = []
    pre = mount.replace("../../../", "").lower()
    for _ in range(nd):
        d, q = _fstr(fd, q); nf = struct.unpack_from("<i", fd, q)[0]; q += 4
        for _ in range(nf):
            fn, q = _fstr(fd, q); q += 4
            out.append((pre + "/" + d + "/" + fn).replace("//", "/").replace("//", "/").lstrip("/").lower())
    return out
if __name__ == "__main__":
    try: e = entries(sys.argv[1])
    except PakError as x: print("PAKERROR %s" % x); sys.exit(2)
    if "--json" in sys.argv: import json; print(json.dumps(sorted(e)))
    else: print("\n".join(sorted(e)))
