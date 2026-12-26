"""ppv_built_sweep.py -- PPV-CHECK over the DELIVERED levels (read only; one editor process; scratch copies under RecoveredMaps/_Regress).
env: MAPPORT_SWEEP_LIST (one map per line), MAPPORT_SWEEP_HANDOFF (dir holding <Map>/Content/RecoveredMaps/<Map>.umap), MAPPORT_SWEEP_SRC (dir holding <Map>/mapsrc/map.json),
     MAPPORT_SWEEP_OUT (result file), MAPPORT_CONTENT_DIR (the project's Content dir as the editor sees it), restore_ppv.py next to this file.
Each map: copy the delivered umap, run restore_ppv.py in check mode against the mapsrc volumes, delete the copy, append
  SWEEP <Map> level_sha=<12> <PPV-CHECK line> | <PPV-EXPOSURE lines>
Nothing is saved."""
import os, runpy, sys, hashlib, shutil, json
D = os.path.dirname(os.path.abspath(globals().get('__file__') or '.'))
sys.path.insert(0, D)
LIST = [l.strip() for l in open(os.environ["MAPPORT_SWEEP_LIST"]) if l.strip()]
HO = os.environ["MAPPORT_SWEEP_HANDOFF"]; SRC = os.environ["MAPPORT_SWEEP_SRC"]; OUT = os.environ["MAPPORT_SWEEP_OUT"]
CD = os.environ.get("MAPPORT_CONTENT_DIR", "/ue/UnrealTournament/Content")
SCR = os.path.join(CD, "RecoveredMaps", "_Regress"); os.makedirs(SCR, exist_ok=True)
base = OUT + ".one"
def out(s):
    with open(OUT, "a") as f: f.write(s + "\n")
for M in LIST:
    um = os.path.join(HO, M, "Content", "RecoveredMaps", M + ".umap")
    if not os.path.exists(um): out("SWEEP %s no delivered level" % M); continue
    dst = os.path.join(SCR, "%s_ppvsw.umap" % M)
    try:
        h = hashlib.sha256(open(um, "rb").read()).hexdigest()[:12]
        shutil.copyfile(um, dst)
        os.environ["MAPPORT_OUTPKG"] = "/Game/RecoveredMaps/_Regress/%s_ppvsw" % M
        os.environ["MAPPORT_JSON"] = os.path.join(SRC, M, "mapsrc", "map.json")
        os.environ["MAPPORT_STATUS"] = base; os.environ["MAPPORT_PPV_MODE"] = "check"; os.environ["MAPPORT_PPV_SRC"] = "mapsrc"
        try: runpy.run_path(os.path.join(D, "restore_ppv.py"), run_name="__main__")
        except SystemExit: pass
        L = [l.rstrip() for l in open(base) if l.startswith(("before PPV-CHECK", "before PPV-EXPOSURE"))]
        out("SWEEP %s level_sha=%s %s" % (M, h, " | ".join(l.replace("before ", "") for l in L) or "no result"))
    except Exception as ex:
        out("SWEEP %s ERROR %r" % (M, ex))
    finally:
        try: os.remove(dst)
        except Exception: pass
out("SWEEP done")
