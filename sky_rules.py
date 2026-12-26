"""sky_rules.py -- the pure decisions of the sky guard that do not need the engine (level A tests them).
material_verdict(slot_material_name, parent_chain_names, texture_issues) -> None or why the slot cannot show the sky's look
sky_line(sk, n, m, ok_components, problems)  -> the one SKY-ACTOR-CHECK line"""
import os

def gate_holds():
    """MAPPORT_SKY_GATE=hold: a failing sky check says FAIL (buildwarn_lines.sh picks it and the map is held); default: WARN, not picked, until the
    guard has run with 0 false alarms on the stock maps (coordinator, 2026-12-25)."""
    return os.environ.get("MAPPORT_SKY_GATE", "warn") == "hold"

DEFAULT_MATS = ("worldgridmaterial", "defaultmaterial", "default_material", "defaultsurfacematerial")
STANDIN_MATS = ("m_rock_sandstone",)         # the converter's stand-in when a material could not be rebuilt: never right on a sky

def material_verdict(name, parents=(), texture_issues=()):
    if name is None:
        return "no material"
    if name.lower() in DEFAULT_MATS:
        return "default material (%s)" % name
    for p in parents:
        if p and p.lower() in STANDIN_MATS:
            return "stand-in material (%s): the real one could not be built" % p
    if texture_issues:
        return "; ".join(sorted(set(texture_issues))[:3])
    return None

def sky_line(sk, n, m, ok_components, problems, hold=None):
    ok = bool(ok_components) and not problems
    hold = gate_holds() if hold is None else hold
    return "SKY-ACTOR-CHECK %s %s: %d of %d components (%s)%s" % (
        "OK" if ok else ("FAIL" if hold else "WARN (would FAIL)"), sk["actor"], n, m, ("Blueprint " if sk.get("bp") else "") + sk["class"].rsplit(".", 1)[-1],
        (" MATERIAL: " + " | ".join(problems[:3])) if problems else "")

def missing_overrides(expect, have):
    """expect: material packages the source sets on the sky mesh; have: packages the live components carry (any case).  -> problem strings"""
    h = set(x.lower() for x in have)
    shown = ", ".join(sorted(x.rsplit("/", 1)[-1] for x in have)) or "nothing"
    return ["source material %s is not on the actor (it shows %s)" % (e.rsplit("/", 1)[-1], shown) for e in (expect or []) if e.lower() not in h]

STOCK_SKY_BP = ("BP_Sky_Sphere_C",)       # Epic's engine sky sphere Blueprint: the converter does not place it, the level's own sky stands in for it

def covered_by_level_sky(sk, level_classes):
    """A sky source that is NOT in the level is still fine when the level has a sky of its own: a SkyAtmosphere replaces a sky MESH (non-Blueprint
    source: 12 of 61 built maps, the client pictures of FR-Chill_V2, FR-RAILROADS show a right sky), and a SkyLight stands in for the stock
    BP_Sky_Sphere_C (FR-Coastal, FR-D-Day-v3, FR-ChurchAttackA3).  A Blueprint of the map itself (Rotating_Skybox_Face2_C) is never covered: that is
    the black sky.  -> text of the covering sky, or None."""
    lc = set(level_classes)
    leaf = sk["class"].rsplit(".", 1)[-1]
    if not sk.get("bp") and "SkyAtmosphere" in lc:
        return "SkyAtmosphere"
    if leaf in STOCK_SKY_BP and ("SkyAtmosphere" in lc or "SkyLight" in lc):
        return "SkyAtmosphere" if "SkyAtmosphere" in lc else "SkyLight"
    return None
