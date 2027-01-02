"""faithful_restore.py -- generic cooked-export -> SOURCE actor restoration.

The per-class legs (import_map2 / import_gameplay / lights_fix / ...) each
hand-copy a few properties of the classes they know.  Everything else a cooked
level export carries was dropped: whole actor classes (every brush VOLUME,
emitters, cameras, defense points, skeletal meshes, unknown pickups ...) and
most per-instance properties (BodyInstance, light mobility/falloff, volume
gameplay flags, lightmap res ...).  A cooked export is nothing but the actor's
tagged-property delta against its class default -- exactly what an uncooked map
stores -- so it can be put back GENERICALLY, with no per-class knowledge:

  SPAWN  every cooked level actor that has no counterpart in the reconstructed
         map is written as T3D (UE's own text SOURCE format) and imported with
         the editor's level factory ("MAP IMPORTADD") -- the copy/paste path.
         Class comes from the dumper's ClassPath (true export-table class, not
         a name guess).  Brush volumes get a REAL brush: polygons are rebuilt
         from the baked BrushBodySetup convex hulls, so BlockingVolume /
         UTGameVolume / LightmassImportanceVolume / ... come back as real
         volumes instead of merged collision meshes or nothing.
  PATCH  every cooked actor that already exists gets ALL its dumped actor +
         component properties applied through reflection (typed by the live
         property value; structs via import_text; in-level references resolved
         through the cooked-name -> live-actor map).

Pipeline decisions are respected: meshes/materials the collision/material legs
repointed into /Game/RecoveredMaps stay; references to assets that do not
exist in the tree are skipped; light-affecting properties are only restored
with MAPPORT_FAITHFUL_LIGHTS=1 (the rebake path: source light setup + a real
Lightmass bake instead of the unbaked movable-light approximation).

Idempotent (spawned actors are labelled with the cooked name -> next run
patches them).  env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS,
MAPPORT_FAITHFUL_LIGHTS, MAPPORT_FAITHFUL_SKIP (comma class names),
MAPPORT_FAITHFUL_T3D (path for the generated t3d, kept for provenance).
"""
import os, json, re, math

try:
    import unreal
    import sys as _sys
    _f = globals().get("__file__") or ""
    for _p in (os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""), os.path.dirname(os.path.abspath(_f)) if _f else ""):
        if _p and _p not in _sys.path: _sys.path.insert(0, _p)
    import ue_compat as ue
    import loss_ok
except ImportError:          # offline import for unit tests of the text writer
    unreal = None

# --------------------------------------------------------------------------
# cooked JSON value -> UE property text (untyped: ImportText resolves by type)
# --------------------------------------------------------------------------
STRUCT_NOISE = {"IsNormalized", "Size", "SizeSquared", "Hex"}

def game_path(p):
    p = re.sub(r"\.\d+$", "", p or "")
    if p.startswith("UnrealTournament/Content/"):
        return "/Game/" + p[len("UnrealTournament/Content/"):]
    if p.startswith("/UnrealTournament/Content/"):
        return "/Game/" + p[len("/UnrealTournament/Content/"):]
    if p.startswith("Engine/Content/"):
        return "/Engine/" + p[len("Engine/Content/"):]
    if p.startswith("Game/"):
        return "/" + p
    if p.startswith("/"):
        return p
    m = re.match(r"^([A-Za-z0-9_]+)/Content/(.*)$", p)     # plugin content
    if m:
        return "/%s/%s" % (m.group(1), m.group(2))
    return "/" + p

def ref_parts(v):
    """object-ref dict -> (cls, inner_name, package_path)"""
    on = v.get("ObjectName") or ""
    m = re.match(r"^([^']*)'(.*)'$", on)
    cls, inner = (m.group(1), m.group(2)) if m else ("Object", on)
    return cls, inner, game_path(v.get("ObjectPath") or "")

def is_ref(v):
    return isinstance(v, dict) and "ObjectPath" in v and "ObjectName" in v

def is_level_ref(v):
    return is_ref(v) and ":PersistentLevel" in (v.get("ObjectName") or "")

def asset_path(v):
    """Full object path for an ASSET reference (None for in-level refs)."""
    if not is_ref(v) or is_level_ref(v):
        return None
    cls, inner, pkg = ref_parts(v)
    if not inner:
        return None
    if pkg.startswith("/Script/"):
        return "%s.%s" % (pkg, inner.split(".")[-1])
    inner = inner.split(":")[-1] if ":" in inner and not inner.startswith(pkg) else inner
    return "%s.%s" % (pkg, inner.replace(":", "."))

def is_delegate(v):
    if isinstance(v, dict) and ("InvocationList" in v or "FunctionName" in v):
        return True
    if isinstance(v, list) and v and isinstance(v[0], dict) and "FunctionName" in v[0]:
        return True
    return False

def fnum(x):
    if isinstance(x, bool):
        return "True" if x else "False"
    if isinstance(x, int):
        return str(x)
    if isinstance(x, float):
        if not math.isfinite(x):
            return "0.0"
        return ("%.6f" % x)
    return None

def quote(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "") + '"'

class Unwritable(Exception):
    pass

def ue_text(v, asset_ok=None, depth=0):
    """Untyped UE import text for a CUE4Parse JSON value.  asset_ok(path)->bool
    filters asset refs (missing assets raise Unwritable so the caller drops the
    property instead of nulling it).  In-level refs always raise (the caller
    resolves those live)."""
    n = fnum(v)
    if n is not None:
        return n
    if v is None:
        return "None"
    if isinstance(v, str):
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*::[A-Za-z_][A-Za-z0-9_]*$", v):
            return v                         # enum literal
        return quote(v)
    if isinstance(v, list):
        return "(" + ",".join(ue_text(x, asset_ok, depth + 1) for x in v) + ")"
    if isinstance(v, dict):
        if is_delegate(v):
            raise Unwritable("delegate")
        if is_ref(v):
            if is_level_ref(v):
                raise Unwritable("level-ref")
            p = asset_path(v)
            if p is None:
                raise Unwritable("ref")
            if asset_ok is not None and not asset_ok(p):
                raise Unwritable("missing-asset " + p)
            return "%s'%s'" % (ref_parts(v)[0] or "Object", quote(p))
        if "AssetPathName" in v:
            ap = v.get("AssetPathName") or ""
            sub = v.get("SubPathString") or ""
            return quote(ap + ((":" + sub) if sub else "")) if ap and ap != "None" else '""'
        if "SourceString" in v or "CultureInvariantString" in v or "LocalizedString" in v:
            if v.get("CultureInvariantString") is not None and "SourceString" not in v:
                return "INVTEXT(%s)" % quote(v["CultureInvariantString"])
            src = v.get("SourceString", v.get("LocalizedString", ""))
            if v.get("Key"):
                return "NSLOCTEXT(%s,%s,%s)" % (quote(v.get("Namespace") or ""), quote(v["Key"]), quote(src))
            return "INVTEXT(%s)" % quote(src)
        items = []
        for k, x in v.items():
            if k in STRUCT_NOISE:
                continue
            if k == "Vector" and {"X", "Y", "Z", "W"} <= set(v.keys()):
                continue                     # FPlane duplicate
            try:
                items.append("%s=%s" % (k, ue_text(x, asset_ok, depth + 1)))
            except Unwritable:
                if depth == 0 and False:
                    raise
                continue                     # drop just this member
        return "(" + ",".join(items) + ")"
    raise Unwritable("type %s" % type(v).__name__)

# --------------------------------------------------------------------------
# convex hull -> outward-wound face polygons (brush PolyList)
# --------------------------------------------------------------------------
# hull_geom.hull_faces: incremental hull, O(n * faces).  The brute-force triple test that lived here is
# O(n^4) (FR-Chill_V2: 23 minutes of this leg for two 560-vertex hulls, and 5,389 / 5,114 overlapping
# polygons in their brushes).  MAPPORT_HULL_FACES=brute brings it back.
import hull_geom
import xform_chain
import class_rot_default
# default = the new extraction since the FR-Chill_V2 proof (04:49Z 12-25: 913 of 913 volumes live, pawn held on 4 of 4
# sampled tops in the rebuilt pak, check PASS); MAPPORT_HULL_FACES=brute is the old one
_HULL_BRUTE = os.environ.get("MAPPORT_HULL_FACES", "fast").lower() == "brute"
HULL_STATS = {}

def hull_faces(pts):
    if _HULL_BRUTE:
        HULL_STATS["brute"] = HULL_STATS.get("brute", 0) + 1
        raw = hull_geom.hull_faces_brute(pts)
    else:
        raw = hull_geom.hull_faces(pts, stats=HULL_STATS)
    faces = []
    for nrm, poly in raw:
        # drop near-duplicate verts (cooked hulls carry welded doubles)
        ded = []
        for p in poly:
            if p in ded:
                continue
            if not ded or max(abs(p[q] - ded[-1][q]) for q in range(3)) > 0.05:
                ded.append(p)
        if len(ded) >= 2 and max(abs(ded[0][q] - ded[-1][q]) for q in range(3)) <= 0.05:
            ded.pop()
        if len(ded) >= 3:
            faces.append((nrm, ded))
    return faces

def dedupe_pts(pts, tol=0.25):
    out = []
    for p in pts:
        if not any(max(abs(p[q] - o[q]) for q in range(3)) <= tol for o in out):
            out.append(p)
    return out

def brush_polys(hulls):
    """hulls: list of point lists (brush-local).  Returns T3D polygon text + count.
    Faces shared by two hulls (coplanar, opposite) are interior -> dropped."""
    allf = []
    redundant = set(hull_geom.redundant_hulls(hulls, stats=HULL_STATS))
    if redundant:
        HULL_STATS["redundant_dropped"] = HULL_STATS.get("redundant_dropped", 0) + len(redundant)
    for hi, pts in enumerate(hulls):
        if hi in redundant:
            continue               # within 32 uu of a larger hull of the same volume: overlapping polygons grew the body (SteakIsland BlockingVolume_6)
        pts = dedupe_pts([tuple(float(c) for c in p) for p in pts])
        if len(pts) < 4:
            continue
        for nrm, poly in hull_faces(pts):
            allf.append((hi, nrm, poly))
    def fkey(nrm, poly, flip):
        s = -1.0 if flip else 1.0
        c = [sum(p[q] for p in poly) / len(poly) for q in range(3)]
        return (round(s * nrm[0], 2), round(s * nrm[1], 2), round(s * nrm[2], 2),
                round(c[0], 0), round(c[1], 0), round(c[2], 0), len(poly))
    keys = {}
    for idx, (hi, nrm, poly) in enumerate(allf):
        keys.setdefault(fkey(nrm, poly, False), []).append(idx)
    drop = set()
    for idx, (hi, nrm, poly) in enumerate(allf):
        for j in keys.get(fkey(nrm, poly, True), []):
            if allf[j][0] != hi:
                drop.add(idx); drop.add(j)
    out, n = [], 0
    for idx, (hi, nrm, poly) in enumerate(allf):
        if idx in drop:
            continue
        out.append("            Begin Polygon")
        out.append("               Normal   %.6f,%.6f,%.6f" % nrm)
        for p in poly:
            out.append("               Vertex   %.6f,%.6f,%.6f" % p)
        out.append("            End Polygon")
        n += 1
    return "\n".join(out), n

# --------------------------------------------------------------------------
# cooked export graph helpers
# --------------------------------------------------------------------------
ACTOR_SKIP_PROPS = {
    "RootComponent", "Brush", "BrushComponent", "SavedSelections", "bInManipulation",
    "Owner", "Instigator", "Children", "ParentComponent", "AttachmentReplication",
    "BlueprintCreatedComponents", "InstanceComponents", "Tags_DEPRECATED",
    "LevelBuildDataId", "NavData", "UberGraphFrame", "bActorSeamlessTraveled",
}
COMP_SKIP_PROPS = {
    "AttachParent", "AttachSocketName", "AttachChildren", "bNetAddressable", "CreationMethod",
    "UCSModifiedProperties", "UCSSerializationIndex", "VisibilityId", "StreamingTextureData",
    "LightGuid", "MapBuildDataId", "BrushBodySetup", "Brush", "BodySetup", "OldPosition",
    "CachedMaxDrawDistance", "StateId", "LODData", "IrrelevantLights", "bHasCachedStaticLighting",
    "OcclusionLayerNumNodes", "InstancingRandomSeed", "PhysicsSerializer", "PerInstanceSMData",
    "SortedInstances", "InstanceReorderTable", "ClusterTreePtr", "BuiltInstanceBounds",
    "UnbuiltInstanceBounds", "UnbuiltInstanceBoundsList", "bEnableDensityScaling",
    "OwnerActor", "PrimaryComponentTick", "AssetUserData", "SavedMaterials", "EmitterMaterials",
    "ReplayClips", "ReplayClipIDs", "ReplayFrameRates", "bWasActive", "CustomTimeDilation",
    "BoneSpaceTransforms", "CachedBoneSpaceTransforms", "CachedComponentSpaceTransforms",
}
LIGHT_ACTOR_HINT = ("Light", "Fog", "SkyAtmosphere", "PostProcessVolume", "ReflectionCapture",
                    "LightmassImportanceVolume", "LightmassPortal")
LIGHT_COMP_HINT = ("LightComponent", "FogComponent", "ReflectionCaptureComponent", "SkyAtmosphereComponent")

# 4.15 class defaults that DIFFER from the 5.8 class defaults.  A 4.15 package
# (cooked or not) omits a property that sits at its 4.15 default; the 5.8 loader
# re-creates the old default for old packages in native upgrade code, but an
# object created fresh in 5.8 gets the NEW default.  Restoring source therefore
# means writing these explicitly whenever the cooked export does not carry the
# key.  (Derived from the ground-truth oracle: properties that are non-default
# on the real source map although absent from its cook.)  Keyed by component
# class leaf name; values in dump-JSON form.
LEGACY_DEFAULTS_415 = {
    "ExponentialHeightFogComponent": {
        "FogInscatteringLuminance": {"R": 0.447, "G": 0.638, "B": 1.0, "A": 1.0},
        "DirectionalInscatteringLuminance": {"R": 0.25, "G": 0.25, "B": 0.125, "A": 1.0},
    },
    "DirectionalLightComponent": {
        "DynamicShadowCascades": 3,
        "DistanceFieldShadowDistance": 30000.0,
        "DynamicShadowDistanceMovableLight": 20000.0,
        "bUseRayTracedDistanceFieldShadows": False,
    },
    "SkyLightComponent": {
        "CastRaytracedShadow": "ECastRayTracedShadow::Disabled",
    },
}

def legacy_defaults(comp_export):
    leaf = (comp_export.get("ClassPath") or comp_export.get("Type") or "").rsplit(".", 1)[-1]
    have = comp_export.get("Properties") or {}
    return {k: v for k, v in LEGACY_DEFAULTS_415.get(leaf, {}).items() if k not in have}

def comp_is_ucs(c):
    return "UserConstructionScript" in str((c.get("Properties") or {}).get("CreationMethod", ""))

def comp_is_instance(c):
    return str((c.get("Properties") or {}).get("CreationMethod", "")).endswith("::Instance")

class Cooked(object):
    def __init__(self, exports):
        self.ex = exports
        self.children = {}
        for i, e in enumerate(exports):
            self.children.setdefault(e.get("OuterIdx", -1), []).append(i)
        self.level_idx = next((i for i, e in enumerate(exports)
                               if e.get("Type") == "Level" and e.get("Name") == "PersistentLevel"), None)
        self.actors = []
        for i in self.children.get(self.level_idx, []):
            e = exports[i]
            cp = e.get("ClassPath") or ""
            if not cp or not isinstance(e.get("Properties"), dict):
                continue
            if "RootComponent" not in e["Properties"] and not self.comps_of(i):
                continue            # not an actor (Model, nav data, reach specs ...)
            self.actors.append(i)

    def ref_idx(self, ref):
        if not is_ref(ref):
            return None
        m = re.search(r"\.(\d+)$", ref.get("ObjectPath") or "")
        if not m:
            return None
        i = int(m.group(1))
        return i if 0 <= i < len(self.ex) else None

    def comps_of(self, ai):
        """component exports of an actor (direct subobjects that are components)"""
        out = []
        for i in self.children.get(ai, []):
            e = self.ex[i]
            cp = e.get("ClassPath") or ""
            if cp.endswith("Component") or (e.get("Type") or "").endswith("Component"):
                out.append(i)
        return out

    def hulls_of(self, ai):
        """brush-local convex hulls of a brush actor (from baked BrushBodySetup)"""
        for ci in self.comps_of(ai):
            c = self.ex[ci]
            bi = self.ref_idx((c.get("Properties") or {}).get("BrushBodySetup"))
            if bi is None:
                continue
            ag = ((self.ex[bi].get("Properties") or {}).get("AggGeom") or {})
            hulls = []
            for ce in ag.get("ConvexElems") or []:
                pts = [(v.get("X", 0.0), v.get("Y", 0.0), v.get("Z", 0.0)) for v in (ce.get("VertexData") or [])]
                if all(math.isfinite(c2) for p in pts for c2 in p) and len(pts) >= 4:
                    hulls.append(pts)
            for be in ag.get("BoxElems") or []:
                c0 = be.get("Center") or {}
                hx, hy, hz = be.get("X", 0) / 2.0, be.get("Y", 0) / 2.0, be.get("Z", 0) / 2.0
                cx, cy, cz = c0.get("X", 0), c0.get("Y", 0), c0.get("Z", 0)
                hulls.append([(cx + sx * hx, cy + sy * hy, cz + sz * hz)
                              for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
            if hulls:
                return hulls
        return []

    def cls_name(self, i):
        cp = self.ex[i].get("ClassPath") or ""
        return cp.rsplit(".", 1)[-1]

def is_light_family(clsname):
    return any(h in clsname for h in LIGHT_ACTOR_HINT)

# COLLISION_BlockingVolumes too (CTF-Rush-v02): an author StaticMeshActor at the origin (its middle floor, no saved location) was matched to this merged mesh by class
# and place, patched onto it and then deleted with it ("merged-bv-mesh"): the floor was gone from the level
SHELL_PREFIXES = ("COLLISION_BSP_", "COLLISION_Landscape", "COLLISION_WorldBSP", "COLLISION_BlockingVolumes")

def is_shell_label(lab):
    """The world shell the BSP and landscape legs spawn (COLLISION_BSP_n, COLLISION_Landscape): StaticMeshActors at the world origin that carry
    the whole level's geometry.  They belong to no source actor, so the t3d restore must never take one for the twin of a source actor."""
    return str(lab or "").startswith(SHELL_PREFIXES)

def shell_attach_problems(rows):
    """rows: (label, attach parent name or None, location (x,y,z), scale (x,y,z)).  A shell actor is a root actor at the origin, scale 1.
    FR-LostMemories: 10 of the 15 COLLISION_BSP_n were attached to cloth, statue and tower actors (0.2x and 2x scaled, turned): the shell stood
    in the wrong places and 9 player starts had no floor."""
    bad = []
    for lab, par, loc, sc in rows:
        if not is_shell_label(lab): continue
        if par or any(abs(c) > 0.5 for c in loc) or any(abs(c - 1.0) > 1e-3 for c in sc): bad.append(lab)
    return bad

LOCAL_LIGHT_COMPS = ("PointLightComponent", "SpotLightComponent", "RectLightComponent")

def forced_light_props(c, lights):
    """Property lines (prop -> text) that REPLACE the dumped ones on a local light component created by the t3d path while the
    source lights are off (convert stage).  The lights leg runs BEFORE this restore, so a light that only arrives here (a point
    light carried by a StaticMeshActor the import had not placed: FR-Platforms statics13, SM_Liandri_Flourescent_Lightbulb*) would
    keep its dumped Static/Stationary mobility and fail the QA gate 'lights_all_movable'.  Same values lights_fix.py gives every
    point light: movable, no shadows.  {} when the source lights are on (rebake path: baked as authored) or for any other class."""
    leaf = (c.get("ClassPath") or c.get("Type") or "").rsplit(".", 1)[-1]
    if lights or leaf not in LOCAL_LIGHT_COMPS:
        return {}
    return {"Mobility": "EComponentMobility::Movable", "CastShadows": "False"}

def actor_t3d(ck, ai, live_comp_names, asset_ok, stats, lights=False):
    """T3D text for cooked actor export ai.  live_comp_names: component names
    that exist on a freshly spawned instance of the class (None = unknown).
    lights: the source lights are restored (rebake path); False = convert stage, local lights are made movable."""
    e = ck.ex[ai]
    name = e["Name"]
    cp = e["ClassPath"]
    L = ["      Begin Actor Class=%s Name=%s" % (cp, name)]
    body = []
    hulls = ck.hulls_of(ai)
    is_brush = bool(hulls) or "Brush" in (e.get("Properties") or {})
    if is_brush:
        polys, n = brush_polys(hulls)
        if n < 4:
            stats["brush_nohull"] = stats.get("brush_nohull", 0) + 1
            return None
        mname = "Model_%s" % re.sub(r"[^A-Za-z0-9_]", "_", name)
        L += ["         Begin Brush Name=%s" % mname, "            Begin PolyList", polys,
              "            End PolyList", "         End Brush"]
        body.append("         Brush=Model'\"%s\"'" % mname)
    inst_names = []
    for ci in ck.comps_of(ai):
        c = ck.ex[ci]
        cname = c["Name"]
        if comp_is_ucs(c):
            continue
        declared = False
        if live_comp_names is not None and cname not in live_comp_names:
            if comp_is_instance(c) and c.get("ClassPath"):
                L += ["         Begin Object Class=%s Name=\"%s\"" % (c["ClassPath"], cname), "         End Object"]
                inst_names.append((cname, c))
                declared = True
            else:
                stats["comp_absent"] = stats.get("comp_absent", 0) + 1
                continue
        lines = []
        props = c.get("Properties") or {}
        if is_brush and (c.get("ClassPath") or "").endswith("BrushComponent"):
            lines.append("            Brush=Model'\"%s\"'" % mname)
        if declared:
            par = props.get("AttachParent")
            if is_level_ref(par):
                pn = ref_parts(par)[1].rsplit(".", 1)[-1]
                if live_comp_names is None or pn in live_comp_names:
                    lines.append("            AttachParent=%s" % pn)
        forced = forced_light_props(c, lights)
        for k, v in props.items():
            if k in COMP_SKIP_PROPS or is_level_ref(v) or is_delegate(v) or k in forced:
                continue
            try:
                lines.append("            %s=%s" % (k, ue_text(v, asset_ok)))
                stats["t3d_props"] = stats.get("t3d_props", 0) + 1
            except Unwritable as ex:
                stats["t3d_dropped"] = stats.get("t3d_dropped", 0) + 1
        for k, v in forced.items():
            lines.append("            %s=%s" % (k, v))
            if k == "Mobility":
                stats["lights_forced_movable"] = stats.get("lights_forced_movable", 0) + 1
        for k, v in legacy_defaults(c).items():
            lines.append("            %s=%s" % (k, ue_text(v, asset_ok)))
        if lines:
            L.append("         Begin Object Name=\"%s\"" % cname)
            L += lines
            L.append("         End Object")
    L += body
    for k, v in (e.get("Properties") or {}).items():
        if k in ACTOR_SKIP_PROPS or is_level_ref(v) or is_delegate(v):
            continue
        if isinstance(v, list) and v and all(is_level_ref(x) for x in v):
            continue
        if k == "Settings" and isinstance(v, dict) and (e.get("Type") == "PostProcessVolume" or cp.endswith("PostProcessVolume")):
            try:
                import ppv_fidelity
                v = ppv_fidelity.complete_settings(v)       # overridden but not stored = the 4.15 default, not the 5.9 one
            except Exception:
                pass
        try:
            L.append("         %s=%s" % (k, ue_text(v, asset_ok)))
            stats["t3d_props"] = stats.get("t3d_props", 0) + 1
        except Unwritable:
            stats["t3d_dropped"] = stats.get("t3d_dropped", 0) + 1
    for n_i, (cname, c) in enumerate(inst_names):
        L.append("         InstanceComponents(%d)=%s" % (n_i, cname))
    L.append("         ActorLabel=%s" % quote(name))
    L.append("      End Actor")
    return "\n".join(L)

# ==========================================================================
# editor side
# ==========================================================================
def main():
    PKG = os.environ["MAPPORT_OUTPKG"]
    JSON_IN = os.environ["MAPPORT_JSON"]
    SF = os.environ.get("MAPPORT_STATUS", "/tmp/faithful_restore.txt")
    LIGHTS = os.environ.get("MAPPORT_FAITHFUL_LIGHTS", "0") == "1"
    T3D_OUT = os.environ.get("MAPPORT_FAITHFUL_T3D", SF + ".t3d")
    MATERIALS = os.environ.get("MAPPORT_FAITHFUL_MATERIALS", "0") == "1"
    USER_SKIP = set(x for x in os.environ.get("MAPPORT_FAITHFUL_SKIP", "").split(",") if x)
    open(SF, "w").close()
    def m(s):
        with open(SF, "a") as f:
            f.write(str(s) + "\n")
        unreal.log("FAITHFUL: " + str(s))

    exports = json.load(open(JSON_IN, encoding="utf-8"))
    if not exports or "ClassPath" not in exports[0]:
        m("FATAL: dump has no ClassPath annotations (re-run the dumper, v4+)")
        return
    ck = Cooked(exports)
    m("cooked level actors=%d lights=%s" % (len(ck.actors), LIGHTS))

    # classes that are owned by another leg or are not placeable source actors
    NEVER = {"WorldSettings", "UTWorldSettings", "LevelScriptActor", "Brush", "NavMeshBoundsVolume",
             "RecastNavMesh", "UTRecastNavMesh", "AbstractNavData", "InstancedFoliageActor",
             "Landscape", "LandscapeProxy", "LandscapeStreamingProxy", "LandscapeGizmoActiveActor",
             "DefaultPhysicsVolume", "GameplayDebuggerPlayerManager", "AtmosphericFog",
             "UTPathNode", "NavigationData", "GroupActor"}
    # physics volumes: reconstruct_volumes + volume_contain own UTWaterVolume / UTPainVolume / KillZVolume (walkable
    # pool logic); restoring the raw brush as well would double the volume.  PainCausingVolume, plain PhysicsVolume
    # and UTKillZVolume are built by no other leg (FR-Cheops: 2 PainCausingVolumes in the source, none in the
    # client), so they are imported here like every other brush volume: the author's brush from the hull, all
    # dumped properties (DamagePerSec, DamageType, bPainCausing, TerminalVelocity, FluidFriction, Priority ...);
    # their collision body comes from the volume-body rebuild that follows this leg (rebuild_volumes.py).
    # MAPPORT_FAITHFUL_PHYSVOLS: 1 = import all six here, none = import none of the six (the rule before this one).
    PHYS = {"UTWaterVolume", "UTPainVolume", "KillZVolume"}
    PHYS_UNOWNED = {"PainCausingVolume", "PhysicsVolume", "UTKillZVolume"}
    _pv = os.environ.get("MAPPORT_FAITHFUL_PHYSVOLS", "0")
    if _pv != "1":
        NEVER |= PHYS
    if _pv == "none":
        NEVER |= PHYS_UNOWNED
    NEVER |= USER_SKIP

    world = ue.load_map(PKG)
    if not world:
        m("FATAL: cannot load " + PKG); return
    eas = ue.actors()
    eal = ue.assets
    # a volume that reconstruct_volumes.py already rebuilt as Recon_Vol_<name> (the volume leg ran before this import: FR-Megapheus-v01, FR-Cheops) is not imported a second time:
    # the import would make 22 doubled PhysicsVolume / UTCustomPhysicsVolume of equal priority, and the imported brush of a ROTATED volume sits away from the author's place
    RECON_DONE = set()
    for _a in eas.get_all_level_actors():
        try:
            _l = _a.get_actor_label()
            if _l.startswith("Recon_Vol_"): RECON_DONE.add(_l[len("Recon_Vol_"):])
        except Exception:
            pass
    if RECON_DONE: m("volumes already rebuilt by the volume leg, not imported again: %d" % len(RECON_DONE))

    _exists = {}
    def asset_ok(p):
        pkg = p.split(".", 1)[0]
        if pkg.startswith("/Script/"):
            return True
        r = _exists.get(pkg)
        if r is None:
            try:
                r = bool(ue.asset_exists(pkg))
            except Exception:
                r = False
            if not r and not pkg.startswith("/Game/"):
                try:                 # engine/plugin content is not always in the asset registry
                    r = unreal.load_asset(pkg) is not None
                except Exception:
                    r = False
            _exists[pkg] = r
        return r

    def live_index():
        acts = list(eas.get_all_level_actors())
        by_label, by_cls = {}, {}
        for a in acts:
            try:
                lab = a.get_actor_label()
            except Exception:
                continue
            by_label.setdefault(lab, []).append(a)
            if is_shell_label(lab):
                continue                  # never a twin of a source actor (match A: "same class at the same place" took them at the origin)
            by_cls.setdefault(a.get_class().get_name(), []).append(a)
        return acts, by_label, by_cls

    def cooked_root_loc(ai):
        e = ck.ex[ai]
        ri = ck.ref_idx((e.get("Properties") or {}).get("RootComponent"))
        if ri is None:
            return None
        p = (ck.ex[ri].get("Properties") or {}).get("RelativeLocation") or {}
        return (float(p.get("X", 0.0)), float(p.get("Y", 0.0)), float(p.get("Z", 0.0)))

    def match_all(by_label, by_cls):
        """one-to-one cooked actor -> live actor.  A: same class at the same
        place; B: label == cooked name (any class: substitutions/stand-ins);
        C: one-per-map lighting actors."""
        used, out = set(), {}
        def take(ai, a):
            out[ai] = a; used.add(path_of(a))
        for ai in ck.actors:
            cn, loc = ck.cls_name(ai), cooked_root_loc(ai)
            if loc is None:
                continue
            best = None
            for a in by_cls.get(cn, []):
                if path_of(a) in used:
                    continue
                l = a.get_actor_location()
                d = abs(l.x - loc[0]) + abs(l.y - loc[1]) + abs(l.z - loc[2])
                if d <= 1.5 and (best is None or d < best[0]):
                    best = (d, a)
            if best:
                take(ai, best[1])
        for ai in ck.actors:
            if ai in out:
                continue
            name, cn = ck.ex[ai]["Name"], ck.cls_name(ai)
            for lab in (name, "RESTORED_" + name, "RESTORED_REFL_" + name):
                c = [a for a in by_label.get(lab, []) if path_of(a) not in used]
                if c:
                    same = [a for a in c if a.get_class().get_name() == cn]
                    take(ai, (same or c)[0]); break
        for ai in ck.actors:
            if ai in out:
                continue
            cn = ck.cls_name(ai)
            c = [a for a in by_cls.get(cn, []) if path_of(a) not in used]
            if is_light_family(cn) and cooked_cls_count.get(cn) == 1 and len(c) == 1:
                take(ai, c[0])
        return out

    def path_of(o):
        try:
            return o.get_path_name() if o else ""
        except Exception:
            return ""

    acts, by_label, by_cls = live_index()
    cooked_cls_count = {}
    for ai in ck.actors:
        cooked_cls_count[ck.cls_name(ai)] = cooked_cls_count.get(ck.cls_name(ai), 0) + 1
    live_of = match_all(by_label, by_cls)

    def primary_asset_missing(ai):
        """native mesh/particle actors whose asset is not in the tree would
        spawn as empty shells (the recover legs own those) -> do not spawn."""
        for ci in ck.comps_of(ai):
            pr = ck.ex[ci].get("Properties") or {}
            for k in ("StaticMesh", "SkeletalMesh", "Template"):
                v = pr.get(k)
                if is_ref(v) and not is_level_ref(v):
                    p = asset_path(v)
                    if p and not asset_ok(p):
                        return True
        return False

    # ---------------- phase 1: SPAWN missing actors through T3D ----------------
    stats = {}
    todo = []
    replace_of = {}
    skipped_cls = {}
    for ai in ck.actors:
        cn = ck.cls_name(ai)
        base = cn[:-2] if cn.endswith("_C") else cn
        if cn in NEVER or base in NEVER or str(ck.ex[ai].get("Name")) in RECON_DONE:
            skipped_cls[cn] = skipped_cls.get(cn, 0) + 1
            continue
        if (ck.ex[ai].get("ClassPath") or "").startswith("/UnrealTournament/Content/") or \
           ck.ex[ai].get("Type") == "LevelScriptActor":
            continue
        replace = False
        if ai in live_of:
            lcn = live_of[ai].get_class().get_name()
            if LIGHTS and is_light_family(cn):
                replace = True          # source light = archetype + cooked delta, exactly (no stand-in drift)
            elif lcn != cn and not lcn.startswith("StaticMeshActor"):
                replace = True          # wrong-class stand-in (object-name class guess) and the true class exists
            else:
                continue
        if (ck.ex[ai].get("ClassPath") or "").startswith("/Script/") and primary_asset_missing(ai):
            skipped_cls[cn + "(asset-missing)"] = skipped_cls.get(cn + "(asset-missing)", 0) + 1
            continue
        if is_light_family(cn) and not LIGHTS and "ReflectionCapture" not in cn and "Lightmass" not in cn:
            skipped_cls[cn + "(lights-off)"] = skipped_cls.get(cn + "(lights-off)", 0) + 1
            continue
        if replace:
            replace_of[ai] = live_of[ai]
        todo.append(ai)
    m("spawn candidates=%d skipped=%s" % (len(todo), skipped_cls))

    # resolve classes + probe default component names (one temp spawn per class)
    cls_cache, comp_names = {}, {}
    def load_cls(cp):
        if cp in cls_cache:
            return cls_cache[cp]
        c = None
        try:
            if cp.startswith("/Script/"):
                c = ue.load_class(cp)          # follows native classes that moved module
            elif asset_ok(cp):
                c = unreal.load_class(None, cp)
        except Exception:
            c = None
        cls_cache[cp] = c
        return c
    blocks, spawned_cls, unresolved = [], {}, {}
    spawned_names = set()
    for ai in todo:
        e = ck.ex[ai]
        cp = e["ClassPath"]
        cls = load_cls(cp)
        if cls is None:
            unresolved[cp] = unresolved.get(cp, 0) + 1
            continue
        if cp not in comp_names:
            names = None
            try:
                probe = eas.spawn_actor_from_class(cls, unreal.Vector(0, 0, -900000.0), unreal.Rotator(0, 0, 0))
                if probe:
                    names = set(c.get_name() for c in probe.get_components_by_class(unreal.ActorComponent))
                    eas.destroy_actor(probe)
            except Exception as ex:
                m("probe fail %s %r" % (cp, ex))
            comp_names[cp] = names
        if comp_names[cp] is None:
            unresolved[cp + " (unspawnable)"] = unresolved.get(cp + " (unspawnable)", 0) + 1
            continue
        try:
            t = actor_t3d(ck, ai, comp_names[cp], asset_ok, stats, LIGHTS)
        except Exception as ex:
            m("t3d fail %s %r" % (e["Name"], ex)); t = None
        if t:
            if ai in replace_of:
                try:
                    loss_ok.removed(replace_of[ai], 'faithful_restore', 'replaced by the cooked actor of the same name')
                    eas.destroy_actor(replace_of[ai])
                    stats["replaced"] = stats.get("replaced", 0) + 1
                except Exception as ex:
                    m("replace-destroy fail %s %r" % (e["Name"], ex)); continue
            blocks.append(t)
            spawned_names.add(e["Name"])
            spawned_cls[ck.cls_name(ai)] = spawned_cls.get(ck.cls_name(ai), 0) + 1
    m("t3d actors=%d by_class=%s" % (len(blocks), spawned_cls))
    if unresolved:
        m("unresolved classes (not in the 5.8 tree; left to bp-static/known-gap): %s" % unresolved)
    m("t3d stats=%s hull_faces=%s" % (stats, HULL_STATS))
    if blocks:
        # "Begin Map" needs a name of its own.  Without one the level factory (ULevelFactory::FactoryCreateText)
        # takes the first "Name=" in the text - the first ACTOR's - as the map name, renames the map package to it
        # and skips 5 + len(name) characters after "Begin Map": with an actor name of 18 characters or more that
        # cuts into the first "Begin Actor" line and the first actor of the import is silently dropped
        # (FR-CaveAssault: its sun DirectionalLight_0; 30 of 45 host-a maps and 13 of 21 host-b maps lost one actor).
        # The name is a fixed one, not the package's own: the package is renamed for the length of the import as
        # it always was, and the save below renames it back (the save-as path every map was built through).
        t3d_text, moved = ue.fix_t3d_classes("Begin Map Name=MapportFaithfulT3D\n   Begin Level\n" + "\n".join(blocks) + "\n   End Level\nBegin Surface\nEnd Surface\nEnd Map\n")
        if moved:
            m("class paths remapped for this engine: %s" % moved)
        with open(T3D_OUT, "w") as f:
            f.write(t3d_text)
        n0 = len(acts)
        unreal.SystemLibrary.execute_console_command(world, "MAP IMPORTADD FILE=" + T3D_OUT)
        # Map_Import leaves the world cleaned-up (components unregistered):
        # save + reload gives a properly initialised world for the patch phase.
        ok = ue.save_map(world, PKG)
        world = ue.load_map(PKG)
        acts, by_label, by_cls = live_index()
        m("imported: actors %d -> %d (save=%s)" % (n0, len(acts), ok))
        # save=False here does not mean the map was not saved: on a map that already has built lighting the .umap
        # is written and the <Map>_BuiltData package then refuses to save (its registry has lost RF_Standalone:
        # "saving the package would cause data loss"); the old BuiltData stays on disk until the next bake.
        import_saved = bool(ok)

    # ---------------- phase 2: PATCH every matched actor by reflection ----------------
    live_of = match_all(by_label, by_cls)      # cooked actor index -> live actor
    name_to_ai = {}
    for ai in ck.actors:
        name_to_ai.setdefault(ck.ex[ai]["Name"], ai)

    # guard: every actor written into the T3D must be in the map after the import (as its own class)
    if blocks:
        lost = []
        for ai in ck.actors:
            nm = ck.ex[ai]["Name"]
            if nm in spawned_names and name_to_ai.get(nm) == ai:
                a = live_of.get(ai)
                try:
                    okc = a is not None and a.get_class().get_name() == ck.cls_name(ai)
                except Exception:
                    okc = False
                if not okc:
                    lost.append("%s %s" % (ck.cls_name(ai), nm))
        m("T3D-IMPORT %s written=%d missing=%d save=%s%s" % (
            "FAIL" if lost else "OK", len(spawned_names), len(lost), import_saved,
            (": " + ", ".join(lost[:40])) if lost else ""))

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
        k = key.replace("_", "").lower()
        if k in tab:
            return tab[k]
        if len(key) > 1 and key[0] == "b" and key[1].isupper():
            return tab.get(key[1:].replace("_", "").lower())
        return None

    SKIP = object()
    def enum_member(et, s):
        want = str(s).split("::")[-1].replace("_", "").lower()
        for n in dir(et):
            if n.startswith("_") or not n[0].isupper():
                continue
            if n.replace("_", "").lower() == want:
                v = getattr(et, n)
                if isinstance(v, et):
                    return v
        mm = re.match(r"^newenumerator(\d+)$", want)
        if mm:
            for n in dir(et):
                if n.replace("_", "").lower() == want:
                    return getattr(et, n)
        return SKIP

    def resolve_level_ref(v, owner_actor):
        cls, inner, _ = ref_parts(v)
        tail = inner.split(":PersistentLevel.", 1)[-1] if ":PersistentLevel." in inner else None
        if not tail:
            return SKIP
        parts = tail.split(".")
        ai = name_to_ai.get(parts[0])
        a = live_of.get(ai) if ai is not None else None
        if a is None:
            return SKIP
        if len(parts) == 1:
            return a
        for c in a.get_components_by_class(unreal.ActorComponent):
            if c.get_name() == parts[1]:
                return c
        return SKIP

    def conv(cur, v, owner_actor, elem_hint=None):
        if isinstance(cur, bool):
            return bool(v) if isinstance(v, (bool, int)) else SKIP
        if isinstance(cur, int) and not isinstance(cur, bool):
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return int(v)
            return SKIP
        if isinstance(cur, float):
            return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else SKIP
        if isinstance(cur, unreal.EnumBase):
            return enum_member(type(cur), v) if isinstance(v, str) else SKIP
        if isinstance(cur, unreal.Name):
            return unreal.Name(str(v)) if isinstance(v, str) else SKIP
        if isinstance(cur, unreal.Text):
            if isinstance(v, dict):
                v = v.get("SourceString", v.get("CultureInvariantString", v.get("LocalizedString", "")))
            return unreal.Text(str(v)) if v is not None else SKIP
        if isinstance(cur, str):
            return str(v) if isinstance(v, str) else SKIP
        if isinstance(cur, unreal.StructBase):
            if not isinstance(v, (dict, list)):
                return SKIP
            try:
                txt = ue_text(v, asset_ok)
            except Unwritable:
                return SKIP
            try:
                s = cur.copy() if hasattr(cur, "copy") else cur
                s.import_text(txt)
                return s
            except Exception:
                return SKIP
        if isinstance(cur, unreal.Array):
            if not isinstance(v, list):
                return SKIP
            try:
                arr = cur
                arr.resize(len(v))
                for i, x in enumerate(v):
                    nv = conv(arr[i], x, owner_actor)
                    if nv is SKIP:
                        if is_level_ref(x) or (is_ref(x) and arr[i] is None):
                            nv = obj_of(x, owner_actor)
                        if nv is SKIP:
                            return SKIP
                    arr[i] = nv
                return arr
            except Exception:
                return SKIP
        if cur is None or isinstance(cur, unreal.Object):
            if v is None:
                return SKIP
            return obj_of(v, owner_actor)
        return SKIP

    def obj_of(v, owner_actor):
        if not is_ref(v):
            return SKIP
        if is_level_ref(v):
            return resolve_level_ref(v, owner_actor)
        p = asset_path(v)
        if not p or not asset_ok(p):
            return SKIP
        try:
            if ref_parts(v)[0] in ("BlueprintGeneratedClass", "Class", "WidgetBlueprintGeneratedClass"):
                o = unreal.load_class(None, p)
            else:
                o = unreal.load_asset(p.split(".", 1)[0]) if p.split(".", 1)[0].rsplit("/", 1)[-1] == p.rsplit(".", 1)[-1] else unreal.load_object(None, p)
            return o if o is not None else SKIP
        except Exception:
            return SKIP

    # actors whose root is attached to ANOTHER actor store a parent-relative
    # transform: re-attach (keep-relative) so they sit where the source has them
    n_att = n_world = 0
    for ai, a in live_of.items():
        e = ck.ex[ai]
        ri = ck.ref_idx((e.get("Properties") or {}).get("RootComponent"))
        if ri is None:
            continue
        par = (ck.ex[ri].get("Properties") or {}).get("AttachParent")
        if not is_level_ref(par):
            continue
        tail = ref_parts(par)[1].split(":PersistentLevel.", 1)[-1].split(".")
        if tail[0] == e["Name"] or len(tail) < 2:
            continue
        pai = name_to_ai.get(tail[0])
        pa = live_of.get(pai) if pai is not None else None
        try:
            if a.get_attach_parent_actor() is not None:
                continue
            loc = cooked_root_loc(ai)
            l = a.get_actor_location()
            if abs(l.x - loc[0]) + abs(l.y - loc[1]) + abs(l.z - loc[2]) > 1.5:
                continue                  # already placed in world space by another leg
            pc = None if pa is None else next((c for c in pa.get_components_by_class(unreal.SceneComponent) if c.get_name() == tail[1]), None)
            if pc is None:
                # the attach parent is not in the map (Landscape and the other classes this leg never spawns, or
                # an actor nothing built): the recorded transform is parent-relative, so the actor gets its SOURCE
                # WORLD transform, composed up the cooked attach chain (xform_chain.py).  FR-DormantCoast: 46
                # actors attached to the Landscape sat at their landscape-local numbers, up to 18,000 uu off.
                wl, wr, ws = xform_chain.world_of(ck.ex, ri)
                a.set_actor_transform(unreal.Transform(unreal.Vector(*wl), unreal.Rotator(roll=wr[2], pitch=wr[0], yaw=wr[1]),
                                                       unreal.Vector(*ws)), False, True)
                n_world += 1
                continue
            R = unreal.AttachmentRule.KEEP_RELATIVE
            a.attach_to_component(pc, unreal.Name("None"), R, R, R, False)
            n_att += 1
        except Exception as ex:
            m("attach fail %s %r" % (e["Name"], ex))
    m("re-attached child actors=%d placed_by_source_world(parent not built)=%d" % (n_att, n_world))
    # SHELL-CHECK: the world shell stays a root actor at the origin.  A map saved by an older run may already have it attached: put it back.
    rows = []
    for a in eas.get_all_level_actors():
        try:
            lab = a.get_actor_label()
            if not is_shell_label(lab): continue
            par = a.get_attach_parent_actor()
            if par is not None:
                a.detach_from_actor(unreal.DetachmentTransformRule(unreal.DetachmentRule.KEEP_WORLD, unreal.DetachmentRule.KEEP_WORLD, unreal.DetachmentRule.KEEP_WORLD, False))
                a.set_actor_transform(unreal.Transform(unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0), unreal.Vector(1, 1, 1)), False, True)
                m("SHELL-REPAIR %s was attached to %s: detached, back at the origin" % (lab, par.get_actor_label()))
            t = a.get_actor_transform()
            rows.append((lab, None, (t.translation.x, t.translation.y, t.translation.z), (t.scale3d.x, t.scale3d.y, t.scale3d.z)))
        except Exception as ex:
            m("shell check %r" % ex)
    _bad = shell_attach_problems(rows)
    m("SHELL-CHECK %s shell actors=%d moved/attached=%s" % ("FAIL" if _bad else "OK", len(rows), _bad))

    pst = {"set": 0, "same": 0, "skip": 0, "noattr": 0, "err": 0, "owned": 0}
    noattr, errs = {}, {}
    def same(a, b):
        try:
            if isinstance(a, float) or isinstance(b, float):
                return abs(float(a) - float(b)) <= 1e-4 * max(1.0, abs(float(a)))
            if isinstance(a, unreal.StructBase) and isinstance(b, unreal.StructBase):
                return a.export_text() == b.export_text()
            if isinstance(a, unreal.Array) and isinstance(b, (unreal.Array, list)):
                return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
            return a == b
        except Exception:
            return False

    def apply(obj, key, v, owner_actor, tag):
        n = pyname(obj, key)
        if n is None:
            try:                       # Blueprint member variables: raw name, not in the python type
                obj.get_editor_property(key); n = key
            except Exception:
                n = None
        if n is None:
            pst["noattr"] += 1; noattr["%s.%s" % (tag, key)] = noattr.get("%s.%s" % (tag, key), 0) + 1
            return
        try:
            cur = obj.get_editor_property(n)
        except Exception:
            pst["noattr"] += 1; return
        try:
            before = cur.copy() if isinstance(cur, (unreal.StructBase, unreal.Array)) and hasattr(cur, "copy") else cur
        except Exception:
            before = cur
        nv = conv(cur, v, owner_actor)
        if nv is SKIP:
            pst["skip"] += 1; return
        if same(before, nv):
            pst["same"] += 1; return
        try:
            obj.set_editor_property(n, nv)
            pst["set"] += 1
        except Exception as ex:
            pst["err"] += 1; errs["%s.%s" % (tag, key)] = str(ex)[:120]

    def recovered(o):
        return path_of(o).startswith("/Game/RecoveredMaps/")

    patched = 0
    for ai, a in live_of.items():
        e = ck.ex[ai]
        cn = ck.cls_name(ai)
        fam_light = is_light_family(cn)
        if fam_light and not LIGHTS and "ReflectionCapture" not in cn and "Lightmass" not in cn:
            continue
        base = cn[:-2] if cn.endswith("_C") else cn
        if cn in NEVER or base in NEVER:
            continue
        try:
            a.modify()
        except Exception:
            pass
        live_comps = {}
        for c in a.get_components_by_class(unreal.ActorComponent):
            live_comps[c.get_name()] = c
        root_ci = ck.ref_idx((e.get("Properties") or {}).get("RootComponent"))
        for ci in ck.comps_of(ai):
            c = ck.ex[ci]
            if comp_is_ucs(c):
                continue
            lc = live_comps.get(c["Name"])
            if lc is None:
                continue
            ccn = (c.get("ClassPath") or "").rsplit(".", 1)[-1]
            if any(h in ccn for h in LIGHT_COMP_HINT) and not LIGHTS and "ReflectionCapture" not in ccn:
                continue
            props = c.get("Properties") or {}
            for k, v in props.items():
                if k in COMP_SKIP_PROPS or is_delegate(v):
                    continue
                if is_level_ref(v) and not isinstance(v, list):
                    # same-actor component pointers are structural (auto-wired)
                    tail = ref_parts(v)[1].split(":PersistentLevel.", 1)[-1]
                    if tail.split(".")[0] == e["Name"]:
                        continue
                if k in ("RelativeLocation", "RelativeRotation", "RelativeScale3D") and ci == root_ci:
                    continue                 # actor transform handled below
                if k in ("StaticMesh", "OverrideMaterials") and not MATERIALS:
                    pst["owned"] += 1; continue      # mesh/material binding: recover/CollFix/MatFix legs own it
                apply(lc, k, v, a, ccn)
                if k == "BodyInstance" and isinstance(v, dict) and isinstance(lc, unreal.PrimitiveComponent):
                    # FBodyInstance must be driven through the setters: a raw
                    # struct write is re-derived from the profile on PostEditChange
                    try:
                        prof = v.get("CollisionProfileName")
                        if isinstance(prof, str) and prof and prof != "Custom":
                            if str(lc.get_collision_profile_name()) != prof:
                                lc.set_collision_profile_name(prof); pst["set"] += 1
                        ce = v.get("CollisionEnabled")
                        if isinstance(ce, str):
                            cev = enum_member(unreal.CollisionEnabled, ce)
                            if cev is not SKIP and lc.get_collision_enabled() != cev:
                                lc.set_collision_enabled(cev); pst["set"] += 1
                    except Exception as ex:
                        errs["BodyInstance." + ccn] = str(ex)[:120]
        if LIGHTS:
            for ci in ck.comps_of(ai):
                lc = live_comps.get(ck.ex[ci]["Name"])
                if lc is not None and not comp_is_ucs(ck.ex[ci]):
                    for k, v in legacy_defaults(ck.ex[ci]).items():
                        apply(lc, k, v, a, "legacy")
        if e["Name"] in spawned_names and "SpawnCollisionHandlingMethod" not in (e.get("Properties") or {}):
            try:                       # the level factory stamps AlwaysSpawn on every import
                a.set_editor_property("spawn_collision_handling_method", unreal.SpawnActorCollisionHandlingMethod.UNDEFINED)
            except Exception:
                pass
        for k, v in (e.get("Properties") or {}).items():
            if k in ACTOR_SKIP_PROPS or is_delegate(v):
                continue
            if is_level_ref(v):
                tail = ref_parts(v)[1].split(":PersistentLevel.", 1)[-1]
                if tail.split(".")[0] == e["Name"]:
                    continue
            apply(a, k, v, a, cn)
        # root transform (rotation/scale drift; location only when clearly this actor)
        # Recon_Vol_*: a box volume rebuilt by reconstruct_volumes.py has its size in the actor scale; the author's scale (mostly 1, the size sits in his brush) would shrink it to
        # the 200 cube of the default brush (FR-CWLv9d 2026-12-26: 18 of 25 pain zones, FR-RAILROADS and FR-Nova_WIP2 one each)
        if root_ci is not None and a.get_class().get_name() == cn and not str(a.get_actor_label()).startswith("Recon_Vol_"):
            rp = ck.ex[root_ci].get("Properties") or {}
            if "AttachParent" not in rp or not is_level_ref(rp.get("AttachParent")) or \
               ref_parts(rp["AttachParent"])[1].split(":PersistentLevel.", 1)[-1].split(".")[0] == e["Name"]:
                try:
                    L0 = rp.get("RelativeLocation") or {}
                    R0 = rp.get("RelativeRotation") or {}
                    if not R0 and cn in class_rot_default.DEFAULT_ROT:       # not in the dump = the class default, not 0 (class_rot_default.py)
                        _d = class_rot_default.DEFAULT_ROT[cn]; R0 = {"Pitch": _d[0], "Yaw": _d[1], "Roll": _d[2]}
                    S0 = rp.get("RelativeScale3D") or {}
                    loc = unreal.Vector(float(L0.get("X", 0)), float(L0.get("Y", 0)), float(L0.get("Z", 0)))
                    rot = unreal.Rotator(roll=float(R0.get("Roll", 0)), pitch=float(R0.get("Pitch", 0)), yaw=float(R0.get("Yaw", 0)))
                    sc = unreal.Vector(float(S0.get("X", 1)), float(S0.get("Y", 1)), float(S0.get("Z", 1)))
                    cl, cr, cs = a.get_actor_location(), a.get_actor_rotation(), a.get_actor_scale3d()
                    dl = abs(cl.x - loc.x) + abs(cl.y - loc.y) + abs(cl.z - loc.z)
                    dr = max(abs(((cr.pitch - rot.pitch + 180) % 360) - 180), abs(((cr.yaw - rot.yaw + 180) % 360) - 180),
                             abs(((cr.roll - rot.roll + 180) % 360) - 180))
                    ds = abs(cs.x - sc.x) + abs(cs.y - sc.y) + abs(cs.z - sc.z)
                    if (dl > 0.05 and (fam_light or dl <= 1.5)) or dr > 0.02 or ds > 1e-4:
                        a.set_actor_transform(unreal.Transform(loc if (fam_light or dl <= 1.5) else cl, rot, sc), False, True)
                        pst["xf"] = pst.get("xf", 0) + 1
                except Exception as ex:
                    errs["xf." + cn] = str(ex)[:120]
        patched += 1
    # Blueprint actors whose native parent is a StaticMeshActor (BP_Rotate_Mesh_C: 14 fans on FR-Flux_UT4) carry their mesh only on the instance; the mesh legs
    # above skip StaticMesh (recover/CollFix/MatFix own it) and none of them looks at these actors: bind it here (bp_mesh_bind.py)
    try:
        import bp_mesh_bind
        _by = {}
        for _ai, _a in live_of.items():
            _by[ck.ex[_ai]["Name"]] = _a
        _bc = bp_mesh_bind.bind(exports, _by, asset_ok, m)
        m("BP-MESH bound=%d already=%d asset_missing=%d failed=%d (Blueprint StaticMeshActors, wanted=%d)" % (_bc["set"], _bc["already"], _bc["asset_missing"], _bc["failed"], _bc["wanted"]))
    except Exception as ex:
        m("BP-MESH leg failed: %r" % ex)
    m("patched actors=%d props=%s" % (patched, pst))
    top = sorted(noattr.items(), key=lambda kv: -kv[1])[:25]
    m("not script-settable (top): %s" % top)
    if errs:
        m("set errors (sample): %s" % list(errs.items())[:15])

    # ---------------- phase 3: world settings + synthetic clean-up ----------------
    try:
        ws = world.get_world_settings()
        wi = next((i for i in ck.children.get(ck.level_idx, []) if ck.cls_name(i).endswith("WorldSettings")), None)
        if wi is not None:
            WS_SKIP = {"KillZ", "DefaultGameMode", "LevelSummary", "Pauser", "bEnableWorldBoundsChecks",
                       "bEnableNavigationSystem", "NavigationSystemConfig", "bEnableWorldComposition"}
            n0 = pst["set"]
            for k, v in (ck.ex[wi].get("Properties") or {}).items():
                if k in WS_SKIP or is_delegate(v):
                    continue
                if k == "LightmassSettings" and not LIGHTS:
                    continue
                apply(ws, k, v, ws, "WorldSettings")
            m("world settings props set=%d" % (pst["set"] - n0))
    except Exception as ex:
        m("world settings err %r" % ex)

    removed = {}
    def kill(a, why):
        try:
            lab = a.get_actor_label()
            loss_ok.removed(a, 'faithful_restore', why)
            eas.destroy_actor(a)
            removed[why] = removed.get(why, 0) + 1
            return lab
        except Exception:
            return None
    live_set = set(id(a) for a in live_of.values())
    live_names = set(path_of(a) for a in live_of.values())
    # (a) the merged blocking-volume collision mesh STAYS (MAPPORT_FAITHFUL_KEEP_BVMESH=0 removes it as before).
    # The restored BlockingVolume actors do not hold a pawn in the cooked client: dropped onto the top face of a
    # volume (host-b verify59/bv/bvdrop.sh) the pawn falls through in FR-Chill_V2 and FR-Ceres (mesh removed here)
    # and comes to rest on it in FR-Ashes01 (mesh kept, because one volume was missing).  The mesh is what blocks.
    n_bv_cooked = sum(1 for ai in ck.actors if ck.cls_name(ai) == "BlockingVolume" and ck.hulls_of(ai))
    n_bv_live = sum(1 for ai in ck.actors if ck.cls_name(ai) == "BlockingVolume" and ai in live_of
                    and live_of[ai].get_class().get_name() == "BlockingVolume")
    m("blocking volumes cooked(with hulls)=%d live=%d" % (n_bv_cooked, n_bv_live))
    if n_bv_cooked and n_bv_live >= n_bv_cooked and os.environ.get("MAPPORT_FAITHFUL_KEEP_BVMESH", "0") != "1":   # gated: default = old behaviour until proven
        for a in by_label.get("COLLISION_BlockingVolumes", []):
            kill(a, "merged-bv-mesh")
    # (b) rebake path: the unbaked-lighting stand-ins are replaced by the source lights
    if LIGHTS:
        has_atmo_fog = any(ck.cls_name(ai) == "AtmosphericFog" for ai in ck.children.get(ck.level_idx, []))
        for a in list(eas.get_all_level_actors()):
            cn = a.get_class().get_name()
            if path_of(a) in live_names:
                continue
            if cn == "SkyAtmosphere" and has_atmo_fog:
                continue                 # 4.15 AtmosphericFog -> 5.x SkyAtmosphere (port mapping)
            if isinstance(a, (unreal.Light, unreal.SkyLight, unreal.SkyAtmosphere, unreal.ExponentialHeightFog)):
                kill(a, "synthetic-" + cn)
            elif isinstance(a, unreal.PostProcessVolume) and cooked_cls_count.get("PostProcessVolume"):
                kill(a, "synthetic-PostProcessVolume")
    m("removed=%s" % removed)

    # A volume imported as text has its brush but no collision body: the T3D object import leaves volumes out of
    # the brush preparation (EditorObject.cpp: IsChildOf<ABrush>() && !IsChildOf<AVolume>()), BrushBodySetup is
    # saved and cooked as None and the volume does not exist for the client's physics (a BlockingVolume does not
    # block, a UTGameVolume never registers a pawn).  REBUILDVOLUMES = BuildSimpleBrushCollision on every AVolume
    # (measured by rebuild_volumes.py: FR-Chill_V2 0 of 60 sampled volumes with a body -> 60 of 60).
    # Gated (MAPPORT_FAITHFUL_REBUILDVOLUMES=1) until one run of this leg with it is proven by the probe.
    if os.environ.get("MAPPORT_FAITHFUL_REBUILDVOLUMES", "0") == "1":
        try:
            nvol = sum(1 for a in eas.get_all_level_actors() if isinstance(a, unreal.Volume))
            unreal.SystemLibrary.execute_console_command(world, "REBUILDVOLUMES")
            m("volume collision bodies rebuilt (REBUILDVOLUMES) volumes=%d" % nvol)
        except Exception as ex:
            m("REBUILDVOLUMES failed: %r" % ex)

    ok = ue.save_map(world, PKG)
    m("save=%s" % ok)
    # per-actor restoration record for the self-audit census (data-driven: an
    # actor counts as handled because it IS in the map as its true class, not
    # because a registry says some leg should have handled the class)
    try:
        rec = {"restored": {}, "unresolved_classes": unresolved, "lights": LIGHTS}
        for ai, a in live_of.items():
            try:
                if a.get_class().get_name() == ck.cls_name(ai):
                    rec["restored"][ck.ex[ai]["Name"]] = {
                        "class": ck.cls_name(ai),
                        "mode": "spawned" if ck.ex[ai]["Name"] in spawned_names else "patched"}
            except Exception:
                pass
        jf = os.environ.get("MAPPORT_FAITHFUL_JSON",
                            os.path.join(os.path.dirname(SF), PKG.rsplit("/", 1)[-1] + "-faithful.json"))
        json.dump(rec, open(jf, "w"), indent=1)
        m("restoration record: %d actors -> %s" % (len(rec["restored"]), jf))
    except Exception as ex:
        m("record err %r" % ex)
    # guard: the source's actors against the built map.  true class = in the map as its own class; stand_in = in
    # the map as another class (per-class reconstruction); by_rule = classes this leg never restores (NEVER, UT
    # content classes, the level script); missing = no actor in the map.  FAIL when a missing actor had been
    # written into this run's T3D (the import lost it), INFO when the leg could not write it at all.
    try:
        n_true = n_stand = n_rule = 0
        missing, lost_t3d = [], 0
        for ai in ck.actors:
            cn = ck.cls_name(ai)
            a = live_of.get(ai)
            if a is not None:
                try:
                    same = a.get_class().get_name() == cn
                except Exception:
                    same = False
                if same: n_true += 1
                else: n_stand += 1
                continue
            base = cn[:-2] if cn.endswith("_C") else cn
            if cn in NEVER or base in NEVER or str(ck.ex[ai].get("Name")) in RECON_DONE or ck.ex[ai].get("Type") == "LevelScriptActor" or \
               (ck.ex[ai].get("ClassPath") or "").startswith("/UnrealTournament/Content/"):
                n_rule += 1
                continue
            missing.append("%s %s" % (cn, ck.ex[ai]["Name"]))
            if ck.ex[ai]["Name"] in spawned_names:
                lost_t3d += 1
        m("ACTOR-CHECK %s source=%d true_class=%d stand_in=%d by_rule=%d missing=%d lost_in_import=%d%s" % (
            "FAIL" if lost_t3d else ("INFO" if missing else "OK"), len(ck.actors), n_true, n_stand, n_rule,
            len(missing), lost_t3d, (": " + ", ".join(missing[:40])) if missing else ""))
    except Exception as ex:
        m("actor check err %r" % ex)
    m("summary spawned=%d patched=%d props_set=%d props_same=%d unresolved_classes=%d lights=%s" % (
        len(blocks), patched, pst["set"], pst["same"], len(unresolved), LIGHTS))
    m("done")

if unreal is not None:
    main()
