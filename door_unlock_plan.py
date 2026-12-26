"""door_unlock_plan.py - the per-map list of doors that start the round unlocked (door_unlock.tsv), pure Python.
rows(text, map) -> [(label_suffix, (x, y, z), reason)];  check(rows, live) -> (problems)  with live = {label: (x, y, z, starts_locked)}"""
import os
def rows(text, map_name):
    out = []
    for ln in text.splitlines():
        if not ln.strip() or ln.lstrip().startswith("#"): continue
        c = ln.split("\t")
        if len(c) < 6 or c[0] != map_name: continue
        out.append((c[1], (float(c[2]), float(c[3]), float(c[4])), c[5]))
    return out
def find(rw, live):
    """label of the live door a row names: label ends with the name and lies within 50 uu of the listed position"""
    suffix, pos, _ = rw
    for lab, v in live.items():
        if lab.endswith(suffix) and max(abs(v[0] - pos[0]), abs(v[1] - pos[1]), abs(v[2] - pos[2])) <= 50.0: return lab
    return None
def problems(rws, live, after):
    """a row whose door is missing, or whose value after the save+reload is still locked"""
    bad = []
    for rw in rws:
        lab = find(rw, live)
        if lab is None: bad.append("%s not found near (%.0f,%.0f,%.0f)" % (rw[0], *rw[1]))
        elif after.get(lab, True): bad.append("%s still starts locked after reload" % lab)
    return bad
