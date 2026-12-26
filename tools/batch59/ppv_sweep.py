#!/usr/bin/env python3
"""List the PostProcessVolumes of mapsrc sources and what the old lights_fix.py step kept of them.
usage: ppv_sweep.py mapsrc-out-dir [release.tsv]   (read only)"""
import json, os, sys
KEPT = {"FilmToe","BloomIntensity","ScreenSpaceReflectionIntensity","VignetteIntensity","MotionBlurAmount",
        "AmbientOcclusionIntensity","AmbientOcclusionRadius","SceneFringeIntensity","LensFlareIntensity",
        "AmbientCubemap","AmbientCubemapIntensity","AutoExposureMinBrightness","AutoExposureMaxBrightness","AutoExposureBias"}
KEY = ("IndirectLightingIntensity","IndirectLightingColor","SceneColorTint","AutoExposureMinBrightness","AutoExposureMaxBrightness",
       "ColorGamma","ColorContrast","ColorSaturation","ColorGain","ColorOffset","AutoExposureMethod","WhiteTemp")
def ppvs(path):
    d = json.load(open(path))
    out = []
    for a in d.get("actors", []) + d.get("level_objects", []):
        if str(a.get("class", "")).endswith("PostProcessVolume"):
            p = a.get("props", {}); s = p.get("Settings", {}) or {}
            ov = sorted(k[10:] for k, v in s.items() if k.startswith("bOverride_") and v)
            out.append(dict(name=a.get("name"), unbound=bool(p.get("bUnbound")), prio=p.get("Priority", 0), over=ov, set=s))
    return out
def lost(vs):
    firstub = next((v for v in vs if v["unbound"]), None)
    res = []
    for v in vs:
        if v is firstub:
            miss = [o for o in v["over"] if o not in KEPT]
            if miss: res.append((v["name"], "unbound, settings not carried: " + ",".join(miss)))
        else:
            res.append((v["name"], "volume dropped (%s), overrides: %s" % ("unbound" if v["unbound"] else "bounded", ",".join(v["over"]))))
    return res
if __name__ == "__main__":
    root = sys.argv[1]
    rel = set()
    if len(sys.argv) > 2:
        rel = {l.split("-LinuxNoEditor")[0].split("\t")[0].replace(".pak","") for l in open(sys.argv[2]) if l.strip()}
    for m in sorted(os.listdir(root)):
        f = os.path.join(root, m, "mapsrc", "map.json")
        if not os.path.exists(f): continue
        try: vs = ppvs(f)
        except Exception as e: print(m, "ERR", e); continue
        lo = lost(vs)
        key = sorted({o for v in vs for o in v["over"] if o in KEY})
        print("%s\t%s\tvols=%d(unbound %d)\tlost=%d\tkeyoverrides=%s\t%s" % (m, "PUB" if m in rel else "-", len(vs), sum(v["unbound"] for v in vs), len(lo), ",".join(key), " | ".join("%s: %s" % x for x in lo)[:400]))
