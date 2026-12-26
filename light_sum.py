"""light_sum.py - the light power the bake starts with, against the source (pure Python).
The convert stage caps every point/spot light at 400 (restore_sky.py, PL_CAP) and a later step puts the authored values back; whether it did before the
bake was visible nowhere (FR-LostTree_Test, FR-Schwanstein: dark rooms, 13 lights of 10000 in the source).  rebake_prep.py prints
`LIGHT-SUM OK|WARN ...` at bake start: per light class the number of lights and the sum of their intensities in the level against the dump."""
DEFAULT = {"PointLightComponent": 5000.0, "SpotLightComponent": 5000.0, "RectLightComponent": 5000.0, "DirectionalLightComponent": 3.14159265}
CLASSES = ("PointLightComponent", "SpotLightComponent")      # compared; a directional light is only reported (the convert adds a fill light)
TOL = 0.01

def source_sums(exports):
    """{class: (count, sum of Intensity)} of the dump's light components; an Intensity the dump does not carry is the class default (4.15)."""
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
        except (TypeError, ValueError): v = DEFAULT[t]
        n, s = out.get(t, (0, 0.0))
        out[t] = (n + 1, s + v)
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
