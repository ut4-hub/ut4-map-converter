"""light_sum.py - the light power the bake starts with, against the source (pure Python).
The convert stage caps every point/spot light at 400 (restore_sky.py, PL_CAP) and a later step puts the authored values back; whether it did before the
bake was visible nowhere (FR-LostTree_Test, FR-Schwanstein: dark rooms, 13 lights of 10000 in the source).  rebake_prep.py prints
`LIGHT-SUM OK|WARN ...` at bake start: per light class the number of lights and the sum of their intensities in the level against the dump."""
DEFAULT = {"PointLightComponent": 5000.0, "SpotLightComponent": 5000.0, "RectLightComponent": 5000.0, "DirectionalLightComponent": 3.14159265}
CLASSES = ("PointLightComponent", "SpotLightComponent")      # compared; a directional light is only reported (the convert adds a fill light)
TOL = 0.01

def norm(s):
    """actor / component names compared without case"""
    return str(s or "").lower()

def nu(s):
    """... and without underscores (the level writes PointLight4 for the dump's PointLight_4; the author's map has both PointLight7 and PointLight_7, so exact comes first)"""
    return norm(s).replace("_", "")

def source_sums(exports, keys=None):
    """{class: (count, sum of Intensity)} of the dump's light components THAT CARRY an Intensity.  A light without one (a Blueprint's own lamp, a plain
    lamp left at the class default) has no source value to compare: counting it as 5000 made the sum differ on every map with Blueprint lamps (FR-Sprint:
    56 lamps, 280000; FR-Mall: 101 x 5000), a WARN that proved nothing.  `keys`, when given (a set), receives (actor, component) of the counted ones;
    level_sums() counts the same lamps on the level side."""
    out = {}
    for e in exports:
        t = e.get("Type")
        if t not in DEFAULT:
            continue
        P = e.get("Properties") or {}
        if P.get("bAffectsWorld") is False or P.get("bVisible") is False:
            continue
        v = P.get("Intensity")
        try: v = float(v)
        except (TypeError, ValueError): continue
        if keys is not None: keys.add((norm(e.get("Outer")), norm(e.get("Name"))))
        n, s = out.get(t, (0, 0.0))
        out[t] = (n + 1, s + v)
    return out

def _strip(lab):
    """the converter's prefixes on a restored Blueprint actor's label"""
    for pre in ("BPVAL_RESTORED_", "BPVAL_", "RESTORED_"):
        if str(lab).startswith(pre): return str(lab)[len(pre):]
    return str(lab)

def level_sums(rows, keys):
    """{class: (count, sum)} of the level's lights that the source gave a value: rows = (actor label, actor name, component name, class, intensity).
    Each source key (actor, component) is claimed by ONE level light: first an exact name (label or actor name, component name), then the restored
    Blueprint forms (label RESTORED_<actor>, or BPVAL_RESTORED_<actor>_<component> for a lamp spawned for the author's value), then a restored actor
    whose source has exactly one valued lamp (the component names differ).  A convert-added light (fill light, sky) claims nothing and is not compared."""
    out, claimed = {}, set()
    per_outer = {}
    for o, c in keys: per_outer.setdefault(o, []).append((o, c))
    joined = {norm(o + "_" + c): (o, c) for o, c in keys}
    def take(k, cls, v):
        if k in claimed: return False
        claimed.add(k); n, s = out.get(cls, (0, 0.0)); out[cls] = (n + 1, s + float(v)); return True
    rest = []
    for lab, nm, comp, cls, v in rows:
        k = next((x for x in ((norm(lab), norm(comp)), (norm(nm), norm(comp)), (norm(_strip(lab)), norm(comp))) if x in keys), None)
        if k is None and str(lab).startswith("BPVAL_"): k = joined.get(norm(_strip(lab)))
        if k is None or not take(k, cls, v): rest.append((lab, nm, comp, cls, v))
    rest2 = []
    for lab, nm, comp, cls, v in rest:                    # the same names without underscores, among the keys no exact name claimed
        k = next((kk for kk in keys if kk not in claimed and (nu(kk[0]), nu(kk[1])) in ((nu(lab), nu(comp)), (nu(nm), nu(comp)), (nu(_strip(lab)), nu(comp)))), None)
        if k is None or not take(k, cls, v): rest2.append((lab, nm, comp, cls, v))
    for lab, nm, comp, cls, v in rest2:                   # a restored actor whose one valued lamp has another component name
        for o in (norm(_strip(lab)), norm(nm)):
            if len(per_outer.get(o, ())) == 1 and take(per_outer[o][0], cls, v): break
    return out

def verdict(src, lvl, tol=TOL):
    """-> 'LIGHT-SUM OK|WARN ...' from two {class: (count, sum)} dicts."""
    bad, parts = [], []
    for c in sorted(set(src) | set(lvl)):
        sn, ss = src.get(c, (0, 0.0)); ln, ls = lvl.get(c, (0, 0.0))
        parts.append("%s source=%d/%.0f level=%d/%.0f" % (c.replace("Component", ""), sn, ss, ln, ls))
        if c in CLASSES and (sn != ln or abs(ls - ss) > tol * max(ss, 1.0)):
            bad.append(c.replace("Component", ""))
    return "LIGHT-SUM %s %s%s" % ("WARN" if bad else "OK", "; ".join(parts), (" differ: " + ",".join(bad)) if bad else "")
