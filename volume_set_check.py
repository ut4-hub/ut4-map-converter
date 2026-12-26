"""volume_set_check.py - VOLUME-SET-CHECK OK|FAIL: the level's KillZ / pain / water volumes are exactly the author's (volume_box_check.set_problems).
Editor script, read-only (nothing saved).  Run before the cook, after the last step that saves.  env: MAPPORT_OUTPKG, MAPPORT_JSON, MAPPORT_STATUS,
MAPPORT_VOLREC_STATUS (the volume leg's status: the water volumes it skipped because a pain box covers them).
Why: relocate_maplocal.py removed every Recon_* actor, the Recon_Vol_* volumes with them (FudgeFactory, Foundry-WIP6, ChocolateFactory), and a hand-off level
can hold an old box beside a new one (LostMemories); nothing at the end of a build looked."""
import unreal, os, re, json
import sys as _sys, os as _os
_f = globals().get('__file__') or ''
for _p in (_os.environ.get('MAPPORT_SCRIPTS') or _os.environ.get('MAPPORT_WORK', ''), _os.path.dirname(_os.path.abspath(_f)) if _f else ''):
    if _p and _p not in _sys.path: _sys.path.insert(0, _p)
import ue_compat as ue
import volume_box_check as V
import volume_phys_plan as PP
SF = os.environ.get("MAPPORT_STATUS", "/tmp/volume_set_check.txt"); open(SF, "w").close()
def m(s):
    with open(SF, "a") as f: f.write(str(s) + "\n"); f.flush()
    unreal.log("VOLSET: " + str(s))
PKG = os.environ.get("MAPPORT_OUTPKG", "")
try:
    ex = json.load(open(os.environ["MAPPORT_JSON"]))
    expected = [str(e.get("Name")) for e in ex if e.get("Type") in ("UTWaterVolume", "UTPainVolume", "KillZVolume")]
    other = [str(e.get("Name")) for e in ex if e.get("Type") in V.IMPORTED and str(e.get("Name")) != "DefaultPhysicsVolume"]
    skipped = set(); note = ""
    vs = os.environ.get("MAPPORT_VOLREC_STATUS", "")
    if not (vs and os.path.exists(vs)):
        note = " (no volume-leg status: the water volumes it may have skipped are not judged)"
        skipped = {str(e.get("Name")) for e in ex if e.get("Type") == "UTWaterVolume"}
    if vs and os.path.exists(vs):
        skipped |= set(re.findall(r"skip redundant \w+ '([^']+)'", open(vs, errors="replace").read())) | set(re.findall(r"SKIP \w+ (\S+): no recoverable", open(vs, errors="replace").read()))
    world_ = ue.load_map(PKG)
    actual = []
    for a in ue.actors().get_all_level_actors():
        try: actual.append((a.get_actor_label(), a.get_class().get_name()))
        except Exception: pass
    bad = V.set_problems(expected, skipped, actual, other)
    # the pain side: a water stand-in does not hurt, a pain volume has the author's damage (default 1.0 where the dump lacks it)
    auth = {str(e.get("Name")): e for e in ex}
    for a in ue.actors().get_all_level_actors():
        try: lab = a.get_actor_label(); cn = a.get_class().get_name()
        except Exception: continue
        if cn not in V.PAIN_AUTHOR: continue
        try:
            ae = auth.get(lab[len("Recon_Vol_"):] if lab.startswith("Recon_Vol_") else lab[len("RESTORED_"):] if lab.startswith("RESTORED_") else lab)
            if not ae: continue
            dmg = float(a.get_editor_property("damage_per_sec")); pc = bool(a.get_editor_property("pain_causing"))
            bad += V.pain_problems(lab, cn, dmg, pc, ae.get("Type"), (ae.get("Properties") or {}).get("DamagePerSec"))
            try: wv = bool(a.get_editor_property("water_volume"))
            except Exception: wv = None
            bad += V.water_flag_problems(lab, cn, wv, ae.get("Type"), (ae.get("Properties") or {}).get("bWaterVolume"))
        except Exception as ex2: bad.append("%s: damage / bPainCausing not read (%r)" % (lab, ex2))       # an unread volume is no pass
    # the physics side: priority, gravity scaling and terminal velocity of every physics volume equal the author's (default where the dump lacks the key)
    _dflt = {}
    for a in ue.actors().get_all_level_actors():
        try: lab = a.get_actor_label(); cn = a.get_class().get_name()
        except Exception: continue
        if cn not in PP.CLASSES: continue
        nm = lab[len("Recon_Vol_"):] if lab.startswith("Recon_Vol_") else lab[len("RESTORED_"):] if lab.startswith("RESTORED_") else lab
        ae = auth.get(nm)
        if not ae: continue
        if cn not in _dflt:
            _dflt[cn] = {}
            try:
                cdo = unreal.get_default_object(a.get_class())
                for k, py in PP.KEYS:
                    try: _dflt[cn][k] = cdo.get_editor_property(py)
                    except Exception: pass
            except Exception: pass
        got = {}
        for k, py in PP.KEYS:
            try: got[k] = a.get_editor_property(py)
            except Exception: pass
        bad += PP.problems(lab, cn, ae.get("Properties"), got, _dflt[cn])
    # the size side: our volume covers the author's zone (a volume that exists but is a default cube covers 3 percent of Nova_WIP2's cylinder)
    try:
        import volume_parts as _VP
        OBJ = [v for v in (getattr(unreal.ObjectTypeQuery, "OBJECT_TYPE_QUERY%d" % i, None) for i in range(1, 33)) if isinstance(v, unreal.ObjectTypeQuery)]
        tw = world_; _cov = []
        for a in ue.actors().get_all_level_actors():
            try: lab = a.get_actor_label(); cn = a.get_class().get_name()
            except Exception: continue
            if cn not in ("UTPainVolume", "PainCausingVolume", "KillZVolume"): continue
            nm = lab[len("Recon_Vol_"):] if lab.startswith("Recon_Vol_") else lab[len("RESTORED_"):] if lab.startswith("RESTORED_") else lab
            ae = auth.get(nm)
            if not ae or ae.get("Type") not in ("UTPainVolume", "PainCausingVolume", "KillZVolume", "UTKillZVolume"): continue
            au = _VP.author_volume(ex, nm)
            path = a.get_path_name()
            def _inside(p, path=path):
                got = unreal.SystemLibrary.sphere_overlap_actors(tw, unreal.Vector(*p), 2.0, OBJ, unreal.Volume, [])
                if isinstance(got, tuple): got = got[-1]
                return any(g.get_path_name() == path for g in (got or []))
            sh, nn = _VP.coverage_of_author(au, _inside)
            if sh is not None and nn >= 50:
                bad += V.coverage_problems(lab, sh); _cov.append((sh, lab))
        _w = min(_cov) if _cov else None
        m("VOLUME-COVERAGE %s volumes=%d worst=%s" % ("OK" if not _w or _w[0] >= 0.90 else "NOT-OK", len(_cov), ("%.0f %s" % (100 * _w[0], _w[1])) if _w else "-"))
    except Exception as ex3:
        m("VOLUME-COVERAGE INFO not run: %r" % (ex3,))
    m("VOLUME-SET-CHECK %s expected=%d+%d skipped=%d in_level=%d%s" % ("FAIL" if bad else "OK", len(expected), len(other), len(skipped), sum(1 for _l, c in actual if c in V.SWIM_DAMAGE or c in V.IMPORTED), (": " + "; ".join(bad[:10])) if bad else "") + note)
except Exception as ex_:
    m("VOLUME-SET-CHECK FAIL the check raised %r" % (ex_,))
m("done")
unreal.SystemLibrary.quit_editor()
