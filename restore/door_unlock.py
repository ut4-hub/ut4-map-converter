"""door_unlock.py -- BP_TeamDoor_C doors listed in door_unlock.tsv for this map start the round unlocked (bStartsGameLocked False, bIsLocked False).
Saves, reloads and reads the value again.  Status: DOORUNLOCK <label> ... | DOORUNLOCK-CHECK OK|FAIL n doors ...   env: MAPPORT_OUTPKG, MAPPORT_MAPNAME, MAPPORT_STATUS, MAPPORT_DOORLIST (default next to this script)"""
import os, sys
import unreal
_f = globals().get("__file__") or ""
for _p in (os.environ.get("MAPPORT_SCRIPTS") or os.environ.get("MAPPORT_WORK", ""), os.path.dirname(os.path.abspath(_f)) if _f else ""):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import ue_compat as ue
import door_unlock_plan as dp
PKG = os.environ["MAPPORT_OUTPKG"]; NAME = os.environ.get("MAPPORT_MAPNAME") or PKG.rsplit("/", 1)[-1]
SF = os.environ.get("MAPPORT_STATUS", "/tmp/door_unlock.txt"); open(SF, "w").close()
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("DOORUNLOCK: " + str(s))
LIST = os.environ.get("MAPPORT_DOORLIST") or os.path.join(os.path.dirname(os.path.abspath(_f)) if _f else ".", "door_unlock.tsv")
rws = dp.rows(open(LIST, encoding="utf-8").read(), NAME)
if not rws:
    m("DOORUNLOCK-CHECK OK 0 doors listed for %s" % NAME); m("done"); raise SystemExit
def prop(a, *names):
    for n in names:
        try: return n, a.get_editor_property(n)
        except Exception: pass
    return None, None
def doors():
    return {a.get_actor_label(): a for a in ue.actors().get_all_level_actors() if a.get_class().get_name() == "BP_TeamDoor_C"}
def snap(d):
    out = {}
    for lab, a in d.items():
        l = a.get_actor_location(); n, v = prop(a, "starts_game_locked", "bStartsGameLocked")
        out[lab] = (l.x, l.y, l.z, bool(v) if v is not None else True)
    return out
world = ue.load_map(PKG)
d = doors(); live = snap(d); changed = 0
for rw in rws:
    lab = dp.find(rw, live)
    if lab is None: continue
    a = d[lab]
    for names in (("starts_game_locked", "bStartsGameLocked"), ("is_locked", "bIsLocked")):
        for n in names:
            try: a.set_editor_property(n, False); break
            except Exception: pass
    changed += 1; m("DOORUNLOCK %s (%.0f,%.0f,%.0f) bStartsGameLocked -> False  [%s]" % (lab, live[lab][0], live[lab][1], live[lab][2], rw[2][:60]))
ok = ue.save_map(world, PKG)
world = ue.load_map(PKG)
after = {k: v[3] for k, v in snap(doors()).items()}
bad = dp.problems(rws, live, after)
m("DOORUNLOCK-CHECK %s %d doors listed, %d set, saved=%s%s" % ("FAIL" if bad or not ok else "OK", len(rws), changed, ok, (": " + "; ".join(bad)) if bad else ""))
m("done")
