"""qa_rules.py - the pure decisions of qa_gate.py (no Unreal), so a regression case can run them offline."""
import os, re


def no_bsp_status(status_text):
    """True when the BSP leg's status text says the source has no BSP at all (rebuild_bsp_textured.py writes `BSP-NONE ...`:
    an empty level model and 0 ModelComponents: FR-Platforms, FR-Serenity_UT4).  Such a map has no COLLISION_BSP_* shell."""
    return bool(re.search(r"^BSP-NONE\b", status_text or "", re.M))


def read_no_bsp(status_dir, map_name):
    """Reads <status_dir>/<Map>_bsptex.txt (the BSP leg's MAPPORT_STATUS file; qa_gate's own status file sits in the same dir)."""
    try:
        return no_bsp_status(open(os.path.join(status_dir, "%s_bsptex.txt" % map_name), errors="replace").read())
    except OSError:
        return False


def collision_actors_ok(labels, static_mesh_actors, no_bsp):
    """Gate 3: a world shell (COLLISION_*) is there, or the map has no BSP and its geometry is placed meshes (>= 1 StaticMeshActor:
    their own collision is checked by collision_qa.py, leg 15.5).  A map WITH BSP and no shell is still a failure."""
    return len(labels) >= 1 or (bool(no_bsp) and static_mesh_actors >= 1)
