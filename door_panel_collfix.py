"""Per-instance collision override for BP door PANELS.

SM_SecurityDoor ships in the BASE pak with zero simple prims -> closed door
panels never block pawns in the client (players phase through "closed" doors;
the whole open/closed experience reads as broken). CollFix deliberately skips
BP components (pickup bases are no-collision by design), so door panels were
missed. Fix: clone the panel mesh into /Game/RecoveredMaps/CollFix with
complex-as-simple and override each door instance component - the override
serializes into the umap and always ships.

Applies to any BP actor component that BLOCKS Pawn and uses a base-pak
prim-less mesh (overlap/decor components respond Overlap/Ignore -> skipped).
"""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF=os.environ.get("MAPPORT_STATUS",(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/door_panel_collfix.txt"); open(SF,"w").close()
def m(s): open(SF,"a").write(str(s)+"\n"); unreal.log("DPCF: "+str(s))
PKG=os.environ.get("MAPPORT_OUTPKG","/Game/RecoveredMaps/FR-Horus_WIP03")
BASEPAK=os.environ.get("MAPPORT_BASEPAK_LIST",(__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/basepak-mac.list")
CLONE_ROOT="/Game/RecoveredMaps/CollFix"
basepak=set()
for L in open(BASEPAK):
    L=L.strip()
    if L.startswith("UnrealTournament/Content/") and L.endswith(".uasset"):
        basepak.add("/Game/"+L[len("UnrealTournament/Content/"):-len(".uasset")])
def prim_count(sm):
    bs=sm.get_editor_property("body_setup")
    if not bs: return 0
    tot=0
    try:
        agg=bs.get_editor_property("agg_geom")
        for p in ("convex_elems","box_elems","sphere_elems","sphyl_elems"):
            try: tot+=len(agg.get_editor_property(p))
            except Exception: pass
    except Exception: pass
    return tot
def blocks_pawn(c):
    try:
        r=c.get_collision_response_to_channel(unreal.CollisionChannel.ECC_PAWN)
        return "BLOCK" in str(r).upper()
    except Exception as e:
        m("  response API unavailable %r"%e)
        return None
world=ue.load_map(PKG)
eas=ue.actors()
clones={}
overridden=0
created=[]
for a in eas.get_all_level_actors():
    if a.get_class().get_name()=="StaticMeshActor": continue  # plain SMAs already handled
    for c in a.get_components_by_class(unreal.StaticMeshComponent):
        sm=c.get_editor_property("static_mesh")
        if not sm: continue
        path=sm.get_path_name().split(".")[0]
        if path.startswith(CLONE_ROOT) or path not in basepak: continue
        if prim_count(sm)>0: continue
        bp=blocks_pawn(c)
        if bp is False: continue
        if bp is None:
            # fallback heuristic: only door/gate/lift panels
            if not any(k in c.get_name().lower() for k in ("door","gate","lift","panel")): continue
        name=path.rsplit("/",1)[-1]
        cp=clones.get(path)
        if cp is None:
            cp=CLONE_ROOT+"/"+name
            if not ue.asset_exists(cp):
                cl=ue.assets.duplicate_asset(path,cp)
                bs=cl.get_editor_property("body_setup")
                if bs is None:
                    cl.set_editor_property("body_setup",unreal.BodySetup())
                    bs=cl.get_editor_property("body_setup")
                bs.set_editor_property("collision_trace_flag",unreal.CollisionTraceFlag.CTF_USE_COMPLEX_AS_SIMPLE)
                ue.assets.save_asset(cp)
                created.append(cp)
            clones[path]=cp
        c.set_editor_property("static_mesh",unreal.load_asset(cp))
        overridden+=1
        m("OVERRIDE %s.%s %s -> %s (blocksPawn=%s)"%(a.get_actor_label(),c.get_name(),path,cp,bp))
m("clones=%d component overrides=%d"%(len(clones),overridden))
ok=ue.save_map(world,PKG)
m("save_map=%s"%ok)
m("done")
