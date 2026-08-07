import struct, sys
d = open(sys.argv[1], "rb").read()
PKG_ContainsMap = 0x00020000
PKG_FilterEditorOnly = 0x80000000
print("scanning first 512 bytes for PackageFlags candidates (ContainsMap bit set):")
found = []
for o in range(20, 512, 4):
    v, = struct.unpack_from("<I", d, o)
    if v & PKG_ContainsMap and not (v & 0x0000FF00 == 0 and v == PKG_ContainsMap*10000):
        # plausible package flags: has ContainsMap, and upper byte only uses known flag bits
        found.append((o, v))
for o, v in found:
    print("  off %3d: 0x%08X  ContainsMap=%s FilterEditorOnly(cooked)=%s" % (
        o, v, bool(v & PKG_ContainsMap), bool(v & PKG_FilterEditorOnly)))
if not found:
    print("  none found with ContainsMap; dumping all uint32 off20..120:")
    for o in range(20, 120, 4):
        v, = struct.unpack_from("<I", d, o)
        print("  off %3d: 0x%08X" % (o, v))
