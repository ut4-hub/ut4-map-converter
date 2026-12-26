"""liquid_match.py - does a mesh/material name name a liquid surface?  Pure Python (no unreal): tests run offline.

force_collision.py used `keyword in lowercased_name` for the liquid keywords.  Short keywords sit inside many ordinary words:
tar in tarp / star / altar / Alcantara / testarea, oil in coil / spoils / boiler / soil / tinfoil, goo in good / goose.  A mesh
or material with such a name was made passable and pawns fell through it (FR-MoonPatrol Sphere2, material Tarp).

Rule: the name is split into tokens at every non-alphanumeric character, at camelCase steps and at letter/digit steps.
 - a LONG keyword (5+ letters, plus lava) matches inside a token (SM_ChocolateWaterfall, waterfall1, interiorlava, CWLwater);
 - a SHORT keyword (tar, oil, goo, mud, acid, ooze, pool) matches a whole token, or a whole token + a liquid word glued on
   (tarpit, oilpool, mudpit, oilpond); tarp, altar, coil, spoils, good stay out;
 - a few names that carry a long keyword but are not a surface you wade in (waterfog, underwater, watertank...) are denied.
Keywords come from MAPPORT_LIQUID_KEYWORDS as before; a keyword with an underscore (plasma_pool) matches consecutive tokens."""
import re

DEFAULT_KW = ("chocolate,water,waterfall,lava,slime,goo,ooze,acid,liquid,fluid,mud,sewage,"
              "swamp,magma,tar,oil,pool,puddle,coolant,plasma_pool")
LONG_MIN = 5
LONG_EXTRA = ("lava",)
GLUE = ("pool", "pit", "pond", "lake", "river", "surf", "surface", "plane", "puddle", "fall", "falls", "stream", "spill", "drip")
DENY = ("waterfog", "underwater", "watertank", "watertap", "watertower", "waterpipe", "waterbottle", "watercooler", "waterproof",
        "watermelon", "waterglass")

def tokens(name):
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)          # camelCase steps
    s = re.sub(r"([A-Za-z])([0-9])", r"\1 \2", s)          # letter/digit steps
    s = re.sub(r"([0-9])([A-Za-z])", r"\1 \2", s)
    return [t for t in re.split(r"[^A-Za-z0-9]+", s.lower()) if t]

def keywords(env=None):
    raw = DEFAULT_KW if env is None else env
    return [w.strip().lower() for w in raw.split(",") if w.strip()]

def match(name, kws):
    """the first keyword that name carries as a liquid word, else None"""
    low = name.lower()
    if any(d in low for d in DENY):
        return None
    toks = tokens(name)
    if not toks:
        return None
    for kw in kws:
        parts = kw.split("_")
        if len(parts) > 1:                                   # plasma_pool: consecutive tokens
            for i in range(len(toks) - len(parts) + 1):
                if toks[i:i + len(parts)] == parts:
                    return kw
            continue
        if len(kw) >= LONG_MIN or kw in LONG_EXTRA:
            if any(kw in t for t in toks):
                return kw
        else:
            for t in toks:
                if t == kw or (t.startswith(kw) and t[len(kw):] in GLUE):
                    return kw
    return None
