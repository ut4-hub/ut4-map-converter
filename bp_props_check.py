"""bp_props_check.py -- READ-ONLY check: does a built level still carry the author's per-placement
settings of its Blueprint actors?

The source bundle (mapsrc map.json) lists, for every Blueprint actor of the map, the actor properties and
the properties of each component that the author changed against the class template (a cooked export is a
delta).  A component property that the class's construction script wrote (named in the component's
UCSModifiedProperties) is the script's, not the author's, and is left out; so are bookkeeping properties
(bNetAddressable, LightGuid, delegates ...).  Every remaining value is looked up on the live actor / component
of the built level and compared.

Output (status file), one line per lost value:

  BPPROP-LOST <class> <component|-> <property> source=<value> built=<value>

  BPPROP-NOASSET the value names an asset that is not in this editor's content tree (cannot judge; run where the map was built)
  BPPROP-REMAP   an asset reference that points at another asset (the pipeline repoints meshes and materials on purpose)
  BPPROP-NOACTOR the source actor has no live counterpart (label, or same class within 1.5 uu)
  BPPROP-NOCOMP  the live actor lacks the component
  BPPROP-UNREAD  the live object has no property of that name that the editor Python can read
  BPPROP-UNCHECKED the value is of a kind this script cannot compare (level references, delegates ...)
  BPPROP-SUMMARY counts, then  BP-PROPS-CHECK OK|FAIL  (FAIL = at least one BPPROP-LOST)

Nothing is saved.  env: MAPPORT_OUTPKG (level package), MAPPORT_SRC (map.json), MAPPORT_STATUS,
MAPPORT_BPPROPS_SKIP (comma separated property names to leave out), MAPPORT_BPPROPS_LIGHTS=1 (include light
components; off by default, the light legs own them).
"""
import os, json, re, sys, collections
import unreal
_f = globals().get("__file__") or ""
for _p in (os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""), os.path.dirname(os.path.abspath(_f)) if _f else ""):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue

PKG = os.environ["MAPPORT_OUTPKG"]
SRC = os.environ["MAPPORT_SRC"]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/bp_props_check.txt")
LIGHTS = os.environ.get("MAPPORT_BPPROPS_LIGHTS", "0") == "1"
USER_SKIP = set(x for x in os.environ.get("MAPPORT_BPPROPS_SKIP", "").split(",") if x)
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f:
        f.write(str(s) + "\n")
    unreal.log("BPPROPS: " + str(s))

BOOK = {"AttachParent", "CreationMethod", "bNetAddressable", "LightGuid", "CachedMaxDrawDistance", "OldPosition",
        "UCSModifiedProperties", "OnComponentBeginOverlap", "OnComponentEndOverlap", "TheTimeline",
        "BlueprintCreatedComponents", "InstanceComponents", "RootComponent", "AttachChildren", "OnComponentHit",
        "OnComponentActivated", "OnComponentDeactivated", "MapBuildDataId", "LODData", "UberGraphFrame",
        "StreamingTextureData", "VisibilityId", "UCSSerializationIndex", "BodySetup", "CachedMeshBodySetupGuid",
        "PrimaryComponentTick", "AttachSocketName", "CustomProperties"} | USER_SKIP
ROOT_XF = {"RelativeLocation", "RelativeRotation", "RelativeScale3D"}   # the root's own values are the actor transform
LIGHT_COMP = ("LightComponent",)
# owned by another leg: restore_lineups.py regenerates the line-up camera / spawn poses (not play)
OWNED = {("LineUpZone_C", "SpawnLocations"), ("LineUpZone_C", "CameraLocation")}
SCRIPT_OWNED = {("BaseJumpPad_C", "SM_Indicator"): ROOT_XF, ("Generic_Lift_C", "Top Preview"): None, ("LineUpZone_C", "*"): None}   # same list as bp_props.SCRIPT_OWNED
def script_owned(cls, comp, prop):
    cls = str(cls).split("/")[0]
    for (c, k), props in SCRIPT_OWNED.items():
        if c == cls and k in ("*", comp) and (props is None or prop in props):
            return True
    return False

def snake(name):
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower()

_names = {}
def pyname(obj, key):
    cls = type(obj)
    tab = _names.get(cls)
    if tab is None:
        tab = {}
        for n in dir(cls):
            if n.startswith("_"):
                continue
            try:
                if type(getattr(cls, n)).__name__ == "getset_descriptor":
                    tab[n.replace("_", "").lower()] = n
            except Exception:
                pass
        _names[cls] = tab
    k = key.replace("_", "").replace(" ", "").lower()
    if k in tab:
        return tab[k]
    if len(key) > 1 and key[0] == "b" and key[1].isupper():
        return tab.get(key[1:].replace("_", "").lower())
    return None

NOPROP = object()
def read(obj, key):
    n = pyname(obj, key)
    for cand in ([n] if n else []) + [key, snake(key)]:
        try:
            return obj.get_editor_property(cand)
        except Exception:
            continue
    return NOPROP

def isref(v):
    return isinstance(v, dict) and (set(v) <= {"$ref"} or "ObjectPath" in v and ":PersistentLevel." in str(v.get("ObjectName", "")))
def isdelegate(v):
    return isinstance(v, dict) and "InvocationList" in v

def missing_assets(v, depth=0):
    """asset paths inside a source value that are not in the content tree this editor sees (the scratch tree of a
    finished map may lack the author's own assets: a None there is not a conversion loss)"""
    out = []
    if depth > 5:
        return out
    if isinstance(v, dict):
        ap = asset_of(v)
        if ap is not None:
            if ap.startswith("/Game/") and not ue.asset_exists(ap):
                out.append(ap)
        else:
            for x in v.values():
                out += missing_assets(x, depth + 1)
    elif isinstance(v, list):
        for x in v:
            out += missing_assets(x, depth + 1)
    return out

def short(x, n=70):
    s = str(x)
    return (s[:n] + "...") if len(s) > n else s
def tok(x):
    return short(x).replace(" ", "_") or "''"

def asset_of(v):
    if isinstance(v, dict) and "$asset" in v:
        return str(v["$asset"]).split(".")[0]
    return None

class Unchecked(Exception):
    pass

def same(live, src, depth=0):
    """True / False; raises Unchecked.  'remap' string for an asset that is another asset."""
    if depth > 6:
        raise Unchecked()
    if isinstance(src, bool):
        return bool(live) == src if isinstance(live, (bool, int)) else _no()
    if isinstance(src, (int, float)):
        if isinstance(live, unreal.EnumBase):
            try:
                return int(live.value) == int(src)
            except Exception:
                raise Unchecked()
        if isinstance(live, (int, float)):
            return abs(float(live) - float(src)) <= 1e-3 * max(1.0, abs(float(src)))
        raise Unchecked()
    if isinstance(src, str):
        if isinstance(live, unreal.EnumBase):
            want = src.split("::")[-1].replace("_", "").lower()
            have = str(getattr(live, "name", None) or re.sub(r"^<[\w]+\.(\w+):.*$", r"\1", str(live))).replace("_", "").lower()
            if have == want:
                return True
            mm = re.match(r"newenumerator(\d+)$", want)
            if mm:
                try:
                    return int(live.value) == int(mm.group(1))
                except Exception:
                    raise Unchecked()
            return False
        if isinstance(live, (str, unreal.Name, unreal.Text)):
            return str(live) == src
        raise Unchecked()
    if live is None and src is None:
        return True
    if isinstance(src, list):
        try:
            ll = list(live)
        except Exception:
            raise Unchecked()
        if len(ll) != len(src):
            return False
        r = True
        for a, b in zip(ll, src):
            s = same(a, b, depth + 1)
            if s is not True:
                r = s if r is True else r
        return r
    if isinstance(src, dict):
        if isdelegate(src) or isref(src):
            raise Unchecked()
        ap = asset_of(src)
        if ap is not None:
            if live is None:
                return False
            try:
                lp = live.get_path_name().split(".")[0]
            except Exception:
                raise Unchecked()
            return True if lp == ap else "remap"
        if {"X", "Y", "Z"} <= set(src) and hasattr(live, "x"):
            return all(abs(float(getattr(live, a)) - float(src[a.upper()])) <= 1e-2 for a in "xyz")
        if {"Pitch", "Yaw", "Roll"} <= set(src) and hasattr(live, "pitch"):
            def d(a, b):
                return abs(((float(a) - float(b) + 180.0) % 360.0) - 180.0) <= 1e-2
            return d(live.pitch, src["Pitch"]) and d(live.yaw, src["Yaw"]) and d(live.roll, src["Roll"])
        if {"R", "G", "B"} <= set(src) and hasattr(live, "r"):
            def c(a, b):
                return abs(float(a) - float(b)) <= 1e-2 * max(1.0, abs(float(b)))
            r, g, b = float(live.r), float(live.g), float(live.b)
            if isinstance(live, unreal.Color):
                return c(r, src["R"]) and c(g, src["G"]) and c(b, src["B"])
            return c(r, src["R"]) and c(g, src["G"]) and c(b, src["B"])
        if "SourceString" in src or "LocalizedString" in src:
            return str(live) == str(src.get("LocalizedString") or src.get("SourceString") or "")
        # generic struct: every scalar/struct field of the source against the live struct's field
        if isinstance(live, unreal.StructBase):
            r = True
            for k, v in src.items():
                if k.startswith("$") or isdelegate(v):
                    continue
                lv = read(live, k)
                if lv is NOPROP:
                    continue
                try:
                    s = same(lv, v, depth + 1)
                except Unchecked:
                    continue
                if s is False:
                    return False
                if s != True:
                    r = s
            return r
        raise Unchecked()
    raise Unchecked()

def _no():
    raise Unchecked()

# ---------------------------------------------------------------------------------------------
d = json.load(open(SRC, encoding="utf-8"))
world = ue.load_map(PKG)
if not world:
    m("FATAL cannot load " + PKG)
    m("BP-PROPS-CHECK FAIL cannot load level")
    raise SystemExit
eas = ue.actors()
live_all = list(eas.get_all_level_actors())
by_label = {}
for a in live_all:
    try:
        by_label.setdefault(a.get_actor_label(), []).append(a)
    except Exception:
        pass
by_cls = {}
for a in live_all:
    by_cls.setdefault(a.get_class().get_name(), []).append(a)

def find_live(sa):
    n = sa.get("name")
    for lab in ("RESTORED_" + str(n), str(n)):
        for a in by_label.get(lab, []):
            return a
    cn = (sa.get("class") or "").rsplit(".", 1)[-1]
    rc = None
    sid = (sa.get("props") or {}).get("RootComponent") or {}
    rid = sid.get("$ref") if isinstance(sid, dict) else None
    for s in sa.get("sub") or []:
        if s.get("id") == rid:
            rc = (s.get("props") or {}).get("RelativeLocation")
    if rc:
        for a in by_cls.get(cn, []):
            l = a.get_actor_location()
            if abs(l.x - rc["X"]) + abs(l.y - rc["Y"]) + abs(l.z - rc["Z"]) <= 1.5:
                return a
    return None

cnt = collections.Counter()
by_prop = collections.Counter()
lost_lines = []
def note(kind, cls, comp, prop, src, built=""):
    cnt[kind] += 1
    if kind == "LOST":
        by_prop[(cls, comp, prop)] += 1
    m("BPPROP-%s %s %s %s source=%s built=%s" % (kind, cls, comp, prop, tok(src), tok(built)))

def check(obj, cls, comp, prop, v):
    cur = read(obj, prop)
    if cur is NOPROP:
        note("UNREAD", cls, comp, prop, v)
        return
    try:
        s = same(cur, v)
    except Unchecked:
        cnt["UNCHECKED"] += 1
        return
    cnt["checked"] += 1
    if s is True:
        cnt["same"] += 1
    elif s == "remap":
        note("REMAP", cls, comp, prop, asset_of(v), getattr(cur, "get_path_name", lambda: cur)())
    else:
        ma = missing_assets(v)
        if ma:
            note("NOASSET", cls, comp, prop, ma[0], "-")
            return
        note("LOST", cls, comp, prop, json.dumps(v, sort_keys=True), cur if not isinstance(cur, unreal.StructBase) else cur.export_text())

nactors = 0
for sa in d.get("actors", []):
    c = sa.get("class", "")
    if not (c.startswith("/Game/") and c.endswith("_C")):
        continue
    cls = c.rsplit(".", 1)[-1]
    nactors += 1
    la = find_live(sa)
    if la is None:
        note("NOACTOR", cls, "-", sa.get("name"), "-")
        continue
    rootid = ((sa.get("props") or {}).get("RootComponent") or {}).get("$ref")
    for p, v in (sa.get("props") or {}).items():
        if p in BOOK or isref(v) or (isinstance(v, list) and v and all(isref(x) for x in v)):
            continue
        if (cls, p) in OWNED or script_owned(cls, "-", p):
            continue
        check(la, cls, "-", p, v)
    comps = {}
    for lc in la.get_components_by_class(unreal.ActorComponent):
        comps[lc.get_name()] = lc
    for s in sa.get("sub") or []:
        k = s.get("class", "").rsplit(".", 1)[-1]
        if k == "MaterialInstanceDynamic":
            continue
        if not LIGHTS and any(h in k for h in LIGHT_COMP):
            continue
        pr = s.get("props") or {}
        if "UserConstructionScript" in str(pr.get("CreationMethod", "")):
            continue                         # the construction script builds these again
        u = json.dumps(pr.get("UCSModifiedProperties") or "")
        own = [(p, v) for p, v in pr.items() if p not in BOOK and '"MemberName": "%s"' % p not in u
               and not isref(v) and not isdelegate(v) and not (isinstance(v, list) and v and all(isref(x) for x in v))]
        if s.get("id") == rootid:
            own = [(p, v) for p, v in own if p not in ROOT_XF]
        if not own:
            continue
        lc = comps.get(s.get("name"))
        if lc is None:
            for p, v in own:
                note("NOCOMP", cls, s.get("name"), p, json.dumps(v)[:60])
            continue
        for p, v in own:
            if script_owned(cls, s.get("name"), p):
                continue
            check(lc, cls + "/" + k, s.get("name"), p, v)

m("BPPROP-SUMMARY map=%s source_bp_actors=%d checked=%d same=%d lost=%d noasset=%d remap=%d noactor=%d nocomp=%d unread=%d unchecked=%d" % (
    d.get("name"), nactors, cnt["checked"], cnt["same"], cnt["LOST"], cnt["NOASSET"], cnt["REMAP"], cnt["NOACTOR"], cnt["NOCOMP"], cnt["UNREAD"], cnt["UNCHECKED"]))
for (cls, comp, prop), n in by_prop.most_common(40):
    m("BPPROP-TOP %s %s %s x%d" % (cls, comp, prop, n))
m("BP-PROPS-CHECK %s lost=%d" % ("FAIL" if cnt["LOST"] else "OK", cnt["LOST"]))
m("done")
