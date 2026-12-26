"""Blitz rally-point -> team-door link leg.

ROOT CAUSE: the CUE4Parse dump stores each BP_RallyPoint's controlled team doors
as an ARRAY of level-actor object references in the `ControlledActors` property
(e.g. BP_RallyPoint_60.ControlledActors = [BP_TeamDoor4, BP_TeamDoor3_2814, ...]).
When a flag carrier powers up that rally point, the rally opens/unlocks every
door in ControlledActors.  import_gameplay.convert_val() RAISES on both arrays
and on ':PersistentLevel.' level refs, so this property was silently DROPPED ->
the middle rally point no longer knew which doors to open -> "the middle rally
point right by the door didn't open the door".

FIX (generic for the batch): re-scan the dump for every PersistentLevel UObject
that has an actor-reference ARRAY property whose elements are level actors, map
both the owner and each referenced actor to their reconstructed RESTORED_<name>
actor, and set the property to the resolved actor list.

env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS
"""
import unreal, os, json, re
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
PKG = os.environ.get("MAPPORT_OUTPKG", "/Game/RecoveredMaps/FR-Morbias")
JSON_IN = os.environ["MAPPORT_JSON"]
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/blitz_doors_status.txt")
# property names known to hold level actor-ref arrays on UT flag-run BPs
REF_ARRAY_PROPS = [p for p in os.environ.get("MAPPORT_REF_ARRAY_PROPS", "ControlledActors").split(",") if p]
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("BLITZDOORS: " + str(s))

exports = json.load(open(JSON_IN, encoding="utf-8"))
world = ue.load_map(PKG)
eas = ue.actors()

# reconstructed actors are labelled RESTORED_<dumpName>
by_label = {a.get_actor_label(): a for a in eas.get_all_level_actors()}
def find_actor(dump_name):
    return by_label.get("RESTORED_" + dump_name) or by_label.get(dump_name)

def ref_name(objname):
    # "BP_TeamDoor_C'FR-Morbias:PersistentLevel.BP_TeamDoor4'" -> BP_TeamDoor4
    mm = re.search(r":PersistentLevel\.([^.']+)'", objname or "")
    return mm.group(1) if mm else None

total_set = 0
for e in exports:
    if e.get("Type") != "UObject" or e.get("Outer") != "PersistentLevel":
        continue
    owner = find_actor(e.get("Name", ""))
    if owner is None:
        continue
    props = e.get("Properties", {}) or {}
    for prop in REF_ARRAY_PROPS:
        val = props.get(prop)
        if not isinstance(val, list):
            continue
        resolved = []
        missing = []
        for el in val:
            rn = ref_name(el.get("ObjectName", "")) if isinstance(el, dict) else None
            if not rn:
                continue
            act = find_actor(rn)
            if act is not None:
                resolved.append(act)
            else:
                missing.append(rn)
        if not resolved:
            continue
        ok = False
        for pn in (prop, ):
            try:
                owner.set_editor_property(pn, resolved)
                ok = True
                break
            except Exception as ex:
                m("  set %s on %s failed: %r" % (pn, owner.get_actor_label(), ex))
        if ok:
            total_set += 1
            m("SET %s.%s = %s%s" % (e.get("Name"), prop,
              [a.get_actor_label() for a in resolved],
              (" MISSING=%s" % missing) if missing else ""))
m("total ref-array props restored=%d" % total_set)
m("save_map ok=%s" % ue.save_map(world, PKG))
m("done")
