"""door_set_check.py - DOOR-SET-CHECK OK|FAIL: every door of the author's level is in ours with the same function, team and lock (door_set_plan.py).
Editor script, read-only (nothing saved).  Runs before the cook, after the last step that saves.  env: MAPPORT_OUTPKG, MAPPORT_JSON (<Map>-actors.json), MAPPORT_STATUS."""
import unreal, os, re, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import door_set_plan as P
SF = os.environ.get("MAPPORT_STATUS", "/tmp/door_set_check.txt"); open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("DOORSET: " + str(s))
def getp(a, n):
    try: return a.get_editor_property(n)
    except Exception: return "<unreadable>"
def enum_name(v):
    s = str(v)
    if v == "<unreadable>": return "?"
    try: return "BLUE" if int(v.value) == 1 else "RED"
    except Exception: return "BLUE" if ("BLUE" in s.upper() or "ENUMERATOR1" in s.upper()) else "RED"
try:
    ex = json.load(open(os.environ["MAPPORT_JSON"]))
    author = P.author_doors(ex)
    ue.load_map(os.environ["MAPPORT_OUTPKG"])
    ours = []
    for a in ue.actors().get_all_level_actors():
        try: lab = a.get_actor_label(); cn = a.get_class().get_name()
        except Exception: continue
        if not P.DOOR_RE.search(cn + lab): continue
        row = {"label": lab, "cls": cn}
        if cn == "BP_TeamDoor_C" or cn.startswith("BP_TeamDoor"):
            row["team"] = enum_name(getp(a, "my_team")); row["locked"] = str(getp(a, "starts_game_locked"))
            for ak, ok, ty in P.SETTINGS:
                row[ok] = getp(a, ok)
        ours.append(row)
    for r in ours: m("DOOR %s" % json.dumps(r, default=str)[:300])
    unl = []
    try:
        import door_unlock_plan as U
        tsv = os.environ.get("MAPPORT_DOORLIST") or os.path.join(os.path.dirname(os.path.abspath(_f)) if _f else "", "door_unlock.tsv")
        if os.path.exists(tsv): unl = [r[0] for r in U.rows(open(tsv).read(), os.environ["MAPPORT_OUTPKG"].rsplit("/", 1)[-1])]
    except Exception as e2: m("door_unlock.tsv not read: %r" % (e2,))
    still = []
    try:
        # doors nothing in the author's map opens (door_set_plan.inert): needs the class dumps and the level blueprint's bytecode
        name = os.environ["MAPPORT_OUTPKG"].rsplit("/", 1)[-1]; W = os.environ.get("MAPPORT_WORK", "")
        lf = os.path.join(W, name + "-level_funcs.json")
        script = open(lf).read() if os.path.exists(lf) else None
        import bp_templates as bt
        cd = bt.ClassDumps([os.path.join(W, name + "-bpdump"), os.path.join(os.environ.get("MAPPORT_DATA", ""), "mapsrc-out", name, "bundle", "other")])
        dumps = {}
        for e in ex:
            if isinstance(e, dict) and e.get("Outer") == "PersistentLevel" and e.get("ClassPath"):
                c = cd.get(e["ClassPath"])
                if c is not None: dumps[str(e.get("Type"))] = c.ex
        still = P.inert(author, ex, dumps, script)
        if script is None: m("no %s-level_funcs.json: no door counts as never opened" % name)
    except Exception as e3: m("never-opened doors not judged: %r" % (e3,))
    m(P.verdict(author, ours, unl, still))
except Exception as e:
    m("DOOR-SET-CHECK FAIL the check could not run: %r" % (e,))
m("done")
