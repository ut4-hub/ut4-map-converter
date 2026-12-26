"""cube_dds.py -- DDS files of a dumped cube texture (dumper cubemaps/<Name>.raw + .json), pure python.
The raw is the first mip exactly as cooked: faces +X,-X,+Y,-Y,+Z,-Z one after the other, each sizeX x faceSizeY (the DDS face order too).
write_dds(raw, meta, path, variant): variant 'dx10' = DX10 header, DXGI_FORMAT_R16G16B16A16_FLOAT (PF_FloatRGBA); 'legacy' = FourCC 113
(D3DFMT_A16B16G16R16F).  Other pixel formats of the dumper (PF_B8G8R8A8, PF_FloatRGB ...) are listed in FORMATS."""
import struct, json, sys

# unreal pixel format -> (bytes per pixel, dxgi format, legacy fourcc/format id)
FORMATS = {"PF_FloatRGBA": (8, 10, 113), "PF_B8G8R8A8": (4, 87, None), "PF_A32B32G32R32F": (16, 2, 116)}
CAPS, HEIGHT, WIDTH, PIXELFORMAT, MIPMAPCOUNT = 0x1, 0x2, 0x4, 0x1000, 0x20000
def header(meta, variant="dx10"):
    bpp, dxgi, legacy = FORMATS[meta["format"]]
    w, h = int(meta["sizeX"]), int(meta["faceSizeY"])
    flags = CAPS | HEIGHT | WIDTH | PIXELFORMAT | MIPMAPCOUNT
    if variant == "dx10" or legacy is None:
        pf = struct.pack("<II4sIIIII", 32, 4, b"DX10", 0, 0, 0, 0, 0)
    else:
        pf = struct.pack("<IIIIIIII", 32, 4, legacy, 0, 0, 0, 0, 0)
    caps2 = 0x200 | 0xFC00                                   # CUBEMAP + the six face flags
    hd = struct.pack("<7I", 124, flags, h, w, 0, 0, 1) + b"\0" * 44 + pf + struct.pack("<5I", 0x1000 | 0x8, caps2, 0, 0, 0)
    assert len(hd) == 124, len(hd)
    out = b"DDS " + hd
    if variant == "dx10" or legacy is None:
        out += struct.pack("<5I", dxgi, 3, 4, 1, 0)           # dxgi format, TEXTURE2D, MISC_TEXTURECUBE, arraySize 1
    return out

def write_dds(raw_path, meta, dds_path, variant="dx10"):
    raw = open(raw_path, "rb").read()
    bpp = FORMATS[meta["format"]][0]
    face = int(meta["sizeX"]) * int(meta["faceSizeY"]) * bpp
    assert len(raw) == face * int(meta["slices"]) == int(meta["rawBytes"]), (len(raw), face, meta)
    open(dds_path, "wb").write(header(meta, variant) + raw)
    return face

if __name__ == "__main__":
    meta = json.load(open(sys.argv[1])); print(write_dds(sys.argv[1][:-5] + ".raw", meta, sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "dx10"))
