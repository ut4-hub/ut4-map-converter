"""One-shot FR-Horus_WIP03 repair: bind the ORIGINAL slot materials on the
recovered custom meshes (lost by the old dumper -> generic mossy Temple-master
default).  Slot lists = the 4.15 map paks own mesh-package import tables +
the HorusBuilding actor override order (index-matched ground truth)."""
import unreal, os
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else '', _os.path.dirname(_os.path.dirname(_os.path.abspath(_f))) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
SF = os.environ.get("MAPPORT_STATUS", (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/horus_meshfix.txt")
MODOUT = (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport") + "/FR-Horus_WIP03-material-modified.txt"
open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s)+"\n"); f.flush()
    unreal.log("MESHFIX: " + str(s))

FIX = {
  "/Game/CustomContent/HORUS/Meshes/HorusObelisk": ["/Game/Substance/Hieroglyfs/Hieroglyfs"],
  "/Game/CustomContent/HORUS/Meshes/HorusBuilding01": [
      "/Game/StarterContent/Materials/M_Rock_Sandstone",
      "/Game/RestrictedAssets/Environments/ShellResources/Materials/Loh/TempleWall_BrownLoh",
      "/Game/Substance/Anubis/Materials/Mat_Anubis",
      "/Game/RestrictedAssets/Environments/Outside/Materials/CastleFloor/MI_StoneFloor_05"],
  "/Game/CustomContent/Meshes/Horus_Pillar": ["/Game/Substance/Anubis/Materials/Mat_Anubis"],
  "/Game/CustomContent/HORUS/Meshes/HorusEye": ["/Game/StarterContent/Materials/M_Metal_Gold"],
  "/Game/CustomContent/HORUS/Meshes/HorusFountain": [
      "/Game/RestrictedAssets/Sand/Materials/SAND01",
      "/Game/Substance/Anubis/Materials/Mat_Anubis"],
  "/Game/CustomContent/HORUS/Meshes/HorusStall": [
      "/Game/Maps/DM-Bairro/Materials/WoodPlanksOldBeat",
      "/Game/RestrictedAssets/Sand/Materials/Tarp03"],
}
modified = []
for mesh_path, mats in FIX.items():
    sm = unreal.load_asset(mesh_path)
    if sm is None:
        m("MISS mesh %s" % mesh_path); continue
    slots = sm.get_editor_property("static_materials")
    new = []
    for i, slot in enumerate(slots):
        cand = mats[i] if i < len(mats) else mats[-1]
        # cooker refuses /Game/Maps/**: relocate into RecoveredMaps/MatFix
        if cand.startswith("/Game/Maps/"):
            reloc = "/Game/RecoveredMaps/MatFix/" + cand.rsplit("/", 1)[-1]
            if not ue.assets.does_asset_exist(reloc):
                ue.assets.make_directory("/Game/RecoveredMaps/MatFix")
                if ue.assets.duplicate_asset(cand, reloc):
                    ue.assets.save_asset(reloc)
                    modified.append(reloc)
                    m("relocated %s -> %s" % (cand, reloc))
            cand = reloc
        mi = unreal.load_asset(cand)
        if mi is None:
            m("  slot %d material unresolved %s (kept)" % (i, cand))
            new.append(slot); continue
        new.append(unreal.StaticMaterial(material_interface=mi,
                   material_slot_name=slot.get_editor_property("material_slot_name")))
        m("  %s slot%d -> %s" % (mesh_path.rsplit("/",1)[-1], i, cand))
    sm.set_editor_property("static_materials", new)
    ok = ue.assets.save_asset(mesh_path)
    m("saved %s ok=%s" % (mesh_path, ok))
    modified.append(mesh_path)
# resave the map so its pak closure re-embeds fresh mesh references
world = ue.load_map("/Game/RecoveredMaps/FR-Horus_WIP03")
m("map resave ok=%s" % ue.save_map(world, "/Game/RecoveredMaps/FR-Horus_WIP03"))
with open(MODOUT, "a") as f:
    f.write("\n".join(modified) + ("\n" if modified else ""))
m("wrote modified list (%d)" % len(modified))
m("done")
