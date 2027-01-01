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
    elif p.startswith("Engine/Content/"):            # an engine asset as parent (FR-Fallen-v13: MI_Template_BaseBlue on the engine's M_Template_Master)
        p = "/Engine/" + p[len("Engine/Content/"):]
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

GENERIC_MARKS = (b"M_RecoveredPBR", b"MapportRealParent", b"MapportFlatColor", b"M_Rock_Sandstone")

ENGINE_DEFAULTS = {"RefractionDepthBias": 0.0}

def _eq(a, b):
    try: return float(a) == float(b)
    except Exception: return False

def param_values(j):
    """{parameter name: author value as text} of every override the JSON carries"""
    p = _props(j); out = {}
    for k in ("ScalarParameterValues", "VectorParameterValues", "TextureParameterValues", "FontParameterValues"):
        for x in (p.get(k) or []):
            if isinstance(x, dict) and x.get("ParameterName"):
                v = x.get("ParameterValue")
                if isinstance(v, dict):
                    v = v.get("Hex") or v.get("ObjectPath") or v
                out[x["ParameterName"]] = v
    for x in ((p.get("StaticParameters") or {}).get("StaticSwitchParameters") or []):
        n = (x.get("ParameterInfo") or {}).get("Name") if isinstance(x, dict) else None
        if n: out[n] = x.get("Value")
    return out

def has_name(data, n):
    """is the parameter name in the saved package?  The name table holds an FName without its number: "Param_0" is stored as "Param" plus an int beside it"""
    base = re.match(r"^(.+?)_(?:0|[1-9][0-9]*)$", n)
    return n.encode() in data or bool(base) and base.group(1).encode() in data

def verdict(j, data, parent_data=None, parent_generic=False):
    """parent_data: bytes of the parent's asset in our tree (None: not known); parent_generic: the author's parent is a material of his own map that
    we only have as our generic rebuild.  A parameter that is missing on our instance is
      FAIL ('incomplete')  when the author's own parent is in the tree and exposes it (the repair can set it), or when the parent is wrong,
      WARN GENERIC-PARENT  when the parent is our generic rebuild (the author's graph is lost): reasons start with 'WARN GENERIC-PARENT',
      WARN 'parent does not expose'  when the author's own parent in the tree does not carry that name either (no effect in the original)."""
    if data is None:
        return "missing", ["no asset"]
    par, names = wanted(j)
    if not par and data is not None:
        # the author's instance names no parent (the dump has none): there is nothing to rebuild it on and no parent to expose a parameter
        return "ok", ["WARN PARENT-UNKNOWN the author's dump names no parent: %d parameters not judged" % len(names)]
    par_ok = (not par) or par.encode() in data
    vals = param_values(j)
    # RefractionDepthBias 0.0 is the engine default: an instance that leaves it out is the same as the author's
    miss = [n for n in names if not has_name(data, n) and not (n in ENGINE_DEFAULTS and _eq(vals.get(n), ENGINE_DEFAULTS[n]))]
    if par_ok and not miss:
        return "ok", []
    if par_ok:
        generic = parent_generic or (parent_data is not None and any(mk in parent_data for mk in GENERIC_MARKS))
        fail, warn = [], []
        for n in miss:
            if generic:
                warn.append(n)
            elif parent_data is not None and not has_name(parent_data, n):
                warn.append(n)
            else:
                fail.append(n)
        if fail:
            return "incomplete", ["parameter %s=%s not set (the author's parent exposes it)" % (n, vals.get(n)) for n in fail]
        tag = "WARN GENERIC-PARENT %s missing: " % par.rsplit("/", 1)[-1] if generic else "WARN parent %s does not expose (no effect in the original): " % par.rsplit("/", 1)[-1]
        return "ok", [tag + ", ".join("%s=%s" % (n, vals.get(n)) for n in warn)]
    if len(miss) == len(names):
        return "standin", ["parent is not %s" % par.rsplit("/", 1)[-1]] + (["none of the %d parameters" % len(names)] if names else [])
    return "incomplete", ["parent is not %s" % par.rsplit("/", 1)[-1]] + ["parameter %s=%s not in the asset" % (n, vals.get(n)) for n in miss[:6]]

def asset_file(content_root, target):
    try:
        import case_fold          # the folder spellings that exist in the tree (the dump says Maps/p4v, the tree has Maps/P4V)
        return case_fold.asset_file(content_root, target)
    except ImportError:
        return os.path.join(content_root, target[len("/Game/"):] + ".uasset")

SANDSTONE = "/Game/StarterContent/Materials/M_Rock_Sandstone"

def plain_flat(j):
    """the author's plain base Material (opaque, lit, BaseColor a Constant3Vector, no texture): matcolor.plain_constant, else None"""
    try:
        import matcolor
        return matcolor.plain_constant(j, _props(j), j.get("textureRefs") or [])
    except Exception:
        return None

def flat_verdict(j, data):
    """FR-Process WallSimpleGray / FloorSimpleGray: the author's material is a plain grey Material, ours an instance on the textured sandstone default (brown rock
    in the picture).  'standin' when the asset carries the sandstone and not our flat-colour tag; ('ok', [WARN BRIGHTNESS-ASSUMED]) once it is flat (the
    brightness is the dump's input default, not a verified author value); None when the case does not apply."""
    if data is None or (j.get("target") or "") == SANDSTONE or plain_flat(j) is None:
        return None
    if b"MapportFlatColor" in data:
        return "ok", ["WARN BRIGHTNESS-ASSUMED colour %s is the dump's input default (the Constant3Vector value is not in the dump), not a verified author value" % plain_flat(j)["hex"]]
    if SANDSTONE.encode() in data:
        return "standin", ["author's material is a plain colour %s (Material, no texture); ours is an instance on the textured %s" % (plain_flat(j)["hex"], SANDSTONE.rsplit("/", 1)[-1])]
    return None

def scan(mapsrc_dir, content_root):
    """[(name, target, verdict, reasons, file)] for every material instance of the map's JSON, and every plain-colour base Material that we hold as a sandstone instance"""
    out = []
    for f in sorted(glob.glob(os.path.join(mapsrc_dir, "materials", "*.json"))):
        try:
            j = json.load(open(f))
        except Exception:
            continue
        tgt = j.get("target") or ""
        if j.get("type") == "Material" and tgt.startswith("/Game/"):
            fp = asset_file(content_root, tgt)
            fv = flat_verdict(j, open(fp, "rb").read() if os.path.exists(fp) else None)
            if fv: out.append((j.get("name"), tgt, fv[0], fv[1], fp))
            continue
        if j.get("type") != "MaterialInstanceConstant":
            continue
        if not tgt.startswith("/Game/"):
            continue
        fp = asset_file(content_root, tgt)
        data = open(fp, "rb").read() if os.path.exists(fp) else None
        pp = wanted(j)[0]; pf = asset_file(content_root, pp) if pp.startswith("/Game/") else ""
        pdata = open(pf, "rb").read() if pf and os.path.exists(pf) else None
        pgen = os.path.exists(os.path.join(mapsrc_dir, "materials", pp.rsplit("/", 1)[-1] + ".json")) and pdata is not None   # the author's parent is a map material that only exists as our rebuild
        v, why = verdict(j, data, pdata, pgen)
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
    warn = [r for r in res if r[2] == "ok" and r[3]]
    use, tot = bsp_usage(bsptex) if bsptex else ({}, 0)
    share = sum(use.get(r[0], 0) for r in bad)
    lines = []
    for n, t, v, why, fp in bad:
        lines.append("MATERIAL-STANDIN %s %s: %s (%s)" % (n, v, t, "; ".join(why)))
    for n, t, v, why, fp in warn:
        lines.append("MATERIAL-STANDIN-WARN %s: %s" % (n, "; ".join(why)))
    pct = (" bsp_polys=%d/%d (%.1f%%)" % (share, tot, 100.0 * share / tot)) if tot else ""
    lines.append("MATERIAL-STANDIN-CHECK %s materials=%d bad=%d warn=%d%s" % ("FAIL" if bad else "OK", len(res), len(bad), len(warn), pct))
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
