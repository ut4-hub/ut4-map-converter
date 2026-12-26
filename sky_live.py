"""sky_live.py -- the live (editor) half of SKY-ACTOR-CHECK, shared by restore_bp_actors.py (one map) and sky_batch_check.py (many maps, read-only).

live_sky(actor)            -> (comps [(mesh asset name, movable)], has RotatingMovementComponent, material problems [str])
material_problem(mat)      -> None, or why a material cannot show its look: none / default material / a texture that is not there
Pure decisions (which actors are sky, n of m) live in bp_templates (sky_judge, sky_sources, sky_count)."""
import unreal
import sky_rules as sr

DEFAULT_TEX = ("defaulttexture", "t_default", "defaultwhite", "defaultdiffuse", "worldgrid", "defaultcheckers", "checker")

def _name(o):
    try: return o.get_name()
    except Exception: return ""

def _tex_problems(mat):
    out = []
    try:                                   # a MaterialInstanceConstant: the texture parameters it sets
        for tp in (mat.get_editor_property("texture_parameter_values") or []):
            v = tp.get_editor_property("parameter_value")
            nm = str(tp.get_editor_property("parameter_info").get_editor_property("name"))
            if v is None: out.append("texture parameter %s unresolved" % nm)
            elif any(d in _name(v).lower() for d in DEFAULT_TEX): out.append("texture parameter %s is the default texture" % nm)
    except Exception:
        pass
    try:                                   # a Material: its texture samples
        col = mat.get_editor_property("expression_collection")
        for ex in (col.get_editor_property("expressions") or []):
            if isinstance(ex, (unreal.MaterialExpressionTextureSample, unreal.MaterialExpressionTextureSampleParameter)):
                t = ex.get_editor_property("texture")
                if t is None: out.append("texture sample %s has no texture" % _name(ex))
                elif any(d in _name(t).lower() for d in DEFAULT_TEX): out.append("texture sample %s is the default texture" % _name(ex))
    except Exception:
        pass
    try:                                   # the parent of an instance
        par = mat.get_editor_property("parent")
        if par is not None and par is not mat:
            out += _tex_problems(par)
    except Exception:
        pass
    return out

def _chain(mat):
    seen = []
    while mat is not None and mat not in seen and len(seen) < 8:
        seen.append(mat)
        try: mat = mat.get_editor_property("parent")
        except Exception: break
    return seen

def material_problem(mat):
    if mat is None:
        return sr.material_verdict(None)
    return sr.material_verdict(_name(mat), [_name(c) for c in _chain(mat)], _tex_problems(mat))

def live_sky(la, expect=None):
    """expect: material packages the SOURCE level sets on the actor's mesh components (sky_sources "mats"); one that no component of the live
    actor carries (the override was lost: FR-8-Ball shows the mesh's own checker material) is a problem"""
    comps, probs, have = [], [], set()
    for c in la.get_components_by_class(unreal.StaticMeshComponent):
        try:
            sm = c.get_editor_property("static_mesh")
            if sm is None:
                continue
            comps.append((sm.get_name(), c.get_editor_property("mobility") == unreal.ComponentMobility.MOVABLE))
            for i, mat in enumerate(c.get_materials()):
                if mat is not None:
                    have.add(mat.get_path_name().split(".")[0].lower())
                pr = material_problem(mat)
                if pr:
                    probs.append("%s[%d]: %s" % (c.get_name(), i, pr))
        except Exception:
            pass
    mover = any(True for _c in la.get_components_by_class(unreal.RotatingMovementComponent))
    probs += sr.missing_overrides(expect, have)
    return comps, mover, probs
