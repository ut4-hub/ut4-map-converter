"""class_rot_default.py - a transform value the dump does not carry is the class default, never 0 (pure Python).

The dump writes a component property only when it differs from the class's component template.  A light placed in the editor and never turned has NO
RelativeRotation in the dump: its rotation is the template's.  Treating the missing value as 0/0/0 left the sun of FR-NecrisLohBetaoptimized and FR-Pits
horizontal (the DirectionalLight template is pitch -46) and 207 spot lights on 34 maps pointing sideways (the SpotLight template is pitch -90).
SOURCE of the values: the class default object's root component in the 5.9 editor (read 2026-12-26: DirectionalLight pitch -46.0, SpotLight pitch -90.0,
SkyLight 0).  NOT read from the original's 4.15 engine; the dumps support it (131 directional and 375 spot rotations are listed in 125 FR dumps and none of
them is exactly 0/0/0, while 4 directional and 207 spot lights have none: the omitted value is a non-zero default, a deliberate 0/0/0 would be written).
Lights only so far; other classes (decals, Blueprint component templates) are a second step."""
import math

DEFAULT_ROT = {"DirectionalLight": (-46.0, 0.0, 0.0), "SpotLight": (-90.0, 0.0, 0.0)}      # (pitch, yaw, roll)

def base(cls):
    return str(cls or "").rsplit(".", 1)[-1].rsplit("'", 1)[0].split("/")[-1]

def expected(cls, rot):
    """rot = the dump's RelativeRotation dict or None/{}: -> (pitch, yaw, roll); a dict (even partly) is the author's, a missing one the class default"""
    if rot:
        return (float(rot.get("Pitch", 0.0)), float(rot.get("Yaw", 0.0)), float(rot.get("Roll", 0.0)))
    return DEFAULT_ROT.get(base(cls), (0.0, 0.0, 0.0))

def forward(p, y):
    p, y = math.radians(p), math.radians(y)
    return (math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p))

def deviation(a, b):
    """angle in degrees between the directions two (pitch, yaw, roll) rotations point a light along (roll does not turn the beam)"""
    fa, fb = forward(a[0], a[1]), forward(b[0], b[1])
    d = max(-1.0, min(1.0, sum(x * y for x, y in zip(fa, fb))))
    return math.degrees(math.acos(d))
