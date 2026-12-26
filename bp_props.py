"""bp_props.py -- pure rules of the Blueprint per-placement settings leg (restore_bp_props.py) and its counted skips.

No engine import: the selection and the verdict are tested without an editor (test_bp_props.py).

What an author changes on a placed Blueprint actor is a delta against the class template: actor properties and the
properties of its components (also components the author added to that one placement, CreationMethod Instance).  A
property the construction script writes is listed in the component's UCSModifiedProperties and is the script's, not
the author's; components the script creates (CreationMethod UserConstructionScript) are built again by it.

Every property that is NOT put back is counted with a reason, so that nothing is lost silently:

  no-live-actor    no live actor for the source actor (the class is not in the tree, or nothing built it)
  no-live-comp     the live actor has no component of that name and it cannot be added
  unreadable       the live object has no property of that name the editor Python can reach
  unconvertible    the cooked value cannot be turned into a value of the live property's type
  asset-not-shipped the value names an asset that is not in the content tree (nothing to point at)
  set-failed       the editor refused the value
  reverted         the value was set and read back as something else (the class's own script or setter puts its value back)

Play relevance decides the verdict line: a skipped property of a lift, door, jump pad, teleporter, mover, volume or hazard
that is not purely cosmetic is BPPROPS-CHECK FAIL (the build check holds the map); everything else is a counted warning.
"""
import re, collections

PLAY_CLASS_RE = re.compile(
    r"Lift|Door|JumpPad|Jump_Pad|Teleport|Mover|Rotate|Conveyor|Kicker|Elevator|Volume|Pain|Hazard|Trap|Button|Switch|Gate|"
    r"Trigger|Rally|Bridge|Platform|Launch|Portal|Spinner|Crusher|Piston", re.I)
# properties (leaf of the name) that only change how it looks or sounds
COSMETIC_PROP_RE = re.compile(
    r"Sound|Audio|Particle|Emitter|Material|Color|Colour|Light|Shadow|Glow|Mobility|LightMap|Text|Label|Decal|Tag|Visib|"
    r"Indicator|Preview|Billboard|Icon|Sprite|Intensity|Opacity|Fog|Reflection|Streaming|InstanceParameters|Layers",
    re.I)
HARD_REASONS = ("no-live-actor", "no-live-comp", "unreadable", "unconvertible", "set-failed", "reverted")

# Components whose placement the class's own scripts write again at every load: setting the author's value is pointless (the next
# load puts the script's back, the second run of the leg would set it again).  Found by running the leg twice (FR-Platforms, FR-Flux_UT4).
#   (class, component name) -> properties; "*" = every property.  A whole class: component "*".
SCRIPT_OWNED = {
    ("BaseJumpPad_C", "SM_Indicator"): ("RelativeLocation", "RelativeRotation", "RelativeScale3D"),   # ConeLength / JumpTarget drive the cone
    ("Generic_Lift_C", "Top Preview"): ("*",),           # the editor preview of the lift's top stop: the lift script places it from Lift Destination
    ("LineUpZone_C", "*"): ("*",),                       # restore_lineups.py owns the line-up camera and spawn poses
}

def script_owned(cls, comp, prop):
    """cls: Blueprint class name (a '/Component' suffix is ignored), comp: component name or '-'"""
    cls = str(cls).split("/")[0]
    for (c, k), props in SCRIPT_OWNED.items():
        if c == cls and k in ("*", comp) and ("*" in props or prop in props):
            return True
    return False

def play_class(cls):
    """cls: Blueprint class name (BP_TeamDoor_C) or native class name"""
    return bool(PLAY_CLASS_RE.search(str(cls or "")))

def play_prop(cls, prop):
    """does a lost value of this property change PLAY (not only looks)?  True for a play class and a property that is not cosmetic"""
    return play_class(cls) and not COSMETIC_PROP_RE.search(str(prop or ""))

def ucs_owned(props):
    """names the construction script wrote on this component (UCSModifiedProperties[].MemberName)"""
    out = set()
    for e in (props or {}).get("UCSModifiedProperties") or []:
        if isinstance(e, dict) and e.get("MemberName"):
            out.add(str(e["MemberName"]))
    return out

def creation(props):
    """'scs' | 'ucs' | 'instance' | 'native' from CreationMethod"""
    cm = str((props or {}).get("CreationMethod") or "")
    if cm.endswith("UserConstructionScript"): return "ucs"
    if cm.endswith("SimpleConstructionScript"): return "scs"
    if cm.endswith("Instance"): return "instance"
    return "native"

BOOKKEEPING = frozenset((
    "AttachParent", "AttachSocketName", "AttachChildren", "bNetAddressable", "CreationMethod", "UCSModifiedProperties",
    "UCSSerializationIndex", "VisibilityId", "StreamingTextureData", "LightGuid", "MapBuildDataId", "BodySetup",
    "CachedMeshBodySetupGuid", "OldPosition", "CachedMaxDrawDistance", "StateId", "LODData", "PrimaryComponentTick",
    "AssetUserData", "CustomProperties", "TheTimeline", "OnComponentBeginOverlap", "OnComponentEndOverlap",
    "OnComponentHit", "OnComponentActivated", "OnComponentDeactivated", "BlueprintCreatedComponents",
    "InstanceComponents", "RootComponent", "UberGraphFrame", "ActorLabel", "StaticMeshImportVersion",
    "bHasCachedStaticLighting", "IrrelevantLights", "SavedMaterials", "BoneSpaceTransforms",
    "CachedBoneSpaceTransforms", "CachedComponentSpaceTransforms", "OwnerActor"))
TRANSFORM = frozenset(("RelativeLocation", "RelativeRotation", "RelativeScale3D"))
# lights belong to the light legs (lights_fix, repair_bp_lights, restore_bp_light_values)
LIGHT_COMP_RE = re.compile(r"(Light|Fog|SkyAtmosphere|ReflectionCapture)Component$")

def is_ref(v):
    return isinstance(v, dict) and "ObjectPath" in v and "ObjectName" in v

def is_level_ref(v):
    return is_ref(v) and ":PersistentLevel" in (v.get("ObjectName") or "")

def is_delegate(v):
    if isinstance(v, dict) and ("InvocationList" in v or "FunctionName" in v):
        return True
    return isinstance(v, list) and bool(v) and isinstance(v[0], dict) and "FunctionName" in v[0]

def author_props(props, is_root=False, same_actor=None):
    """[(name, value)] of a component export's Properties the author set: no bookkeeping, nothing the construction script wrote,
    no delegates, no references to components of the same actor (structural), the root's own transform left out (it is the actor's)"""
    skip = ucs_owned(props)
    out = []
    for k, v in (props or {}).items():
        if k in BOOKKEEPING or k in skip or is_delegate(v):
            continue
        if is_root and k in TRANSFORM:
            continue
        if is_level_ref(v) and same_actor:
            tail = (v.get("ObjectName") or "").split(":PersistentLevel.", 1)[-1].split(".")[0].rstrip("'")
            if tail == same_actor:
                continue
        out.append((k, v))
    return out

def mesh_slot_fill(live, want):
    """OverrideMaterials: the slots that may be set = slots whose live material is empty and whose wanted one is not.
    live, want: lists (None = empty).  A material another leg put there on purpose stays."""
    out = []
    for i, w in enumerate(want or []):
        if w is None:
            continue
        cur = live[i] if i < len(live or []) else None
        if cur is None:
            out.append(i)
    return out

class Tally(object):
    """counted skips: (reason, class, component, property) -> n, with the verdict"""
    def __init__(self):
        self.n = collections.Counter()
        self.done = collections.Counter()
    def skip(self, reason, cls, comp, prop):
        self.n[(reason, str(cls), str(comp or "-"), str(prop))] += 1
    def ok(self, what):
        self.done[what] += 1
    def hard(self):
        """play-relevant, fixable skips -> the holding verdict"""
        return sorted((k, n) for k, n in self.n.items()
                      if k[0] in HARD_REASONS and play_prop(k[1], k[3]))
    def lines(self, limit=60):
        out = []
        for (reason, cls, comp, prop), n in sorted(self.n.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]:
            flag = "PLAY" if play_prop(cls, prop) else "look"
            out.append("BPPROPS-SKIP %s %s %s %s %s x%d" % (flag, reason, cls, comp, prop, n))
        warn_assets = sorted((k, n) for k, n in self.n.items() if k[0] == "asset-not-shipped" and play_prop(k[1], k[3]))
        for (reason, cls, comp, prop), n in warn_assets[:20]:
            out.append("BPPROPS-ASSET-WARN %s %s %s x%d: the source asset is not in the tree" % (cls, comp, prop, n))
        return out
    def verdict(self):
        h = self.hard()
        total = sum(self.n.values())
        if h:
            names = ", ".join("%s %s.%s x%d" % (k[0], k[1], k[3], n) for k, n in h[:8])
            return "BPPROPS-CHECK FAIL %d play-relevant Blueprint setting(s) of the author not carried (%s)" % (sum(n for _, n in h), names)
        return "BPPROPS-CHECK OK skipped=%d (none play-relevant) %s" % (total, dict(self.done))


# A map-local Blueprint of the lift family (Generic_Lift_2way ...) derives from the same native UTLift as the stock Generic_Lift and has
# the same functions and properties; when its own class does not load, the stock class stands in with the author's values
# (Lift Destination, Lift Mesh, Mesh Scale, times, sounds).  A plain Actor must never stand in for it (no lift logic, no body).
TWIN_FAMILIES = ("Generic_Lift",)

def stock_twin(base, stock_names):
    """base: class name without _C; stock_names: the shipped Blueprint names.  The stock family member whose name the base starts with."""
    for fam in TWIN_FAMILIES:
        if base != fam and base.startswith(fam) and fam in stock_names:
            return fam
    return None

LIFT_RE = re.compile(r"Lift(?!ed)|Elevator", re.I)

def lift_class(cls):
    return bool(LIFT_RE.search(str(cls or "")))
