#!/usr/bin/env python3
"""Read-only index of UE4 cooked packages (header ranges only, never the bulk data).  Two kinds of record on stdout (JSON lines):
  {"pkg", "class": "Material"|"MaterialInstanceConstant", "textures": [texture packages], "expr": {class: n}, "parent": pkg}
  {"pkg", "class": "Texture", "tc": ["TC_Masks", ...]}      (the compression names present in the texture's name table)
Used to find the STOCK TWIN of an author material (an author copy of a stock material keeps the same texture list and the same
expression objects) and to tell mask / data textures from colour ones.  Packages in the UE5 header format are skipped (counted
on stderr).  usage: stock_index.py CONTENT_ROOT > index.jsonl"""
import os, sys, struct, json, re

def fstr(b, o):
    n = struct.unpack_from("<i", b, o)[0]; o += 4
    if n == 0: return "", o
    if n < 0:
        n = -n; return b[o:o + 2 * n - 2].decode("utf-16le", "replace"), o + 2 * n
    return b[o:o + n - 1].decode("latin1"), o + n

TEXTURE_CLASSES = ("Texture2D", "TextureCube", "TextureRenderTarget2D", "TextureCube", "VolumeTexture", "Texture")

def parse(path):
    """-> (names, imports, exports) or None.  imports: (class, object name, outer index); exports: (class, object name, outer)"""
    sz = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(4096)
        if len(head) < 64 or struct.unpack_from("<I", head, 0)[0] != 0x9E2A83C1: return None
        o = 4; lv = struct.unpack_from("<i", head, o)[0]; o += 4
        if lv < -7: return None
        if lv != -4: o += 4                  # LegacyUE3Version
        ue4v = struct.unpack_from("<i", head, o)[0]
        o += 8                               # FileVersionUE4, licensee
        if lv <= -2:
            n = struct.unpack_from("<i", head, o)[0]; o += 4
            for _ in range(n):
                o += 20
                if lv > -6: _, o = fstr(head, o)
        o += 4                               # TotalHeaderSize
        _, o = fstr(head, o)
        o += 4                               # PackageFlags
        if ue4v >= 459:                      # VER_UE4_SERIALIZE_TEXT_IN_PACKAGES: gatherable text counts sit after the name table
            (ncount, noff, gcount, goff, ecount, eoff, icount, ioff, doff) = struct.unpack_from("<9i", head, o)
        else:
            (ncount, noff, ecount, eoff, icount, ioff, doff) = struct.unpack_from("<7i", head, o)
        f.seek(0); blob = f.read(min(sz, doff + 64))
    names = None
    for tr in ((4, 8, 0) if ue4v >= 504 else (0, 8, 4)):        # name records carry 0 / 8 / 4 bytes (flags, hashes) by package version
        try:
            ns = []; p = noff
            for _ in range(ncount):
                s_, p = fstr(blob, p); p += tr; ns.append(s_)
            if p <= min(ioff, eoff, doff) and p >= noff:
                names = ns; break
        except Exception:
            continue
    if names is None: raise ValueError("name table")
    nm = lambda i: names[i] if 0 <= i < len(names) else "?"
    imps = []; p = ioff
    for _ in range(icount):
        cpi, cpn, cni, cnn, outer, oni, onn = struct.unpack_from("<iiiiiii", blob, p); p += 28
        imps.append((nm(cni), nm(oni), outer))
    esz = (doff - eoff) // ecount if ecount else 0
    exps = []; p = eoff
    for _ in range(ecount):
        cls, sup, outer, oni, onn = struct.unpack_from("<iiiii", blob, p); p += esz
        cname = imps[-cls - 1][1] if cls < 0 and -cls - 1 < len(imps) else "<exp%d>" % cls
        exps.append((cname, nm(oni), outer))
    return names, imps, exps

def imp_pkg(imps, i):
    k = -i - 1
    while 0 <= k < len(imps) and imps[k][0] != "Package":
        k = -imps[k][2] - 1 if imps[k][2] < 0 else -1
    return imps[k][1] if 0 <= k < len(imps) else ""

def main(root):
    skipped = 0
    for dp, dn, fn in os.walk(root):
        for f in fn:
            if not f.endswith(".uasset"): continue
            full = os.path.join(dp, f)
            pkg = "/Game/" + os.path.relpath(full, root)[:-7].replace(os.sep, "/")
            try:
                r = parse(full)
                if r is None: skipped += 1; continue
                names, imps, exps = r
                top = [e[0] for e in exps if e[2] == 0]
                cls = next((c for c in top if c in ("Material", "MaterialInstanceConstant")), None) or next((c for c in top if c in TEXTURE_CLASSES), "")
                if cls in TEXTURE_CLASSES:
                    print(json.dumps({"pkg": pkg, "class": "Texture", "tc": sorted(n for n in names if n.startswith("TC_"))})); continue
                if cls not in ("Material", "MaterialInstanceConstant"): continue
                texs = sorted(set(imp_pkg(imps, -k - 1) for k, i in enumerate(imps) if i[0] in TEXTURE_CLASSES))
                parent = [imp_pkg(imps, -k - 1) for k, i in enumerate(imps) if i[0] in ("Material", "MaterialInstanceConstant") and imp_pkg(imps, -k - 1) != pkg]
                ex = {}
                for e in exps:
                    if e[0].startswith("MaterialExpression"): ex[e[0]] = ex.get(e[0], 0) + 1
                print(json.dumps({"pkg": pkg, "class": cls, "textures": texs, "expr": ex, "parents": parent}))
            except Exception as err:
                try:                       # a texture whose summary this reader does not follow: names by pattern
                    with open(full, "rb") as fh: raw = fh.read(262144)
                    if b"Texture2D" in raw[:8192] or b"TextureCube" in raw[:8192]:
                        print(json.dumps({"pkg": pkg, "class": "Texture", "tc": sorted(set(x.decode() for x in re.findall(rb"TC_[A-Za-z0-9]+", raw)))})); continue
                except Exception:
                    pass
                print(json.dumps({"pkg": pkg, "error": repr(err)[:100]}), file=sys.stderr)
    print("skipped UE5-format packages: %d" % skipped, file=sys.stderr)

if __name__ == "__main__":
    main(sys.argv[1])
