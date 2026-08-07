import struct, sys, re
d = open(sys.argv[1], "rb").read()
# FolderName FString "None": length prefix 0x05 then b"None\0", PackageFlags follows
m = re.search(b"\x05\x00\x00\x00None\x00", d)
if not m:
    print("FolderName 'None' marker not found; trying generic scan")
else:
    off = m.end()
    flags, = struct.unpack_from("<I", d, off)
    print("FolderName 'None' at %d, PackageFlags at %d = 0x%08X" % (m.start(), off, flags))
    print("  PKG_FilterEditorOnly (0x80000000, cooked): %s" % bool(flags & 0x80000000))
    print("  PKG_ContainsMap      (0x00020000):         %s" % bool(flags & 0x00020000))
    print("  PKG_Cooked           (0x00000200):         %s" % bool(flags & 0x00000200))
    print("VERDICT:", "UNCOOKED (editor-editable)" if not (flags & 0x80000000) else "COOKED")
