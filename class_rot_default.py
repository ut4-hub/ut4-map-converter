"""class_rot_default.py - a transform value the dump does not carry is the class default, never 0 (pure Python).

The dump writes a component property only when it differs from the class's component template.  A light placed in the editor and never turned has NO
RelativeRotation in the dump: its rotation is the template's.  Treating the missing value as 0/0/0 left the sun of FR-NecrisLohBetaoptimized and FR-Pits
horizontal (the DirectionalLight template is pitch -46) and 207 spot lights on 34 maps pointing sideways (the SpotLight template is pitch -90).
SOURCE of the values: the class default object's root component in the 5.9 editor (read 2026-12-26: DirectionalLight pitch -46.0, SpotLight pitch -90.0,
SkyLight 0).  NOT read from the original's 4.15 engine; the dumps support it (131 directional and 375 spot rotations are listed in 125 FR dumps and none of
them is exactly 0/0/0, while 4 directional and 207 spot lights have none: the omitted value is a non-zero default, a deliberate 0/0/0 would be written).
DecalActor (2026-12-26): the root DecalComponent's template rotation is pitch -90 (5.9 CDO, unconfirmed for 4.15; indirect evidence: 73 floor-arrow decals of
FR-CelticCavesV14 have no rotation in the dump and a decal lying at 0/0/0 would project sideways).  The hand-off levels stored 0/0/-0.0 for all 128 checked decals
without a dump rotation (CelticCavesV14, Loh-IV, MeltDown2025a, Crescendo, Canyon_MMT, City, Scrapyard).  Unlike a light, a decal's roll DOES matter (it turns the
pattern: arrows), so decals are compared with rot_angle (the whole rotation), lights with deviation (the beam only).
Blueprint root scale: BP_ROOT_SCALE / root_scale (FR-Mall BP_StripLight_01 0.75), used by import_gameplay.py and faithful_restore.py.
Checked on 81 public dumps: Box/Portal/AtmosphericFog roots are always stored (nothing omitted), the Landscape scale is stored except FR-City, whose landscape.json carries the template 128/128/256.
Other non-neutral 5.9 roots, read from the editor, NOT from 4.15 (unconfirmed): DirectionalLight scale 2.5, AtmosphericFog location z -100000, Landscape scale
(128,128,256), BoxReflectionCapture scale (1000,1000,400), LightmassPortal scale (10,100,100): see DEFAULT_SCALE / DEFAULT_LOC."""
import math

DEFAULT_ROT = {"DirectionalLight": (-46.0, 0.0, 0.0), "SpotLight": (-90.0, 0.0, 0.0), "DecalActor": (-90.0, 0.0, 0.0)}      # (pitch, yaw, roll); 5.9 values, 4.15 unconfirmed
DEFAULT_SCALE = {"DirectionalLight": (2.5, 2.5, 2.5), "BoxReflectionCapture": (1000.0, 1000.0, 400.0), "LightmassPortal": (10.0, 100.0, 100.0),
                 "Landscape": (128.0, 128.0, 256.0)}      # 5.9 CDO root scale, 4.15 unconfirmed; listed by default_xform_check, only the visible ones are corrected
DEFAULT_LOC = {"AtmosphericFog": (0.0, 0.0, -100000.0)}      # 5.9 CDO root location, 4.15 unconfirmed
BP_ROOT_SCALE = {"BP_StripLight_01": (0.75, 0.75, 0.75)}      # map-local Blueprint classes whose ORIGINAL asset (UE4 .uasset in the editor content tree) has a root component scale: read with the
# template parser over the 81 public maps with data (68 readable classes, ~42,000 instances): only this one (FR-Mall, 5 instances, root StaticMesh scale 0.75).
FULL_ROT = ("DecalActor",)      # classes whose roll shows (compare with rot_angle, not deviation)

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

def _quat(r):
    p, y, ro = (math.radians(v) / 2.0 for v in r)       # UE order: yaw about Z, pitch about Y, roll about X
    cp, sp, cy, sy, cr, sr = math.cos(p), math.sin(p), math.cos(y), math.sin(y), math.cos(ro), math.sin(ro)
    return (cr * sp * sy - sr * cp * cy, -cr * sp * cy - sr * cp * sy, cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy)

def rot_angle(a, b):
    """angle in degrees of the whole rotation between two (pitch, yaw, roll) rotations, roll included (a decal's arrow turns with it)"""
    qa, qb = _quat(a), _quat(b)
    d = min(1.0, abs(sum(x * y for x, y in zip(qa, qb))))
    return math.degrees(2.0 * math.acos(d))

def root_scale(cls, scale):
    """the root scale an actor of class cls gets: the dump's (a dict, even partly) is the author's, a missing one is the Blueprint template's (BP_ROOT_SCALE), else 1"""
    if scale:
        return (float(scale.get("X", 1.0)), float(scale.get("Y", 1.0)), float(scale.get("Z", 1.0)))
    return BP_ROOT_SCALE.get(base(cls)[:-2] if base(cls).endswith("_C") else base(cls), (1.0, 1.0, 1.0))
