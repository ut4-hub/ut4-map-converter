#!/usr/bin/env python3
"""handoff_own_packages.py: a map's own package under RestrictedAssets/ is staged, original files are not, a cooked package that is nowhere stops the hand-off"""
import os, subprocess, sys, tempfile, shutil
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); T = tempfile.mkdtemp(); F = 0
def ok(c, n):
    global F; print(("PASS " if c else "FAIL ") + n); F |= not c
def w(p, t="x"): os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(t)
try:
    C, H, K = T + "/c", T + "/h", T + "/k"
    w(T + "/sums", "RestrictedAssets/Env/Stock.uasset\tabc\n"); w(H + "/Content/RecoveredMaps/M.umap")
    w(C + "/RestrictedAssets/Env/Stock.uasset"); w(C + "/RestrictedAssets/Maps/A/Floor_N.uasset", "floor"); w(C + "/RestrictedAssets/mm/Bridge.uasset", "b"); w(C + "/RestrictedAssets/mm/Empty.uasset", "")
    w(T + "/clo", "/Game/RestrictedAssets/Env/Stock\n/Game/RestrictedAssets/mm/Bridge\n/Game/RestrictedAssets/mm/OnlyNamed\n/Game/RecoveredMaps/M\n/Engine/X\n")
    w(K + "/RestrictedAssets/Maps/A/Floor_N.uasset"); w(K + "/RestrictedAssets/Env/Stock.uasset"); w(K + "/RecoveredMaps/M.umap")
    def run(mn="1"): return subprocess.run([sys.executable, R + "/handoff_own_packages.py", H, C, T + "/clo", K, T + "/sums"], capture_output=True, text=True, env=dict(os.environ, HANDOFF_MIN_PRISTINE=mn))
    r = run(); ok(r.returncode == 0 and "2 copied" in r.stdout, "own packages of the closure and of the cook are copied: " + r.stdout[-90:].strip())
    ok(open(H + "/Content/RestrictedAssets/Maps/A/Floor_N.uasset").read() == "floor", "a rebuilt mesh under RestrictedAssets/ is in the hand-off")
    ok(not os.path.exists(H + "/Content/RestrictedAssets/Env/Stock.uasset"), "a file of the original game is not")
    ok("OnlyNamed" in r.stdout, "one that only the closure names is a note")
    w(K + "/RestrictedAssets/mm/Gone.uasset"); r = run(); ok(r.returncode == 5 and "MISSING" in r.stdout and "Gone" in r.stdout, "a cooked package that is nowhere: exit 5")
    os.remove(K + "/RestrictedAssets/mm/Gone.uasset"); w(K + "/RestrictedAssets/mm/Empty.uasset"); ok(run().returncode == 5, "an empty file in the tree does not count")
    ok(run("10000").returncode == 7, "without a usable list of original files: exit 7")
    # no cook folder: the Linux pak's list counts (lower case), and without a pak nothing is called complete
    shutil.rmtree(K); shutil.rmtree(H); w(H + "/Content/RecoveredMaps/M.umap"); L = T + "/lib"; os.makedirs(L); shutil.copy(R + "/handoff_own_packages.py", L); w(T + "/x.pak")
    w(L + "/pak_list.py", 'def entries(p): return ["../../../unrealtournament/content/restrictedassets/maps/a/floor_n.uasset", "../../../unrealtournament/content/restrictedassets/env/stock.uasset", "../../../unrealtournament/content/recoveredmaps/m.umap"]')
    q = lambda *x: subprocess.run([sys.executable, L + "/handoff_own_packages.py", H, C, T + "/clo", K, T + "/sums"] + list(x), capture_output=True, text=True, env=dict(os.environ, HANDOFF_MIN_PRISTINE="1"))
    r = q(T + "/x.pak"); ok(r.returncode == 0 and os.path.isfile(H + "/Content/RestrictedAssets/Maps/A/Floor_N.uasset") and "against the Linux pak" in r.stdout, "cook folder gone: read from the Linux pak, with the spelling on disk " + r.stdout[-80:] + r.stderr[-200:])
    S = lambda t: __import__("hashlib").sha256(t.encode()).hexdigest()
    w(T + "/sums", "RestrictedAssets/Env/Stock.uasset\t%s\nRestrictedAssets/Env/Other.uasset\t%s\n" % (S("the original"), S("the original"))); w(C + "/RestrictedAssets/Env/Other.uasset", "changed by another map")
    r = q(T + "/x.pak"); ok(open(H + "/CHANGED_STOCK.txt").read() == "RestrictedAssets/Env/Stock.uasset\n" and os.path.isfile(H + "/Content/RestrictedAssets/Env/Stock.uasset"), "an original file that the conversion changed and Linux ships is staged")
    ok(not os.path.exists(H + "/Content/RestrictedAssets/Env/Other.uasset"), "another map's change of a file this map does not ship is not")
    shutil.rmtree(H); w(H + "/Content/RecoveredMaps/M.umap"); w(T + "/sums", "RestrictedAssets/Env/Stock.uasset\t%s\n" % S("x")); r = q(T + "/x.pak"); ok(not os.path.exists(H + "/CHANGED_STOCK.txt") and "CHANGED-STOCK 0" in r.stdout, "an unchanged one is not")
    ok("Floor_N.uasset" in os.listdir(H + "/Content/RestrictedAssets/Maps/A"), "spelling kept"); ok(q().returncode == 8, "neither cook nor pak: exit 8")
finally: shutil.rmtree(T)
sys.exit(F)
