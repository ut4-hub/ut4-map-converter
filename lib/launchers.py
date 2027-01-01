"""launchers.py (pure) - a map-local "launcher" Blueprint (a trigger box that throws a character with the velocity in a
variable, FR-U-Party FreeJump) gets a stock jump pad standing in: the script itself is not restored.

A class counts when its dump shows all of: an OnComponentBeginOverlap binding, a cast of the other actor to a character,
and a class-default vector variable named like a velocity (Boost, Launch, Impulse, JumpVelocity ...) pointing upwards."""
import re

NAME_RX = re.compile(r"boost|launch|impulse|jumpvel|velocity", re.I)
GRAVITY = 980.0

def _vec(v):
    if isinstance(v, dict) and set("XYZ") <= set(v):
        return (float(v["X"]), float(v["Y"]), float(v["Z"]))
    return None

def launch_variable(class_exports):
    """-> (name, default (x,y,z)) of the velocity variable of a launcher class, else None"""
    binds = any(b.get("DelegatePropertyName") == "OnComponentBeginOverlap" for e in class_exports
                if e.get("Type") == "ComponentDelegateBinding"
                for b in (e.get("Properties") or {}).get("ComponentDelegateBindings") or [])
    casts = any(re.match(r"K2Node_DynamicCast_As\w*Character", str(e.get("Name", ""))) for e in class_exports)
    if not (binds and casts):
        return None
    for e in class_exports:
        if str(e.get("Name", "")).startswith("Default__"):
            for k, v in (e.get("Properties") or {}).items():
                if NAME_RX.search(k) and _vec(v):
                    return k, _vec(v)
    return None

def pad_values(velocity):
    """-> (JumpTarget relative to the pad, JumpTime) for which AUTJumpPad::CalculateJumpVelocity returns velocity.
    The engine's formula: Vz = Target.z / t + g*t/2, Vxy = Target.xy / t.  t = time to the apex."""
    vx, vy, vz = velocity
    t = max(vz / GRAVITY, 0.2)
    return (vx * t, vy * t, vz * t - 0.5 * GRAVITY * t * t), t

def launch_of(actor_plan, class_dumps):
    """-> {"velocity", "variable", "loc", "extent"} for one planned actor (bp_templates.plan_actors), else None.
    class_dumps: bp_templates.ClassDumps.  The instance value wins over the class default."""
    found = None
    for cp in actor_plan.get("chain") or [actor_plan["class"]]:
        d = class_dumps.get(cp)
        found = d and launch_variable(d.ex)
        if found:
            break
    if not found:
        return None
    name, default = found
    v = _vec((actor_plan.get("actor_props") or {}).get(name)) or default
    box = next((c for c in actor_plan["comps"] if c["class"].rsplit(".", 1)[-1] == "BoxComponent"), None)
    if box is None or v[2] < 300.0:
        return None
    ext = _vec((box.get("props") or {}).get("BoxExtent")) or (32.0, 32.0, 32.0)
    sc = box["world"]["scale"]
    return {"velocity": v, "variable": name, "loc": tuple(box["world"]["loc"]), "extent": tuple(abs(ext[i] * sc[i]) for i in range(3))}
