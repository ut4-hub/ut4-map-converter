"""loss_ok.py -- the list of actors a repair step removed ON PURPOSE in this job, written by the steps themselves.

rebake.sh empties <Map>-loss-ok.txt at the start of a job (MAPPORT_LOSS_OK names it); every step that destroys a level actor for a stated reason calls
    loss_ok.removed(actor, "<step>", "<reason>")
before the destroy.  One line per actor, tab separated:  <object name>  <class>  <label>  <step>  <reason>
The object name is the export name of the cooked level (the cooked pak keeps the editor object names), which pak_level_compare.py --allow matches
exactly.  Probes that are spawned and destroyed again in the same step are not recorded (they are never in a pak).  Without MAPPORT_LOSS_OK nothing is written."""
import os

def removed(actor, step, reason):
    p = os.environ.get("MAPPORT_LOSS_OK")
    if not p: return
    try:
        name, cls, lab = actor.get_name(), actor.get_class().get_name(), actor.get_actor_label()
        clean = lambda s: str(s).replace("\t", " ").replace("\n", " ")
        with open(p, "a", encoding="utf-8") as f:
            f.write("\t".join(clean(x) for x in (name, cls, lab, step, reason)) + "\n")
    except Exception:
        pass

def read(path):
    """-> list of (name, class, label, step, reason); missing file = empty"""
    out = []
    try:
        for l in open(path, encoding="utf-8"):
            f = l.rstrip("\n").split("\t")
            if len(f) >= 5 and f[0] and not l.startswith("#"): out.append(tuple(f[:5]))
    except Exception: pass
    return out
