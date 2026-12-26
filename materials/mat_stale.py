#!/usr/bin/env python3
"""mat_stale.py <materials dir (recovered-assets/<Map>/materials or mapsrc/materials)> <cooked Content dir>

MAT-DECISION-CHECK OK|FAIL n of m: author materials whose colour rule says TWIN (stock twin) or REBASE (another base texture) but whose cooked asset is
still the plain M_RecoveredPBR instance that took a mask as colour (FR-Gardens01/02/03 M_Shell_Rock2: black rocks with white speckles, 2026-12-26: the
asset made before the rule existed was kept by the build).  A repair (mat_upgrade2.sh, REPAIR_MAT default) rebuilds them.  Pure python, no editor."""
import sys, os, json, glob
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def stale(mat_dir, content_dir, decide=None):
    if decide is None:
        import matcolor as C; decide = lambda j: C.decide(j, {})
    bad, n = [], 0
    for f in sorted(glob.glob(os.path.join(mat_dir, "*.json"))):
        try: j = json.load(open(f))
        except Exception: continue
        if j.get("type") != "Material": continue
        P = (j.get("properties") or {}).get("Properties") or {}
        if str(P.get("BlendMode", "")).split("::")[-1] not in ("", "None", "BLEND_Opaque") or "Unlit" in str(P.get("ShadingModel", "")): continue
        try: d = decide(j)
        except Exception: continue
        a = d.get("action")
        if a not in ("TWIN", "REBASE"): continue
        t = (j.get("target") or "").replace("/Game/", "", 1); p = os.path.join(content_dir, t + ".uasset")
        try:
            import case_fold; p = case_fold.asset_file(content_dir, "/Game/" + t)
        except ImportError: pass
        if not os.path.exists(p) and t.startswith("maps/"): p = os.path.join(content_dir, "Maps/" + t[5:] + ".uasset")
        if not os.path.exists(p): continue
        n += 1; data = open(p, "rb").read()
        if b"M_RecoveredPBR" not in data and b"M_Rock_Sandstone" not in data: continue    # our stand-in parents (the PBR master or the sandstone default)
        if a == "TWIN" or (d.get("base") and os.path.basename(str(d["base"])).encode() not in data):
            bad.append("%s:%s" % (os.path.basename(f)[:-5], a))
    return bad, n

if __name__ == "__main__":
    bad, n = stale(sys.argv[1], sys.argv[2])
    print("MAT-DECISION-CHECK %s %d of %d decided author materials are still the old stand-in%s" % ("FAIL" if bad else "OK", len(bad), n, ": " + " ".join(bad[:6]) if bad else ""))
