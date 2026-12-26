"""floor_sweep_leg.py -- floor_check.py over many saved levels in ONE editor start, read-only (nothing saved).
env: MAPPORT_FLOORSW_MAPS  comma list of map names (package /Game/RecoveredMaps/<Map>); MAPPORT_FLOORSW_OUT  directory for <Map>.txt/.tsv;
     MAPPORT_FLOORSW_STATUS  one line per map: SWEEP <Map> <last FLOOR-CHECK line>.   floor_check.py itself is run unchanged (runpy), once per map;
     MAPPORT_FLOOR_NAV=0 is the caller's choice (starts / objectives / pickups only)."""
import os, sys, runpy
_f = globals().get("__file__") or ""
# first in the list = first on sys.path (this scan's own copies win over the live work dir)
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import unreal
OUT = os.environ["MAPPORT_FLOORSW_OUT"]; SW = os.environ["MAPPORT_FLOORSW_STATUS"]
FC = os.path.join(os.path.dirname(os.path.abspath(_f)), "floor_check.py")
def w(s):
    with open(SW, "a") as fh: fh.write(s + "\n")
MODE = os.environ.get("MAPPORT_FLOORSW_MODE", "floor")     # shell: only the collision shell actors' transforms (seconds per level); floor: floor_check.py
SHELL_PFX = ("COLLISION_BSP_", "COLLISION_Landscape", "COLLISION_WorldBSP")
def shell_check(mp):
    import ue_compat as ue
    world = ue.load_map("/Game/RecoveredMaps/" + mp)
    if world is None:
        w("SHELL %s LOAD-FAIL" % mp); return
    n = 0; bad = []
    for a in ue.actors().get_all_level_actors():
        try: lab = a.get_actor_label()
        except Exception: continue
        if not lab.startswith(SHELL_PFX): continue
        n += 1
        try:
            par = a.get_attach_parent_actor()
            t = a.get_actor_transform(); l = t.translation; r = a.get_actor_rotation(); sc = t.scale3d
            why = []
            if par is not None: why.append("attached to %s" % par.get_actor_label())
            if max(abs(l.x), abs(l.y), abs(l.z)) > 0.01: why.append("location (%.0f,%.0f,%.0f)" % (l.x, l.y, l.z))
            if max(abs(r.roll), abs(r.pitch), abs(r.yaw)) > 0.01: why.append("rotation (%.1f,%.1f,%.1f)" % (r.roll, r.pitch, r.yaw))
            if max(abs(sc.x - 1), abs(sc.y - 1), abs(sc.z - 1)) > 0.001: why.append("scale (%.3f,%.3f,%.3f)" % (sc.x, sc.y, sc.z))
            if why: bad.append("%s: %s" % (lab, ", ".join(why)))
        except Exception as ex:
            bad.append("%s: unreadable %r" % (lab, ex))
    w("SHELL %s %s shell_actors=%d displaced=%d %s" % (mp, "DISPLACED" if bad else "OK", n, len(bad), " | ".join(bad[:6])))

def extra_check(mp):
    """MODE=extra: load the level, run another agent's read-only script on it (MAPPORT_EXTRA_SCRIPT); it gets MAPPORT_EXTRA_MAP and appends to MAPPORT_EXTRA_STATUS"""
    import ue_compat as ue
    world = ue.load_map("/Game/RecoveredMaps/" + mp)
    if world is None:
        w("EXTRA %s LOAD-FAIL" % mp); return
    os.environ["MAPPORT_EXTRA_MAP"] = mp
    try: runpy.run_path(os.environ["MAPPORT_EXTRA_SCRIPT"], run_name="__main__")
    except SystemExit: pass
    w("EXTRA %s done" % mp)

for mp in [x for x in os.environ["MAPPORT_FLOORSW_MAPS"].split(",") if x]:
    if MODE == "extra":
        try: extra_check(mp)
        except Exception as ex:
            import traceback
            w("EXTRA %s EXC %r | %s" % (mp, ex, " / ".join(l.strip() for l in traceback.format_exc().splitlines()[-4:])))
        continue
    if MODE == "shell":
        try: shell_check(mp)
        except Exception as ex: w("SHELL %s EXC %r" % (mp, ex))
        continue
    st = os.path.join(OUT, mp + ".txt")
    os.environ["MAPPORT_OUTPKG"] = "/Game/RecoveredMaps/" + mp
    os.environ["MAPPORT_STATUS"] = st; os.environ["MAPPORT_FLOOR_TSV"] = os.path.join(OUT, mp + ".tsv")
    try: runpy.run_path(FC, run_name="__main__")
    except SystemExit: pass
    except Exception as ex: w("SWEEP %s EXC %r" % (mp, ex)); continue
    try: L = [l.strip() for l in open(st, errors="replace") if l.startswith("FLOOR-CHECK")]
    except Exception: L = []
    w("SWEEP %s %s" % (mp, L[-1] if L else "NO-VERDICT"))
w("SWEEP-DONE")
