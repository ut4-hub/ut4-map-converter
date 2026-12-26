"""test_handoff_clear.py -- python3 tools/batch59/test_handoff_clear.py
handoff_clear.clear on a real hand-off folder and the real handoff_fresh.sh: the HANDOFF text goes only when the hand-off is the pak's level; other findings stay."""
import os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import handoff_clear as C
FRESH = os.path.join(HERE, "..", "..", "handoff_fresh.sh")
fail = []
def check(c, what):
    if not c: fail.append(what); print("FAIL " + what)
d = tempfile.mkdtemp(); H = os.path.join(d, "FR-X"); os.makedirs(H)
open(H + "/STAGED", "w").write("2026-12-26T08:45:11Z\n"); open(H + "/LEVEL_SHA256", "w").write("a" * 64 + "\n")
old = "HANDOFF-CHECK FAIL the level was not handed off: line 50: No such file"
t, n = C.clear(old, H, "a" * 64, 0, FRESH); check(t == "" and "OK" in n, "only the hand-off text: gone when the level is the pak's (%r %r)" % (t, n))
t, n = C.clear("floor nodes 3; " + old + "; dark rooms", H, "a" * 64, 0, FRESH); check(t == "floor nodes 3; dark rooms", "other findings stay, in order (%r)" % t)
t, n = C.clear("HANDOFF: hand-off level aaaa is not the level", H, "a" * 64, 0, FRESH); check(t == "", "the record reason form goes too")
t, n = C.clear(old, H, "b" * 64, 0, FRESH); check(t == old and n == "", "another level: refused, the text stays")
t, n = C.clear(old, os.path.join(d, "none"), "a" * 64, 0, FRESH); check(t == old, "no folder: text stays")
os.remove(H + "/STAGED"); t, n = C.clear(old, H, "a" * 64, 0, FRESH); check(t == old, "no STAGED: text stays")
t, n = C.clear("dark rooms", H, "a" * 64, 0, FRESH); check(t == "dark rooms" and n == "", "nothing to clear: untouched")
# release_map.py itself: it calls clear() on the merged findings (after the claim's buildwarn was kept, 28d71c0), and the installer copies the module beside it
src = open(os.path.join(HERE, "release_map.py")).read(); sh = open(os.path.join(HERE, "release_map.sh")).read()
check("handoff_clear.clear(bw," in src and src.index("the claim's buildwarn stays") < src.index("handoff_clear.clear(bw,") < src.index("needs a look"), "release_map.py clears the HANDOFF text after the buildwarn merge, before the look gate")
check("handoff_clear.py" in sh, "release_map.sh copies handoff_clear.py with release_map.py")
# FR-Fortress-V5 as it was: stale text from the job's own old script copy, hand-off staged right afterwards (level = the pak's sidecar) -> passes; FR-Gone: no hand-off folder -> stays
H2 = os.path.join(d, "FR-Fortress-V5"); os.makedirs(H2); open(H2 + "/STAGED", "w").write("2026-12-26T08:45:11Z\n"); open(H2 + "/LEVEL_SHA256", "w").write("d5fdc5ad04e3" + "0" * 52 + "\n")
stale = "HANDOFF-CHECK FAIL the level was not handed off: /x/job-scripts/w23/clone/stage_handoff.sh: line 50: /x/job-scripts/w23/clone/level_sha.sh: No such file or directory"
t, n = C.clear(stale, H2, "d5fdc5ad04e3" + "0" * 52, 1.0, FRESH); check(t == "", "Fortress-V5: stale text and a fresh hand-off pass")
t, n = C.clear(stale, os.path.join(d, "FR-Gone"), "d5fdc5ad04e3" + "0" * 52, 1.0, FRESH); check(t == stale, "a really missing hand-off stays blocked")
print("PASS" if not fail else "FAILED %d" % len(fail)); sys.exit(1 if fail else 0)
