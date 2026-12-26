"""volume_phys_plan.py - the physics values of a volume against the author's (pure; volume_set_check.py reads the editor).
Why: FR-Megapheus-v01 and FR-Nova_WIP2 are low-gravity maps (UTCustomPhysicsVolume CustomGravityScaling 0.225 / 0.18, priority 0); a volume that lost its scaling, or
a priority that differs, changes every jump (the author's high-jump links are planned with it).  The dump lists only non-default values, so a key missing there means
the class default (which the caller reads from the class default object)."""
import volume_props as vp

KEYS = (("Priority", "priority"), ("CustomGravityScaling", "custom_gravity_scaling"), ("TerminalVelocity", "terminal_velocity"))
CLASSES = ("PhysicsVolume", "UTCustomPhysicsVolume")

def problems(label, cls, dump, got, defaults):
    """dump: the author's Properties (or None), got: {key: value of our volume} (a missing key = not readable on this class), defaults: {key: class default value}.
    -> list of problem strings: one per differing or unreadable value."""
    out = []
    if cls not in CLASSES: return out
    dump = dump or {}
    for key, _py in KEYS:
        if key == "CustomGravityScaling" and cls != "UTCustomPhysicsVolume": continue
        want = dump[key] if key in dump else defaults.get(key)
        if want is None: continue
        if key not in got: out.append("%s: %s not readable" % (label, key)); continue
        if vp.norm(want) != vp.norm(got[key]): out.append("%s: %s is %s, the author's is %s" % (label, key, vp.norm(got[key]), vp.norm(want)))
    return out
