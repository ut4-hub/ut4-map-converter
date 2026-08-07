import struct, sys
p = sys.argv[1]
d = open(p, "rb").read()
print("file:", p)
print("size:", len(d))
tag, = struct.unpack_from("<I", d, 0)
print("tag: 0x%08X (expect 0x9E2A83C1)" % tag)
legver, = struct.unpack_from("<i", d, 4); off = 8
if legver != -4: off += 4    # LegacyUE3Version (skip if not -4)
ver, = struct.unpack_from("<i", d, off); off += 4          # FileVersionUE4
ver5 = None
if legver <= -8:
    ver5, = struct.unpack_from("<i", d, off); off += 4     # FileVersionUE5 (UE5 only)
verlic, = struct.unpack_from("<i", d, off); off += 4       # FileVersionLicenseeUE4
ncv, = struct.unpack_from("<i", d, off); off += 4          # custom version count
off += ncv * 20                                            # skip custom versions (guid16+int4)
tot, = struct.unpack_from("<i", d, off); off += 4          # TotalHeaderSize
print("FileVersionUE5:", ver5)
print("LegacyFileVersion:", legver, "FileVersionUE4:", ver, "customVersions:", ncv, "TotalHeaderSize:", tot)
# FolderName (FString)
fl, = struct.unpack_from("<i", d, off); off += 4
if fl >= 0:
    off += fl
else:
    off += (-fl) * 2
flags, = struct.unpack_from("<I", d, off); off += 4        # PackageFlags
PKG_FilterEditorOnly = 0x80000000
PKG_Cooked = 0x00000200
print("PackageFlags: 0x%08X" % flags)
print("  PKG_FilterEditorOnly (cooked, bit31): %s" % bool(flags & PKG_FilterEditorOnly))
print("  PKG_Cooked (bit9):                     %s" % bool(flags & PKG_Cooked))
print("VERDICT:", "UNCOOKED/editable" if not (flags & PKG_FilterEditorOnly) else "COOKED")
