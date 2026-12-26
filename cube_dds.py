"""cube_dds.py -- DDS files of a dumped cube texture (dumper cubemaps/<Name>.raw + .json), pure python.
The raw is the first mip exactly as cooked: faces +X,-X,+Y,-Y,+Z,-Z one after the other, each sizeX x faceSizeY (the DDS face order too).
write_dds(raw, meta, path, variant): variant 'dx10' = DX10 header, DXGI_FORMAT_R16G16B16A16_FLOAT (PF_FloatRGBA); 'legacy' = FourCC 113
(D3DFMT_A16B16G16R16F).  Other pixel formats of the dumper (PF_B8G8R8A8, PF_FloatRGB ...) are listed in FORMATS."""
import struct, json, sys

# unreal pixel format -> (bytes per pixel, dxgi format, legacy fourcc/format id)
FORMATS = {"PF_FloatRGBA": (8, 10, 113), "PF_B8G8R8A8": (4, 87, None), "PF_A32B32G32R32F": (16, 2, 116)}
# block-compressed formats (the dumper writes the cooked blocks of the first mip): (bytes per 4x4 block, dxgi format, legacy fourcc)
BLOCK = {"PF_DXT1": (8, 71, b"DXT1"), "PF_DXT3": (16, 74, b"DXT3"), "PF_DXT5": (16, 77, b"DXT5"), "PF_BC4": (8, 80, b"ATI1"), "PF_BC5": (16, 83, b"ATI2")}
def face_bytes(meta):
    w, h = int(meta["sizeX"]), int(meta["faceSizeY"])
    if meta["format"] in BLOCK:
        return ((w + 3) // 4) * ((h + 3) // 4) * BLOCK[meta["format"]][0]
    return w * h * FORMATS[meta["format"]][0]
def supported(fmt):
    return fmt in FORMATS or fmt in BLOCK
CAPS, HEIGHT, WIDTH, PIXELFORMAT, MIPMAPCOUNT = 0x1, 0x2, 0x4, 0x1000, 0x20000
def header(meta, variant="dx10"):
    blk = meta["format"] in BLOCK
    if blk:
        _b, dxgi, cc = BLOCK[meta["format"]]; legacy = int.from_bytes(cc, "little")
    else:
        bpp, dxgi, legacy = FORMATS[meta["format"]]
    w, h = int(meta["sizeX"]), int(meta["faceSizeY"])
    flags = CAPS | HEIGHT | WIDTH | PIXELFORMAT | MIPMAPCOUNT | (0x80000 if blk else 0)       # LINEARSIZE for blocks
    if variant == "dx10" or legacy is None:
        pf = struct.pack("<II4sIIIII", 32, 4, b"DX10", 0, 0, 0, 0, 0)
    else:
        pf = struct.pack("<IIIIIIII", 32, 4, legacy, 0, 0, 0, 0, 0)
    caps2 = 0x200 | 0xFC00                                   # CUBEMAP + the six face flags
    hd = struct.pack("<7I", 124, flags, h, w, face_bytes(meta) if blk else 0, 0, 1) + b"\0" * 44 + pf + struct.pack("<5I", 0x1000 | 0x8, caps2, 0, 0, 0)
    assert len(hd) == 124, len(hd)
    out = b"DDS " + hd
    if variant == "dx10" or legacy is None:
        out += struct.pack("<5I", dxgi, 3, 4, 1, 0)           # dxgi format, TEXTURE2D, MISC_TEXTURECUBE, arraySize 1
    return out

def write_dds(raw_path, meta, dds_path, variant="dx10"):
    raw = open(raw_path, "rb").read()
    face = face_bytes(meta)
    assert len(raw) == face * int(meta["slices"]) == int(meta["rawBytes"]), (len(raw), face, meta)
    open(dds_path, "wb").write(header(meta, variant) + raw)
    return face

if __name__ == "__main__":
    meta = json.load(open(sys.argv[1])); print(write_dds(sys.argv[1][:-5] + ".raw", meta, sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "dx10"))
