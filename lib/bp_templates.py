"""bp_templates.py -- what a level actor of a map-local Blueprint class consists of (pure python, no engine).

A cooked level stores, for an actor of a Blueprint class, only each component's DELTA against the class: the
mesh, the relative transform, the collision of a component live in the class package (the SimpleConstructionScript
node templates, the class-default-object subobjects for native components, the InheritableComponentHandler
overrides of a parent Blueprint's components).  The class packages of a map are in its mapsrc bundle
(bundle/other/*.json, one dump per package) and in the convert work dir's <Map>-bpdump; with them every
component of such an actor can be resolved to full properties and a world transform without the editor.

  cd = ClassDumps([dir, ...])
  plan = plan_actors(exports, cd, wanted=lambda class_path: bool)
  -> [{"name", "class", "index", "chain": [class paths, map-local first, the first class outside the dumps last],
       "root": comp name, "timeline": bool, "cdo_props": {...},
       "comps": [{"name","index","class","parent": name|None,"props": resolved,"method","mesh": path|None,
                  "world": {"loc","rot","scale"}}]}]
"""
import os, json, glob, re
import xform_chain as xc

def game_path(p):
    p = re.sub(r"\.\d+$", "", p or "")
    for pre in ("UnrealTournament/Content/", "/UnrealTournament/Content/"):
        if p.startswith(pre):
            return "/Game/" + p[len(pre):]
    if p.startswith("Engine/Content/"):
        return "/Engine/" + p[len("Engine/Content/"):]
    return p if p.startswith("/") else "/" + p

def ref_name(ref):
    """inner object name of a reference: Class'pkg:Outer.Name' -> Name"""
    m = re.match(r"^[^']*'(.*)'$", (ref or {}).get("ObjectName") or "")
    s = m.group(1) if m else ((ref or {}).get("ObjectName") or "")
    return re.split(r"[.:]", s)[-1]

def class_path_of_ref(ref):
    """SuperStruct / class reference -> '/Game/x/BP.BP_C' or '/Script/Mod.Class'"""
    if not isinstance(ref, dict):
        return None
    return "%s.%s" % (game_path(ref.get("ObjectPath") or ""), ref_name(ref))

def ucs_node(comp_name):
    """'NODE_AddSplineMeshComponent-1_0' -> 'NODE_AddSplineMeshComponent-1' (the script node that made the component), else None"""
    m = re.match(r"^(NODE_Add[A-Za-z]+Component-\d+)(?:_\d+)?$", comp_name or "")
    return m.group(1) if m else None

def rebuilt_on_load(comp_name, actor_class_path):
    """True when a construction script makes the component again on every load, so that nothing set on it in the level
    survives: the name of a script node (NODE_Add...) on an actor of a Blueprint class.  The same name on a plain
    actor (or any native class) is an ordinary saved component: no script runs there (FR-TheObservatory: 29 walkway
    spline meshes on two plain actors kept a stock material without the spline-mesh flag)."""
    return bool(ucs_node(comp_name)) and not str(actor_class_path or "").startswith("/Script/")

class ClassDump(object):
    def __init__(self, exports):
        self.ex = exports
        self.cls = next((e for e in exports if e.get("Type") == "BlueprintGeneratedClass"), None)
        self.name = self.cls["Name"]
        self.cdo = next((e for e in exports if e.get("Name") == "Default__" + self.name), None)
        self.path = None
        if self.cdo is not None:
            m = re.match(r"^[^']*'(.*)'$", self.cdo.get("Class") or "")
            if m:
                pkg, _, inner = m.group(1).rpartition(".")
                self.path = "%s.%s" % (game_path(pkg), inner)
        self.super = class_path_of_ref(self.cls.get("SuperStruct"))
        n = len(exports)
        self.scs = {}          # variable name -> (template props, parent variable/component name or None)
        nodes = {}
        for i, e in enumerate(exports):
            if e.get("Type") == "SCS_Node":
                nodes[i] = e
        for i, e in nodes.items():
            P = e.get("Properties") or {}
            var = P.get("InternalVariableName")
            ti = xc.ref_index(P.get("ComponentTemplate"), n)
            if not var or ti is None:
                continue
            self.scs[var] = [exports[ti].get("Properties") or {}, P.get("ParentComponentOrVariableName") or None,
                             (exports[ti].get("Type") or "")]
        for i, e in nodes.items():
            P = e.get("Properties") or {}
            for ch in P.get("ChildNodes") or []:
                ci = xc.ref_index(ch, n)
                if ci in nodes:
                    cv = (nodes[ci].get("Properties") or {}).get("InternalVariableName")
                    if cv in self.scs and P.get("InternalVariableName"):
                        self.scs[cv][1] = P["InternalVariableName"]
        self.ucs = {}          # construction-script node template name (NODE_AddSplineMeshComponent-1) -> props: a script's AddComponent node makes one
        for e in exports:      # component per loop pass, named <node>_<pass> in the level; the class keeps the node's defaults (mesh, collision)
            if e.get("Outer") == self.name and isinstance(e.get("Properties"), dict) and str(e.get("Name") or "").startswith("NODE_Add") \
                    and (e.get("Type") or "").endswith("Component"):
                self.ucs[e["Name"]] = e["Properties"]
        self.native = {}       # CDO subobject name -> props (native components the Blueprint's defaults edit)
        for e in exports:
            if e.get("Outer") == "Default__" + self.name and isinstance(e.get("Properties"), dict):
                self.native[e["Name"]] = e["Properties"]
        self.ich = {}          # parent Blueprint's variable name -> override template props
        for e in exports:
            if e.get("Type") == "InheritableComponentHandler":
                for r in (e.get("Properties") or {}).get("Records") or []:
                    key = r.get("ComponentKey") or {}
                    var = key.get("SCSVariableName")
                    if isinstance(var, dict):
                        var = var.get("Name") or var.get("name")
                    ti = xc.ref_index(r.get("ComponentTemplate"), n)
                    if var and ti is not None:
                        self.ich[str(var)] = exports[ti].get("Properties") or {}
        self.timelines = bool((self.cls.get("Properties") or {}).get("Timelines"))
        self.cdo_props = dict((self.cdo or {}).get("Properties") or {})


OBJECTIVE_NATIVE = re.compile(r"/Script/[A-Za-z]+\.UT(?:Blitz)?(?:CTF)?(?:DeliveryPoint|FlagSpawner|FlagBase|Flag[A-Za-z]*Base|Base)$|/Script/[A-Za-z]+\.UT\w*(?:DeliveryPoint|FlagSpawner|FlagBase)$")


def is_objective_native(path):
    """native class of a Blitz / CTF objective (delivery point, flag spawner, flag base): a map-local child of it is never built as that class blindly"""
    return bool(path) and bool(OBJECTIVE_NATIVE.match(path))


def objective_icon_why(cd):
    """'' when the Blueprint child keeps the objective working, else why it is only an icon: its capsule is switched to no collision AND overlap events are off
    (a delivery point or flag base is touched through that capsule, so it can never register a touch)"""
    caps = [p for n, p in (cd.native or {}).items() if "Capsule" in n] + [p for n, p in cd.scs.items() if False]
    for pr in caps:
        prof = ((pr.get("BodyInstance") or {}).get("CollisionProfileName") or "")
        if prof == "NoCollision" and pr.get("bGenerateOverlapEvents") is False:
            return "capsule collision NoCollision and overlap events off"
    for n, v in cd.scs.items():
        pr = v[0]
        if "Capsule" in (v[2] or ""):
            if ((pr.get("BodyInstance") or {}).get("CollisionProfileName") or "") == "NoCollision" and pr.get("bGenerateOverlapEvents") is False:
                return "capsule collision NoCollision and overlap events off"
    return ""


class ClassDumps(object):
    def __init__(self, dirs):
        self.by_path, self.by_name = {}, {}
        for d in dirs:
            for fp in sorted(glob.glob(os.path.join(d, "*.json"))):
                try:
                    ex = json.load(open(fp, encoding="utf-8"))
                except Exception:
                    continue
                if not isinstance(ex, list) or not any(isinstance(e, dict) and e.get("Type") == "BlueprintGeneratedClass" for e in ex):
                    continue
                try:
                    cd = ClassDump(ex)
                except Exception:
                    continue
                if cd.path and cd.path not in self.by_path:
                    self.by_path[cd.path] = cd
                    self.by_name.setdefault(cd.name, cd)

    def get(self, class_path):
        return self.by_path.get(class_path)

    def chain(self, class_path):
        """[class_path, super, ...] through the dumps; the last entry is the first class that is not in them"""
        out, seen = [class_path], {class_path}
        cd = self.get(class_path)
        while cd is not None and cd.super and cd.super not in seen:
            out.append(cd.super); seen.add(cd.super)
            cd = self.get(cd.super)
        return out

    def declared(self, class_path, comp_name):
        """a dumped class of the chain declares the component (SCS node or native CDO subobject)"""
        for cp in self.chain(class_path):
            cd = self.get(cp)
            if cd is not None and (comp_name in cd.scs or comp_name in cd.native):
                return True
        return False

    def overridden(self, class_path, comp_name):
        """a dumped class of the chain carries an InheritableComponentHandler record for the component"""
        return any(self.get(cp) is not None and comp_name in self.get(cp).ich for cp in self.chain(class_path))

    def template(self, class_path, comp_name):
        """(props, scs parent name, known) of a component: base class first, overrides on top.  A component the construction script made
        (NODE_AddSplineMeshComponent-1_0, pass 0 of node -1) takes the node's template (NODE_AddSplineMeshComponent-1) as its class default."""
        props, parent, known = {}, None, False
        node = ucs_node(comp_name)
        for cp in reversed(self.chain(class_path)):
            cd = self.get(cp)
            if cd is None:
                continue
            if node and node in cd.ucs:
                props.update(cd.ucs[node]); known = True
            for src in (cd.native.get(comp_name), (cd.scs.get(comp_name) or [None])[0], cd.ich.get(comp_name)):
                if src is not None:
                    props.update(src); known = True
            if comp_name in cd.scs and cd.scs[comp_name][1]:
                parent = cd.scs[comp_name][1]
        return props, parent, known

def level_actor_classes(exports):
    """actor name -> ClassPath of every level actor of a dump"""
    out = {}
    for a in exports:
        if a.get("ClassPath") and a.get("Name") and a.get("Outer") in ("PersistentLevel", None):
            out.setdefault(a["Name"], str(a["ClassPath"]))
    return out

def blueprint_owned(actor_classes, actor_name):
    """True when the actor is not of a native class (a Blueprint, stock or map-local): its components' relative
    transforms are relative to ITS root and its class template, so a light made from one needs the attach chain"""
    return not actor_classes.get(actor_name, "/Script/").startswith("/Script/")

MESH_KEYS = ("StaticMesh", "SkeletalMesh")

def asset_of(ref):
    if not isinstance(ref, dict) or ":PersistentLevel" in (ref.get("ObjectName") or ""):
        return None
    p = game_path(ref.get("ObjectPath") or "")
    return p or None

def plan_actors(exports, cd, wanted):
    kids = {}
    for i, e in enumerate(exports):
        kids.setdefault(e.get("OuterIdx", -1), []).append(i)
    lvl = next((i for i, e in enumerate(exports) if e.get("Type") == "Level" and e.get("Name") == "PersistentLevel"), None)
    out = []
    for ai in kids.get(lvl, []):
        e = exports[ai]
        cp = e.get("ClassPath") or ""
        if not cp or not isinstance(e.get("Properties"), dict) or not wanted(cp):
            continue
        comps = [i for i in kids.get(ai, []) if (exports[i].get("ClassPath") or exports[i].get("Type") or "").endswith("Component")]
        resolved = {}
        def props_of(i, _cp=cp, _ai=ai, _res=resolved):
            if i in _res:
                return _res[i]
            ex = exports[i]
            if ex.get("OuterIdx") != _ai:
                _res[i] = ex.get("Properties") or {}
                return _res[i]
            t, _par, _known = cd.template(_cp, ex.get("Name"))
            p = dict(t); p.pop("AttachParent", None)
            p.update(ex.get("Properties") or {})
            _res[i] = p
            return p
        root_i = xc.ref_index(e["Properties"].get("RootComponent"), len(exports))
        chain = cd.chain(cp)
        rec = {"name": e["Name"], "class": cp, "index": ai, "chain": chain,
               "root": exports[root_i]["Name"] if root_i is not None else None,
               "timeline": any((cd.get(c) is not None and cd.get(c).timelines) for c in chain),
               "cdo_props": {}, "actor_props": dict(e["Properties"]), "comps": []}
        for c in reversed(chain):
            if cd.get(c) is not None:
                rec["cdo_props"].update(cd.get(c).cdo_props)
        for ci in comps:
            c = exports[ci]
            p = props_of(ci)
            _t, scs_parent, known = cd.template(cp, c.get("Name"))
            pi = xc.ref_index(p.get("AttachParent"), len(exports))
            parent = exports[pi]["Name"] if (pi is not None and exports[pi].get("OuterIdx") == ai) else None
            if parent is None and ci != root_i:
                parent = scs_parent
            loc, rot, sc = xc.world_of(exports, ci, props_of)
            mesh = next((asset_of(p.get(k)) for k in MESH_KEYS if asset_of(p.get(k))), None)
            rec["comps"].append({
                "name": c.get("Name"), "index": ci, "class": c.get("ClassPath") or ("/Script/Engine." + (c.get("Type") or "")),
                "parent": parent, "props": p, "template_known": known,
                "method": str((c.get("Properties") or {}).get("CreationMethod", "Native")).split("::")[-1],
                "mesh": mesh, "world": {"loc": loc, "rot": rot, "scale": sc},
                # declared by an ancestor that is NOT in the dumps (a stock Blueprint or a native class): its own relative
                # transform / properties are in no dump, so "world" is the attach parent's origin plus the instance's numbers
                # only.  The stock class supplies the component (a stock twin's Light, a pad mesh override ...)
                "stock_inherited": not cd.declared(cp, c.get("Name"))})
        out.append(rec)
    return out

# --------------------------------------------------------------------------
# T3D text of one planned actor, as an actor of a class that exists in the tree
# --------------------------------------------------------------------------
STRUCT_NOISE = {"IsNormalized", "Size", "SizeSquared", "Hex"}
ACTOR_SKIP = {"RootComponent", "Brush", "BrushComponent", "SavedSelections", "bInManipulation", "Owner", "Instigator",
              "Children", "ParentComponent", "AttachmentReplication", "BlueprintCreatedComponents", "InstanceComponents",
              "Tags_DEPRECATED", "LevelBuildDataId", "NavData", "UberGraphFrame", "bActorSeamlessTraveled"}
COMP_SKIP = {"AttachParent", "AttachSocketName", "AttachChildren", "bNetAddressable", "CreationMethod", "UCSModifiedProperties",
             "UCSSerializationIndex", "VisibilityId", "StreamingTextureData", "LightGuid", "MapBuildDataId", "BodySetup",
             "CachedMaxDrawDistance", "CachedMeshBodySetupGuid", "StateId", "LODData", "IrrelevantLights", "bHasCachedStaticLighting", "OwnerActor",
             "PrimaryComponentTick", "AssetUserData", "SavedMaterials", "EmitterMaterials", "bWasActive",
             "PerInstanceSMData", "SortedInstances", "InstanceReorderTable", "ClusterTreePtr", "BuiltInstanceBounds",
             "UnbuiltInstanceBounds", "UnbuiltInstanceBoundsList", "InstancingRandomSeed"}
# components this leg never ADDS to a stand-in: lights belong to the lights legs (they already build a stand-in light
# per source light component), the rest is editor-only or driven by the lost graph
NO_ADD = ("LightComponent", "TimelineComponent", "MovementComponent", "ArrowComponent", "BillboardComponent",
          "RadialForceComponent", "ChildActorComponent")
NO_PROPS = ("LightComponent", "TimelineComponent")
# point and spot lights of a Blueprint are added to the stand-in (the lights leg cannot: it knows a light only by its
# actor's name and takes the component's RELATIVE location for a world one; lights_fix.py skips such actors)
LIGHT_ADD = ("PointLightComponent", "SpotLightComponent")
LIGHT_KEYS = ("Intensity", "LightColor", "AttenuationRadius", "SourceRadius", "SourceLength", "InnerConeAngle", "OuterConeAngle",
              "bUseInverseSquaredFalloff", "LightFalloffExponent", "bUseTemperature", "Temperature", "MaxDrawDistance",
              "MaxDistanceFadeRange", "RelativeLocation", "RelativeRotation", "RelativeScale3D")
LIGHT_FORCE = ("CastShadows=False", "Mobility=EComponentMobility::Movable", "IntensityUnits=ELightUnits::Unitless")
# the sky of a map is a Blueprint actor in some maps (CTF-Face2: Rotating_Skybox, a star sphere, planes with unlit materials,
# a RotatingMovementComponent).  Its components are render-only decor of enormous size: they are added Movable (no lightmap, no
# Lightmass scene bounds stretched to 650000 uu, nothing for the bake to fail on) and its RotatingMovementComponent is added
# with the author's rotation (the one movement component this leg adds; the others are driven by the lost graph).
SKY_STRONG = {"sky", "skybox", "skydome", "skysphere", "nebula", "starfield", "starsphere", "galaxy", "cosmos"}
SKY_WEAK = {"star", "stars", "space"}                  # 'Star1' / 'SpaceShip': a sky only together with a backdrop-sized mesh
SKY_SHAPE = {"sphere", "dome", "hemisphere", "semisphere", "cube", "cubemap"}   # a backdrop-sized mesh of one of these shapes is a sky dome
SKY_NOTSKY = {"impact", "shock", "ship", "spaceship", "marine", "suit", "port", "station", "pickup", "scraper", "scrapers", "line", "lines", "light", "lights", "diver", "diving", "zone", "info"}
SKY_WORDS = SKY_STRONG | SKY_WEAK
SKY_BIG = 20000.0                       # a mesh component this large (scale, uu) is a sky or a backdrop, not a prop
SKY_MOVE_ADD = ("RotatingMovementComponent",)
SKY_MOVE_KEYS = ("RotationRate", "PivotTranslation", "bRotationInLocalSpace")
SKY_COMP_FORCE = ("Mobility=EComponentMobility::Movable",)
SKY_MESH_FORCE = ("bAffectDynamicIndirectLighting=False", "bAffectDistanceFieldLighting=False")

SKY_NOT = ("SkyLight", "SkyAtmosphere", "AtmosphericFog", "ExponentialHeightFog", "PostProcessVolume", "SkyLightComponent")

def sky_tokens(name):
    """lower-case words of a CamelCase / snake_case / digit-separated name: 'Rotating_Skybox_Face2' -> rotating skybox face 2"""
    n = (name or "").rsplit("/", 1)[-1].split(".")[0]          # the asset's own name: not the folders it lies in (Environments/Space/...)
    n = re.sub(r"([a-z])([A-Z])", r"\1_\2", n)
    n = re.sub(r"([A-Za-z])(\d)", r"\1_\2", n)
    return [t for t in re.split(r"[^A-Za-z0-9]+", n.lower()) if t]

def sky_judge(names, big=False):
    """The one rule for 'this actor is part of a sky' (restore_bp_actors guard, the sweep, the stock-map run): a strong sky word in any of the
    names (actor, class, component, mesh, material), or a weak word (star, space) / a sphere-dome shape word with a backdrop-sized mesh
    (`big`); never when a word says it is an effect or an object (impact, ship, pickup ...).  Sheets and planes that are merely big are not a sky."""
    toks = [t for n in names for t in sky_tokens(n)]
    if any(t in SKY_NOTSKY for t in toks):
        return False
    if any(t in SKY_STRONG for t in toks):
        return True
    return bool(big and any(t in SKY_WEAK or t in SKY_SHAPE for t in toks))

def sky_named(*names):
    return sky_judge(names)

def _mat_leaves(p):
    return [(asset_of(m) or "") for m in (p.get("OverrideMaterials") or []) if isinstance(m, dict) and asset_of(m)]

def is_sky_plan(a):
    """a planned Blueprint actor that makes (part of) the sky: its class, a component's name, mesh or material says so,
    or one of its mesh components is far bigger than a prop"""
    names = [a.get("class") or "", a.get("name") or ""]
    big = False
    for c in a["comps"]:
        names.append(c["name"])
        if c.get("mesh"): names.append(c["mesh"])
        names += _mat_leaves(c.get("props") or {})
        if "MeshComponent" in c["class"] and max(abs(x) for x in (c["world"]["scale"] or (1, 1, 1))) >= SKY_BIG:
            big = True
    return sky_judge(names, big)

def sky_count(sk, comps, has_mover):
    """(n, m, ok) of a sky source `sk` (sky_sources) against what the level has: comps = [(mesh asset name, movable)] of the live
    actor's static mesh components (None for an actor that is not in the level).  A mesh counts when the source has one of that
    name left; a Blueprint's mesh must be Movable; the source's RotatingMovementComponent counts once."""
    want = list(sk["meshes"])
    m = len(want) + (1 if sk.get("movers") else 0)
    if comps is None:
        return 0, max(m, 1), False
    n = 0
    for nm, movable in comps:
        if nm in want and (movable or not sk["bp"]):
            want.remove(nm); n += 1
    if sk.get("movers") and has_mover:
        n += 1
    if not m:
        return 1, 1, True
    return n, m, n >= m

def sky_material_packages(exports, cd):
    """package paths of every material a sky actor's mesh components name (override materials of its components), Blueprint or not"""
    names = set(x["actor"] for x in sky_sources(exports, cd))
    lvl = next((i for i, e in enumerate(exports) if e.get("Type") == "Level" and e.get("Name") == "PersistentLevel"), None)
    out = set()
    for ai, e in enumerate(exports):
        if e.get("OuterIdx") != lvl or e.get("Name") not in names:
            continue
        for ci, c in enumerate(exports):
            if c.get("OuterIdx") == ai:
                for mref in ((c.get("Properties") or {}).get("OverrideMaterials") or []):
                    pth = asset_of(mref)
                    if pth: out.add(pth.split(".")[0])
    for a in plan_actors(exports, cd, lambda cp: cd.get(cp) is not None):
        if a["name"] in names:
            for c in a["comps"]:
                for mref in (c.get("props") or {}).get("OverrideMaterials") or []:
                    pth = asset_of(mref)
                    if pth: out.add(pth.split(".")[0])
    return out

def _mat_pkgs(refs):
    out = []
    for mref in refs or []:
        pth = asset_of(mref)
        if pth: out.append(pth.split(".")[0])
    return out

def sky_sources(exports, cd):
    """Every actor of the SOURCE level that is part of its sky, Blueprint or not.  [{actor, class, bp, meshes: [mesh leaf per component]}].
    A Blueprint actor is judged by is_sky_plan (components from the class dump), any other actor by its name, its class name,
    its meshes' names or a huge mesh scale."""
    out, done = [], set()
    for a in plan_actors(exports, cd, lambda cp: cd.get(cp) is not None):
        if is_sky_plan(a):
            out.append({"actor": a["name"], "class": a["class"], "bp": True,
                        "meshes": sorted(c["mesh"].rsplit("/", 1)[-1].split(".")[0] for c in a["comps"] if c.get("mesh") and c["method"] != "UserConstructionScript"),
                        "movers": sum(1 for c in a["comps"] if leaf(c["class"]) in SKY_MOVE_ADD),
                        "mats": sorted(set(p for c in a["comps"] for p in _mat_pkgs((c.get("props") or {}).get("OverrideMaterials"))))})
            done.add(a["name"])
    lvl = next((i for i, e in enumerate(exports) if e.get("Type") == "Level" and e.get("Name") == "PersistentLevel"), None)
    kids = {}
    for i, e in enumerate(exports):
        kids.setdefault(e.get("OuterIdx", -1), []).append(i)
    for ai in kids.get(lvl, []):
        e = exports[ai]
        cp = e.get("ClassPath") or ""
        if not cp or e.get("Name") in done or not isinstance(e.get("Properties"), dict) or "Volume" in leaf(cp) or leaf(cp) in SKY_NOT:
            continue
        ms, big, mats = [], False, set()
        for ci in kids.get(ai, []):
            c = exports[ci]
            if not (c.get("ClassPath") or c.get("Type") or "").endswith("StaticMeshComponent"):
                continue
            pr = c.get("Properties") or {}
            mp = asset_of(pr.get("StaticMesh"))
            if mp: ms.append(mp.rsplit("/", 1)[-1].split(".")[0])
            mats.update(_mat_pkgs(pr.get("OverrideMaterials")))
            sc = pr.get("RelativeScale3D") or {}
            if isinstance(sc, dict) and max([abs(float(sc.get(k, 1) or 1)) for k in ("X", "Y", "Z")] or [1]) >= SKY_BIG:
                big = True
        if sky_judge([e.get("Name"), cp] + ms, big and bool(ms)) and (ms or not cp.startswith("/Script/")):    # a native actor needs a mesh (a Note is a marker)
            out.append({"actor": e["Name"], "class": cp, "bp": False, "meshes": sorted(ms), "movers": 0, "mats": sorted(mats)})
    return out

def issubclass_scene(cl):
    return cl.endswith(("SceneComponent", "MeshComponent", "StaticMeshComponent", "ArrowComponent", "BillboardComponent"))

class Unwritable(Exception):
    pass

def _is_ref(v):
    return isinstance(v, dict) and "ObjectPath" in v and "ObjectName" in v

def _is_delegate(v):
    if isinstance(v, dict) and ("InvocationList" in v or "FunctionName" in v):
        return True
    return isinstance(v, list) and bool(v) and isinstance(v[0], dict) and "FunctionName" in v[0]

def _quote(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "") + '"'

def ref_asset_path(v):
    """full object path of an ASSET reference; None for references into a level or into a class package's own
    subobjects (Default__X:Component, X_C:Template)"""
    on = v.get("ObjectName") or ""
    m = re.match(r"^([^']*)'(.*)'$", on)
    cls, inner = (m.group(1), m.group(2)) if m else ("Object", on)
    if ":" in inner:
        return None, cls
    pkg = game_path(v.get("ObjectPath") or "")
    if not pkg or not inner:
        return None, cls
    return "%s.%s" % (pkg, inner.split(".")[-1]), cls

def ue_text(v, asset_ok=None):
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return "%.6f" % v if v == v and abs(v) != float("inf") else "0.0"
    if v is None:
        return "None"
    if isinstance(v, str):
        return v if re.match(r"^[A-Za-z_][A-Za-z0-9_]*::[A-Za-z_][A-Za-z0-9_]*$", v) else _quote(v)
    if isinstance(v, list):
        return "(" + ",".join(ue_text(x, asset_ok) for x in v) + ")"
    if isinstance(v, dict):
        if _is_delegate(v):
            raise Unwritable("delegate")
        if _is_ref(v):
            p, cls = ref_asset_path(v)
            if p is None:
                raise Unwritable("subobject or level reference")
            if asset_ok is not None and not asset_ok(p):
                raise Unwritable("missing asset " + p)
            return "%s'%s'" % (cls or "Object", _quote(p))
        if "AssetPathName" in v:
            ap = v.get("AssetPathName") or ""
            return _quote(ap) if ap and ap != "None" else '""'
        if "SourceString" in v or "CultureInvariantString" in v or "LocalizedString" in v:
            return "INVTEXT(%s)" % _quote(v.get("SourceString", v.get("CultureInvariantString", v.get("LocalizedString", ""))))
        items = []
        for k, x in v.items():
            if k in STRUCT_NOISE or (k == "Vector" and {"X", "Y", "Z", "W"} <= set(v.keys())):
                continue
            try:
                items.append("%s=%s" % (k, ue_text(x, asset_ok)))
            except Unwritable:
                continue
        return "(" + ",".join(items) + ")"
    raise Unwritable("type %s" % type(v).__name__)

def safe_name(n):
    return re.sub(r"[^A-Za-z0-9_]", "_", n)

def stock_door_copy(base, stock):
    """True when a map-local class is a same-named copy of a stock door Blueprint (a map's own BP_GenericProximityDoor): the stock one opens, a plain
    Actor stands shut for good (CTF-AreaN23 and the other maps that copied the door into their own folder)"""
    return base == stock and "Door" in stock and stock.startswith("BP_")

def leaf(class_path):
    return (class_path or "").rsplit(".", 1)[-1]

def script_less(subst_class):
    """True when nothing runs the Blueprint's construction script for an actor built as `subst_class`: a plain Actor or a native class.  A stock
    Blueprint (/Game/...) twin or ancestor runs its own script on spawn and makes its own components, so the components the map-local script
    made are not added again."""
    return not str(subst_class or "").startswith("/Game/")

def ucs_wanted(c):
    """a component the map-local class's construction script made, of a kind the writer adds (geometry, text, particles, audio, decals)"""
    cl = leaf(c["class"])
    return c["method"] == "UserConstructionScript" and cl not in LIGHT_ADD and not any(h in cl for h in NO_ADD) and not any(h in cl for h in NO_PROPS)

def ucs_expected(a, subst_class):
    """names of the script-made components an actor built as `subst_class` must carry (none for a stock twin: its script makes them)"""
    return [c["name"] for c in a["comps"] if script_less(subst_class) and ucs_wanted(c)]

def ucs_missing(a, built_as, live_names):
    """script-made components (see ucs_expected) that the built actor does not carry: BP-ACTOR-CHECK counts them, so a class whose instances
    have geometry made by the script can never be 'ok' with 0 of it"""
    have = set(live_names)
    return [n for n in ucs_expected(a, built_as) if safe_name(n) not in have]

def actor_t3d(a, subst_class, live_names, live_root, asset_ok=None, with_actor_props=True, stats=None):
    """T3D text for planned actor `a` as an actor of class `subst_class` (a class path that loads).
    live_names: component names a fresh actor of that class has; live_root: its root component's name (None
    for a class without one, e.g. plain Actor).  A component the class has gets the resolved properties
    (class template + instance delta); a component it lacks is added as an instance component, attached as in
    the source.  Returns (text, expected) where expected = names of the mesh components written with a mesh."""
    stats = stats if stats is not None else {}
    L = ["      Begin Actor Class=%s Name=%s" % (subst_class, safe_name(a["name"]))]
    rename = {}
    if a.get("root") and a["root"] not in live_names and live_root:
        rename[a["root"]] = live_root                  # the source root's transform goes onto the class's own root
    def out_name(n):
        return rename.get(n, n if n in live_names else safe_name(n))
    decl, blocks, expected, added = [], [], [], []
    comp_by_name = dict((c["name"], c) for c in a["comps"])
    sky = is_sky_plan(a)
    no_script = script_less(subst_class)
    def payload(c):
        cl = leaf(c["class"])
        if c["method"] == "UserConstructionScript":
            return no_script and ucs_wanted(c)           # nobody runs the class's script: the components it made are added from the instance data
        return cl in LIGHT_ADD or (sky and cl in SKY_MOVE_ADD) or not any(h in cl for h in NO_ADD)
    # the source root and every attach ancestor of a component that is added are added too, whatever their class
    # (FR-City WallClock_C: the root is an ArrowComponent; without it the three hands sat at the world origin)
    needed = set()
    if a.get("root"):
        needed.add(a["root"])
    for c in a["comps"]:
        if payload(c):
            par, hops = c.get("parent"), 0
            while par is not None and par in comp_by_name and hops < 64:
                needed.add(par); par = comp_by_name[par].get("parent"); hops += 1
    def addable(c):
        return payload(c) or (c["method"] != "UserConstructionScript" and c["name"] in needed) or (c["method"] == "UserConstructionScript" and no_script and c["name"] in needed)
    for c in a["comps"]:
        cl = leaf(c["class"])
        name = out_name(c["name"])
        exists = name in live_names
        if c["method"] == "UserConstructionScript" and not (no_script and (ucs_wanted(c) or c["name"] in needed)):
            continue                                   # the construction script of the class in use makes its own
        if not exists and not addable(c):
            stats["comp_not_added:" + cl] = stats.get("comp_not_added:" + cl, 0) + 1
            continue
        lines = []
        if not exists:
            decl.append("         Begin Object Class=%s Name=\"%s\"\n         End Object" % (c["class"], name))
            added.append((name, cl))
            lines.append("            CreationMethod=Instance")
            par = c.get("parent")
            while par is not None and out_name(par) not in live_names and not (par in comp_by_name and addable(comp_by_name[par])):
                par = comp_by_name[par].get("parent") if par in comp_by_name else None     # parent was not added: next one up
            if par is not None and c["name"] != a.get("root"):
                lines.append("            AttachParent=%s" % out_name(par))
            elif c["name"] != a.get("root") and live_root:
                lines.append("            AttachParent=%s" % live_root)
        if cl in LIGHT_ADD and not exists:
            for k in LIGHT_KEYS:
                if k in c["props"]:
                    try: lines.append("            %s=%s" % (k, ue_text(c["props"][k], asset_ok)))
                    except Unwritable: pass
            lines += ["            " + f for f in LIGHT_FORCE]
            stats["light_added"] = stats.get("light_added", 0) + 1
        elif cl in LIGHT_ADD:
            # a light the stand-in class already has (a stock twin's DynamicLight): its brightness belongs to the lost graph,
            # but where the source put it does not
            for k in ("RelativeLocation", "RelativeRotation", "RelativeScale3D"):
                if k in c["props"]:
                    try: lines.append("            %s=%s" % (k, ue_text(c["props"][k], asset_ok)))
                    except Unwritable: pass
        elif sky and cl in SKY_MOVE_ADD:
            for k in SKY_MOVE_KEYS:
                if k in c["props"]:
                    try: lines.append("            %s=%s" % (k, ue_text(c["props"][k], asset_ok)))
                    except Unwritable: pass
            stats["sky_move_added"] = stats.get("sky_move_added", 0) + 1
        elif not any(h in cl for h in NO_PROPS):
            for k, v in c["props"].items():
                if k in COMP_SKIP or _is_delegate(v):
                    continue
                try:
                    lines.append("            %s=%s" % (k, ue_text(v, asset_ok)))
                    if k == "SkeletalMesh":
                        lines.append("            SkeletalMeshAsset=%s" % ue_text(v, asset_ok))
                except Unwritable as ex:
                    stats["dropped:" + k] = stats.get("dropped:" + k, 0) + 1
                    if k in MESH_KEYS:
                        stats.setdefault("mesh_missing", []).append("%s.%s %s" % (a["name"], c["name"], c.get("mesh")))
                    if str(ex).startswith("missing asset"):
                        # every property whose asset is not in the tree, per actor (the visible ones are what the leg reports)
                        a.setdefault("dropped", []).append((c["name"], cl, k, str(ex)[len("missing asset "):]))
        if sky and not exists and cl not in SKY_MOVE_ADD and issubclass_scene(cl):
            lines = [l for l in lines if not l.lstrip().startswith(("Mobility=", "bAffectDynamicIndirectLighting=", "bAffectDistanceFieldLighting="))]
            lines += ["            " + f for f in SKY_COMP_FORCE]
            if "MeshComponent" in cl:
                lines += ["            " + f for f in SKY_MESH_FORCE]
            stats["sky_comp_movable"] = stats.get("sky_comp_movable", 0) + 1
        if c.get("mesh") and any(l.lstrip().startswith(("StaticMesh=", "SkeletalMesh=")) for l in lines):
            expected.append(name)
        if lines:
            blocks.append("         Begin Object Name=\"%s\"\n%s\n         End Object" % (name, "\n".join(lines)))
    L += decl + blocks
    if not live_root and a.get("root") and any(n == out_name(a["root"]) for n, _ in added):
        L.append("         RootComponent=%s" % out_name(a["root"]))
    if with_actor_props:
        props = dict(a.get("cdo_props") or {})
        props.update(a.get("actor_props") or {})
        for k, v in props.items():
            if k in ACTOR_SKIP or _is_delegate(v):
                continue
            try:
                L.append("         %s=%s" % (k, ue_text(v, asset_ok)))
            except Unwritable:
                stats["dropped_actor_props"] = stats.get("dropped_actor_props", 0) + 1
    for i, (n, cl) in enumerate(added):
        L.append("         InstanceComponents(%d)=%s" % (i, n))
    L.append("         ActorLabel=%s" % _quote(a["name"]))
    L.append("      End Actor")
    return "\n".join(L), expected


if __name__ == "__main__":
    import sys, collections
    # bp_templates.py <actors.json> <class dump dir>[,<dir>...] [faithful.json]: plan summary of the actors whose
    # class the restore could not load (or, without a record, whose class is in the dumps)
    ex = json.load(open(sys.argv[1], encoding="utf-8"))
    cd = ClassDumps(sys.argv[2].split(","))
    unres = None
    if len(sys.argv) > 3 and os.path.exists(sys.argv[3]):
        unres = set(k.split(" ")[0] for k in (json.load(open(sys.argv[3])).get("unresolved_classes") or {}))
    plan = plan_actors(ex, cd, (lambda c: c in unres) if unres is not None else (lambda c: cd.get(c) is not None))
    by = collections.OrderedDict()
    for a in plan:
        s = by.setdefault(a["class"], {"n": 0, "mesh": 0, "nomesh": 0, "unk": 0, "chain": a["chain"], "tl": a["timeline"], "first": a})
        s["n"] += 1
        for c in a["comps"]:
            if "MeshComponent" in c["class"]:
                s["mesh" if c["mesh"] else "nomesh"] += 1
                s["unk"] += 0 if c["template_known"] else 1
    for k, s in by.items():
        print("%s x%d mesh_comps=%d unresolved_mesh=%d template_unknown=%d timeline=%s chain=%s" % (
            k, s["n"], s["mesh"], s["nomesh"], s["unk"], s["tl"], " > ".join(s["chain"][1:])))
        a = s["first"]
        for c in a["comps"][:6]:
            if c["mesh"]:
                print("    %s.%s mesh=%s world=(%.1f %.1f %.1f) parent=%s" % ((a["name"], c["name"], c["mesh"].rsplit("/", 1)[-1]) + tuple(c["world"]["loc"]) + (c["parent"],)))
