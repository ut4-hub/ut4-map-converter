#!/usr/bin/env python3
"""Level A: the sampler-type repair (ue_compat.expected_sampler_type / sampler_mismatches / fix_sampler_types) on the two real cases that made the
cooked client draw the default material: M_TubaWater (a Color sample of an HDR cubemap, 5 maps) and the relocated '21 - Default' (a Normal sample of a
colour texture, FR-Ozone).  The engine is replaced by a stand-in; the real proof is the cook of a map, which no longer logs the compile error."""
import enum, os, sys, types
from unittest import mock
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
class ST(enum.Enum):
    SAMPLERTYPE_COLOR = 0; SAMPLERTYPE_GRAYSCALE = 1; SAMPLERTYPE_ALPHA = 2; SAMPLERTYPE_NORMAL = 3; SAMPLERTYPE_MASKS = 4
    SAMPLERTYPE_LINEAR_COLOR = 6; SAMPLERTYPE_LINEAR_GRAYSCALE = 7
class MEL:
    exprs = []
    @staticmethod
    def get_material_expressions(m): return MEL.exprs
un = mock.MagicMock(); un.MaterialSamplerType = ST; un.MaterialEditingLibrary = MEL
sys.modules["unreal"] = un
import ue_compat as ue
fails = []
def ok(c, w):
    print(("ok   " if c else "FAIL ") + w)
    if not c: fails.append(w)
class Tex:
    def __init__(s, path, comp, srgb): s.p, s.c, s.s = path, comp, srgb
    def get_editor_property(s, k): return {"compression_settings": "<TextureCompressionSettings.%s: 0>" % s.c, "srgb": s.s}[k]
    def get_path_name(s): return s.p
class Expr:
    def __init__(s, cls, name, tex, st): s.cls, s.n, s.t, s.st = cls, name, tex, st
    def get_class(s): return types.SimpleNamespace(get_name=lambda: s.cls)
    def get_name(s): return s.n
    def get_editor_property(s, k): return s.t if k == "texture" else s.st
    def set_editor_property(s, k, v):
        assert k == "sampler_type"; s.st = v
hdr = Tex("/Game/Outside/Overcast02_HDR3.Overcast02_HDR3", "TC_HDR", False)
col = Tex("/Game/Outside/Iceland_04_D.Iceland_04_D", "TC_DEFAULT", True)
nrm = Tex("/Game/Tuba/T_SmallWaves_N.T_SmallWaves_N", "TC_NORMALMAP", False)
gry = Tex("/Game/Tuba/T_MediumWaves_H.T_MediumWaves_H", "TC_GRAYSCALE", False)
ok(ue.expected_sampler_type(hdr) == ST.SAMPLERTYPE_LINEAR_COLOR, "HDR cubemap (not sRGB) wants Linear Color")
ok(ue.expected_sampler_type(col) == ST.SAMPLERTYPE_COLOR, "default compression with sRGB wants Color")
ok(ue.expected_sampler_type(nrm) == ST.SAMPLERTYPE_NORMAL and ue.expected_sampler_type(gry) == ST.SAMPLERTYPE_LINEAR_GRAYSCALE, "normal map / linear grayscale")
ok(ue.expected_sampler_type(None) is None and ue.expected_sampler_type(Tex("x", "TC_VECTOR_DISPLACEMENTMAP", False)) is None, "no texture / a compression it does not judge: left alone")
# M_TubaWater: the one wrong node among right ones
tuba = [Expr("MaterialExpressionTextureSample", "TS_57", nrm, ST.SAMPLERTYPE_NORMAL), Expr("MaterialExpressionTextureSample", "TS_69", gry, ST.SAMPLERTYPE_LINEAR_GRAYSCALE),
        Expr("MaterialExpressionTextureSampleParameterCube", "Cube_2", hdr, ST.SAMPLERTYPE_COLOR), Expr("MaterialExpressionAdd", "Add_1", None, None),
        Expr("MaterialExpressionTextureSample", "TS_in", None, ST.SAMPLERTYPE_COLOR)]
MEL.exprs = tuba
mm = ue.sampler_mismatches(object())
ok(len(mm) == 1 and mm[0][0].n == "Cube_2", "M_TubaWater: exactly the cubemap node is wrong")
logs = []
ok(ue.fix_sampler_types(types.SimpleNamespace(get_name=lambda: "M_TubaWater"), logs.append) == 1 and tuba[2].st == ST.SAMPLERTYPE_LINEAR_COLOR and tuba[0].st == ST.SAMPLERTYPE_NORMAL, "M_TubaWater: repaired, the right nodes untouched")
ok(ue.fix_sampler_types(object()) == 0, "second run changes nothing (idempotent)")
# 21 - Default: Normal sample of a colour texture
MEL.exprs = [Expr("MaterialExpressionTextureSample", "TS_0", col, ST.SAMPLERTYPE_NORMAL)]
ok(ue.fix_sampler_types(object()) == 1 and MEL.exprs[0].st == ST.SAMPLERTYPE_COLOR, "'21 - Default': Normal on a colour texture becomes Color")
sys.exit(1 if fails else 0)
