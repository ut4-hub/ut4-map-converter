"""xform_chain.py -- source world transform of a cooked component / actor (pure python, no engine).

A cooked level export stores a component's transform RELATIVE to its attach parent (RelativeLocation /
RelativeRotation / RelativeScale3D, with the bAbsolute* flags).  An actor whose root is attached to another
actor's component therefore records parent-space numbers; when the parent actor is not built (Landscape and
the other classes the restore never spawns) the child has to be given its WORLD transform, which is the
composition up the attach chain.  The arithmetic is FTransform's (rotation quaternion, per-axis scale,
translation; A * B = A applied first), so the result is what the 4.15 editor showed for the actor.

  world_of(exports, comp_index, props_of=None) -> (loc, rot, scale)   rot = (pitch, yaw, roll) degrees
  props_of(i) may supply a component's resolved properties (class template + instance delta); the default
  is the export's own Properties.
"""
import math, re

IDENT = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0))      # (translation, quat xyzw, scale)

def quat_of(rot):
    p, y, r = (math.radians(a % 360.0) * 0.5 for a in rot)
    sp, sy, sr, cp, cy, cr = math.sin(p), math.sin(y), math.sin(r), math.cos(p), math.cos(y), math.cos(r)
    return (cr * sp * sy - sr * cp * cy, -cr * sp * cy - sr * cp * sy, cr * cp * sy - sr * sp * cy, cr * cp * cy + sr * sp * sy)

def _norm(a):
    a = a % 360.0
    return a - 360.0 if a > 180.0 else a

def rot_of(q):
    x, y, z, w = q
    st = z * x - w * y
    yaw_y, yaw_x = 2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z)
    yaw = math.degrees(math.atan2(yaw_y, yaw_x))
    if st < -0.4999995:
        return (-90.0, yaw, _norm(-yaw - 2.0 * math.degrees(math.atan2(x, w))))
    if st > 0.4999995:
        return (90.0, yaw, _norm(yaw - 2.0 * math.degrees(math.atan2(x, w))))
    return (math.degrees(math.asin(2.0 * st)), yaw, math.degrees(math.atan2(-2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y))))

def qmul(a, b):
    ax, ay, az, aw = a; bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)

def qrot(q, v):
    x, y, z, w = q
    tx, ty, tz = 2.0 * (y * v[2] - z * v[1]), 2.0 * (z * v[0] - x * v[2]), 2.0 * (x * v[1] - y * v[0])
    return (v[0] + w * tx + (y * tz - z * ty), v[1] + w * ty + (z * tx - x * tz), v[2] + w * tz + (x * ty - y * tx))

def mul(a, b):
    """a applied first, then b (FTransform a * b)"""
    (at, aq, asc), (bt, bq, bsc) = a, b
    t = qrot(bq, (bsc[0] * at[0], bsc[1] * at[1], bsc[2] * at[2]))
    return ((t[0] + bt[0], t[1] + bt[1], t[2] + bt[2]), qmul(bq, aq), (asc[0] * bsc[0], asc[1] * bsc[1], asc[2] * bsc[2]))

def _v(d, keys, default):
    if not isinstance(d, dict):
        return default
    return tuple(float(d.get(k, dv) or 0.0) if k in d else dv for k, dv in zip(keys, default))

def rel_of(props):
    """(translation, quat, scale) of a component's relative transform"""
    p = props or {}
    loc = _v(p.get("RelativeLocation"), ("X", "Y", "Z"), (0.0, 0.0, 0.0))
    rot = _v(p.get("RelativeRotation"), ("Pitch", "Yaw", "Roll"), (0.0, 0.0, 0.0))
    sc = _v(p.get("RelativeScale3D"), ("X", "Y", "Z"), (1.0, 1.0, 1.0))
    return (loc, quat_of(rot), sc)

def ref_index(ref, n):
    if not isinstance(ref, dict):
        return None
    m = re.search(r"\.(\d+)$", ref.get("ObjectPath") or "")
    if not m:
        return None
    i = int(m.group(1))
    return i if 0 <= i < n else None

# A Landscape actor's root component has the class default scale 128,128,256 (ALandscapeProxy's constructor), not 1,1,1:
# a cooked root without RelativeScale3D means that default (FR-City).  Anything attached to such a root is scaled by it.
LANDSCAPE_DEFAULT_SCALE = (128.0, 128.0, 256.0)
def is_landscape_root(exports, ci):
    e = exports[ci]
    oi = e.get("OuterIdx")
    if e.get("Type") != "SceneComponent" or not isinstance(oi, int) or not (0 <= oi < len(exports)):
        return False
    o = exports[oi]
    if o.get("Type") not in ("Landscape", "LandscapeProxy", "LandscapeStreamingProxy"):
        return False
    r = ref_index((o.get("Properties") or {}).get("RootComponent"), len(exports))
    return r == ci if r is not None else e.get("Name") == "RootComponent0"

def world_xf(exports, ci, props_of=None, _depth=0):
    """(translation, quat, scale) of component export ci in world space"""
    props = props_of(ci) if props_of else (exports[ci].get("Properties") or {})
    rel = rel_of(props)
    if not isinstance((props or {}).get("RelativeScale3D"), dict) and is_landscape_root(exports, ci):
        rel = (rel[0], rel[1], LANDSCAPE_DEFAULT_SCALE)
    pi = ref_index((props or {}).get("AttachParent"), len(exports))
    if pi is None or pi == ci or _depth > 64:
        return rel
    par = world_xf(exports, pi, props_of, _depth + 1)
    w = mul(rel, par)
    t, q, s = w
    if props.get("bAbsoluteLocation"): t = rel[0]
    if props.get("bAbsoluteRotation"): q = rel[1]
    if props.get("bAbsoluteScale"): s = rel[2]
    return (t, q, s)

def world_of(exports, ci, props_of=None):
    t, q, s = world_xf(exports, ci, props_of)
    return t, rot_of(q), s

def attach_parent_actor(exports, ci):
    """(parent actor export index, parent component export index) when component ci is attached to a
    component of ANOTHER actor, else None"""
    props = exports[ci].get("Properties") or {}
    pi = ref_index(props.get("AttachParent"), len(exports))
    if pi is None:
        return None
    if exports[pi].get("OuterIdx") == exports[ci].get("OuterIdx"):
        return None
    return exports[pi].get("OuterIdx"), pi

if __name__ == "__main__":
    # self-test: rotator <-> quaternion round trip and one composition with a known answer
    for r in ((0, 0, 0), (10, 20, 30), (-45, 170, -80), (90, 30, 0), (-90, 10, 20), (0, -179.5, 0)):
        b = rot_of(quat_of(r)); q1, q2 = quat_of(r), quat_of(b)
        assert abs(abs(sum(a * c for a, c in zip(q1, q2))) - 1.0) < 1e-9, (r, b)
    # child at (100,0,0) under a parent at (1000,2000,3000) yawed 90 and scaled 2 -> (1000, 2200, 3000)
    w = mul(((100.0, 0.0, 0.0), quat_of((0, 0, 0)), (1.0, 1.0, 1.0)), ((1000.0, 2000.0, 3000.0), quat_of((0, 90, 0)), (2.0, 2.0, 2.0)))
    assert max(abs(a - b) for a, b in zip(w[0], (1000.0, 2200.0, 3000.0))) < 1e-6, w
    assert abs(rot_of(w[1])[1] - 90.0) < 1e-6
    # a component at (10,0,1) under a Landscape root at (-31311,-31760,0) that has no RelativeScale3D -> x -31311 + 10*128
    ex = [{"Type": "Landscape", "Name": "Landscape_0", "Properties": {"RootComponent": {"ObjectPath": "x.1"}}},
          {"Type": "SceneComponent", "Name": "RootComponent0", "OuterIdx": 0, "Properties": {"RelativeLocation": {"X": -31311.0, "Y": -31760.0, "Z": 0.0}}},
          {"Type": "StaticMeshComponent", "Name": "c", "OuterIdx": 3, "Properties": {"RelativeLocation": {"X": 10.0, "Y": 0.0, "Z": 1.0}, "AttachParent": {"ObjectPath": "x.1"}}},
          {"Type": "StaticMeshActor", "Name": "a", "Properties": {}}]
    t, r, sc = world_of(ex, 2)
    assert max(abs(a - b) for a, b in zip(t, (-31311.0 + 1280.0, -31760.0, 256.0))) < 1e-6 and sc == (128.0, 128.0, 256.0), (t, sc)
    ex[1]["Properties"]["RelativeScale3D"] = {"X": 100.0, "Y": 100.0, "Z": 100.0}
    assert world_of(ex, 2)[0][0] == -31311.0 + 1000.0
    print("xform_chain self-test ok")
