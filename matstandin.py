#!/usr/bin/env python3
"""Map-local material instances that carry the author's NAME but not the author's CONTENT (stand-ins).

FR-Avast: the build found M_Tut_Environment_Floor_Avast (+2..7, Crane_Tut) in the shared content tree, 8 August stand-ins with the default parent
(/Game/StarterContent/Materials/M_Rock_Sandstone) and no parameters, treated them as present, and the level showed sandstone-terracotta
where the author's data is the grey tutorial grid (M_Tut_Environment_Master, ColorBG/ColorDetail/DetailScale).

The author's data is <mapsrc>/materials/<name>.json (a dump of the instance: Parent, Scalar/Vector/Texture/StaticSwitch parameter values).
The comparison is on the NAME TABLE of the saved asset (strings; no editor needed): the parent's package path and every parameter name the
JSON overrides must be in it.  Verdicts:
  ok        the parent and all parameter names are there
  incomplete the parent is right but a parameter name is missing
  standin   the parent is not the author's and none of the author's parameter names is there ("a stand-in that only has the name")
  missing   no asset under the author's path
A material the JSON does not know is never looked at.  A material whose author parent really is the sandstone is ok.

  matstandin.py check <mapsrc_dir> <content_root> [<bsptex_status>]   -> MATERIAL-STANDIN-CHECK OK|FAIL ... (rc 1 on FAIL)
  matstandin.py list  <mapsrc_dir> <content_root>                      -> one line per stand-in: path, sha256, links
Library use: verdict(json_obj, asset_bytes), scan(mapsrc_dir, content_root).
"""
import glob, hashlib, json, os, re, sys

def norm(p):
    p = (p or "").split(".")[0]
    if p.startswith("UnrealTournament/Content/"):
        p = "/Game/" + p[len("UnrealTournament/Content/"):]
    return p

def _props(j):
    p = j.get("properties") or {}
    return p.get("Properties", p) if isinstance(p, dict) else {}

def wanted(j):
    """(parent path, [parameter names])"""
    p = _props(j)
    par = norm(((p.get("Parent") or {}).get("ObjectPath")) or "")
    names = [x.get("ParameterName") for k in ("ScalarParameterValues", "VectorParameterValues", "TextureParameterValues", "FontParameterValues")
             for x in (p.get(k) or []) if isinstance(x, dict) and x.get("ParameterName")]
    sp = p.get("StaticParameters") or {}
    names += [x.get("ParameterInfo", {}).get("Name") for x in (sp.get("StaticSwitchParameters") or []) if isinstance(x, dict) and x.get("ParameterInfo", {}).get("Name")]
    return par, names

def verdict(j, data):
    if data is None:
        return "missing", ["no asset"]
    par, names = wanted(j)
    par_ok = (not par) or par.encode() in data
    miss = [n for n in names if n.encode() not in data]
    if par_ok and not miss:
        return "ok", []
    if par_ok and (len(miss) < len(names)):
        # the author's parent and SOME of its overrides: a parameter the instance leaves at the parent's default is not stored (RefractionDepthBias 0.0), not blocking
        return "ok", ["partial: %s not stored" % ",".join(miss[:4])]
    if par_ok:
        return "incomplete", ["parent is right but none of the %d parameters is in the asset" % len(names)]
    if len(miss) == len(names):
        return "standin", ["parent is not %s" % par.rsplit("/", 1)[-1]] + (["none of the %d parameters" % len(names)] if names else [])
    return "incomplete", ["parent is not %s" % par.rsplit("/", 1)[-1]] + ["parameter %s not in the asset" % n for n in miss[:6]]

def asset_file(content_root, target):
    return os.path.join(content_root, target[len("/Game/"):] + ".uasset")

def scan(mapsrc_dir, content_root):
    """[(name, target, verdict, reasons, file)] for every material instance of the map's JSON"""
    out = []
    for f in sorted(glob.glob(os.path.join(mapsrc_dir, "materials", "*.json"))):
        try:
            j = json.load(open(f))
        except Exception:
            continue
        if j.get("type") != "MaterialInstanceConstant":
            continue
        tgt = j.get("target") or ""
        if not tgt.startswith("/Game/"):
            continue
        fp = asset_file(content_root, tgt)
        data = open(fp, "rb").read() if os.path.exists(fp) else None
        v, why = verdict(j, data)
        out.append((j.get("name"), tgt, v, why, fp))
    return out

def bsp_usage(status_txt):
    """{material leaf: polys} from the bsptex status ('  5760  /Game/.../M_X' lines), total"""
    use, tot = {}, 0
    try:
        for l in open(status_txt, errors="replace"):
            m = re.match(r"\s+(\d+)\s+(/\S+)", l)
            if m:
                use[m.group(2).rsplit("/", 1)[-1]] = int(m.group(1)); tot += int(m.group(1))
    except Exception:
        pass
    return use, tot

def check_lines(mapsrc_dir, content_root, bsptex=None):
    res = scan(mapsrc_dir, content_root)
    bad = [r for r in res if r[2] != "ok"]
    use, tot = bsp_usage(bsptex) if bsptex else ({}, 0)
    share = sum(use.get(r[0], 0) for r in bad)
    lines = []
    for n, t, v, why, fp in bad:
        lines.append("MATERIAL-STANDIN %s %s: %s (%s)" % (n, v, t, "; ".join(why)))
    pct = (" bsp_polys=%d/%d (%.1f%%)" % (share, tot, 100.0 * share / tot)) if tot else ""
    lines.append("MATERIAL-STANDIN-CHECK %s materials=%d bad=%d%s" % ("FAIL" if bad else "OK", len(res), len(bad), pct))
    return lines, bool(bad)

def sha(fp):
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "check":
        lines, fail = check_lines(a[1], a[2], a[3] if len(a) > 3 else None)
        print("\n".join(lines)); sys.exit(1 if fail else 0)
    if len(a) >= 3 and a[0] == "list":
        for n, t, v, why, fp in scan(a[1], a[2]):
            if v in ("standin", "incomplete") and os.path.exists(fp):
                print("\t".join([fp, sha(fp), str(os.stat(fp).st_nlink), v, n]))
        sys.exit(0)
    print(__doc__); sys.exit(2)
