import os, sys
sys.path[:0] = [os.path.join(os.path.dirname(__file__), "..", d) for d in ("materials", "lib")]
import matstandin as ms

data = b"\0MaterialExpressionTextureSampleParameter2D\0Brightness\0"
assert ms.has_name(data, "MaterialExpressionTextureSampleParameter2D_0")
assert ms.has_name(data, "Brightness")
assert not ms.has_name(data, "ScanlineExposureMultiplier")
assert not ms.has_name(data, "Other_0")
assert not ms.has_name(data, "Brightness_01")      # a leading zero is part of the string, not an FName number
print("OK")
