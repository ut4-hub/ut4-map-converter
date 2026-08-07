import struct, sys
d = open(sys.argv[1], "rb").read()
for i in range(26):
    o = i*4
    v, = struct.unpack_from("<i", d, o)
    u, = struct.unpack_from("<I", d, o)
    print("off %3d: %12d  0x%08X" % (o, v, u))
