"""sky_batch_check.py -- SKY-ACTOR-CHECK over many levels in one editor start, READ-ONLY (nothing is saved).
env: MAPPORT_SKYB_LIST  JSON [{"map": name, "pkg": "/Game/...", "sk": [sky source records]}]  (records of tools/batch59/sky_actor_sweep.py)
                        or, with "discover": true, a record without "sk": the sky candidates of the LIVE level are listed instead
                        (stock maps: the level is its own source), by the same rule (bp_templates.sky_judge).
     MAPPORT_STATUS     output; lines  SKYB <map> SKY-ACTOR-CHECK OK|FAIL ...  /  SKYB <map> CAND ...  /  SKYB <map> LOAD-FAIL / done"""
import os, sys, json
_f = globals().get("__file__") or ""
# first in the list = first on sys.path (this scan's own copies win over the live work dir)
for _p in reversed((os.environ.get("MAPPORT_LEGS_DIR", ""), os.path.dirname(os.path.abspath(_f)) if _f else "", os.environ.get("MAPPORT_WORK", ""))):
    if _p and _p not in sys.path: sys.path.insert(0, _p)
import unreal
import ue_compat as ue
import bp_templates as bt
import sky_live as sl
import sky_rules as sr
SF = os.environ.get("MAPPORT_STATUS", "/tmp/sky_batch.txt")
def m(s):
    with open(SF, "a") as fh: fh.write(str(s) + "\n")
    unreal.log("SKYB: " + str(s))

def label_map():
    out = {}
    for a in ue.actors().get_all_level_actors():
        try: out.setdefault(a.get_actor_label(), a)
        except Exception: pass
    return out

def candidates(live):
    res = []
    for lab, a in live.items():
        try:
            cl = a.get_class().get_name()
            if cl in bt.SKY_NOT or "Volume" in cl:
                continue
            meshes, big, mats = [], False, []
            for c in a.get_components_by_class(unreal.StaticMeshComponent):
                sm = c.get_editor_property("static_mesh")
                if sm is None: continue
                meshes.append(sm.get_name())
                s = c.get_world_scale()
                if max(abs(s.x), abs(s.y), abs(s.z)) >= bt.SKY_BIG: big = True
                mats += [x.get_name() for x in c.get_materials() if x is not None]
            # the SAME inputs as the build guard's bt.sky_sources (actor name, class, mesh names, big mesh): not the material names
            if bt.sky_judge([lab, cl] + meshes, big and bool(meshes)):
                res.append((lab, cl, meshes, big, a))
        except Exception:
            pass
    return res

def main():
    jobs = json.load(open(os.environ["MAPPORT_SKYB_LIST"]))
    for j in jobs:
        mp = j["map"]
        try:
            world = ue.load_map(j["pkg"])
        except Exception as ex:
            world = None
        if not world:
            m("SKYB %s LOAD-FAIL %s" % (mp, j["pkg"])); continue
        live = label_map()
        if j.get("discover"):
            for lab, cl, meshes, big, a in candidates(live):
                m("SKYB %s CAND %s class=%s meshes=%s big=%s" % (mp, lab, cl, ",".join(sorted(set(meshes)))[:120], big))
                # a stock sky is its own source: the check is that it HAS its mesh and a material that resolves (the 8-Ball rule)
                comps, mover, probs = sl.live_sky(a)
                ok_ = bool(comps) and not probs
                m("SKYB %s CAND-CHECK %s %s: %d meshes%s" % (mp, "OK" if ok_ else "FAIL", lab, len(comps), (" MATERIAL: " + " | ".join(probs[:3])) if probs else ""))
            m("SKYB %s scanned actors=%d" % (mp, len(live)))
            continue
        for sk in j.get("sk", []):
            la = live.get(sk["actor"]) or live.get("RESTORED_" + sk["actor"])
            comps, mover, probs = (None, False, [])
            if la is not None:
                comps, mover, probs = sl.live_sky(la, sk.get("mats"))
            else:
                near = [l for l in live if bt.sky_judge([l]) or sk["actor"].lower().strip("_") in l.lower()]
                m("SKYB %s NOT-FOUND %s; labels with sky words / the name: %s (level has %d actors)" % (mp, sk["actor"], near[:5], len(live)))
                try:        # what else gives the level a sky: sky candidates by the guard's own rule, and the sky/fog classes
                    cov = [(l, c, ",".join(sorted(set(ms_)))[:40]) for l, c, ms_, bg, ac in candidates(live)]
                    cls = sorted(set(a_.get_class().get_name() for a_ in live.values()) & set(["SkyAtmosphere", "SkyLight", "ExponentialHeightFog", "DirectionalLight", "VolumetricCloud"]))
                    m("SKYB %s COVER %s: candidates=%s classes=%s" % (mp, sk["actor"], cov[:4], cls))
                except Exception as ex:
                    m("SKYB %s COVER failed %r" % (mp, ex))
            n, mt, ok_ = bt.sky_count(sk, comps, mover)
            ok_ = ok_ and not probs
            if la is None:
                cov = sr.covered_by_level_sky(sk, set(a_.get_class().get_name() for a_ in live.values()))
                if cov:
                    m("SKYB %s SKY-ACTOR-CHECK OK %s: not in the level, the level's sky is a %s (%s)" % (mp, sk["actor"], cov, sk["class"].rsplit(".", 1)[-1])); continue
            m("SKYB %s %s" % (mp, sr.sky_line(sk, n, mt, ok_, probs, hold=True)))
            if la is not None and (not ok_ or os.environ.get("MAPPORT_SKYB_MATS", "1") == "1"):
                try:
                    ms = []
                    for c in la.get_components_by_class(unreal.StaticMeshComponent):
                        for i, mt_ in enumerate(c.get_materials()):
                            ms.append("%s[%d]=%s chain=%s" % (c.get_name(), i, mt_.get_path_name() if mt_ else None, [x.get_name() for x in sl._chain(mt_)] if mt_ else []))
                    m("SKYB %s MATS %s %s" % (mp, sk["actor"], " ; ".join(ms[:4])))
                except Exception as ex:
                    m("SKYB %s MATS %s failed %r" % (mp, sk["actor"], ex))
            if not ok_ and la is not None:
                try:
                    cs = [(c.get_class().get_name(), c.get_name(), (lambda sm: sm.get_path_name() if sm else None)(c.get_editor_property("static_mesh")) if isinstance(c, unreal.StaticMeshComponent) else "-")
                          for c in la.get_components_by_class(unreal.ActorComponent)]
                    m("SKYB %s DIAG %s class=%s label=%s hidden=%s comps=%s" % (mp, sk["actor"], la.get_class().get_name(), la.get_actor_label(), la.is_temporarily_hidden_in_editor() if hasattr(la, "is_temporarily_hidden_in_editor") else "?", cs[:8]))
                except Exception as ex:
                    m("SKYB %s DIAG %s failed %r" % (mp, sk["actor"], ex))
    m("done")
try:
    main()
except Exception as ex:
    import traceback
    m("FATAL %r\n%s" % (ex, traceback.format_exc()))
