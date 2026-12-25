"""Offline test of uvwarn_check.py:  python3 test_uvwarn_check.py [FR-CWLv9d_lightmass.log of the 02:37Z 12-25 bake]

The FR-CWLv9d case.  The log of the bake BEFORE the regression (2 wrapping + 17 overlapping) was overwritten, so the
"before" is SYNTHESISED: its totals are the recorded ones, the per-mesh split of the 13 overlapping warnings that are
not CWLDoor_Blue's is invented (meshes that no longer warn).  The "after" is the real log when its path is given,
otherwise the same counts written out as log lines.
"""
import sys, os, tempfile
import uvwarn_check as uc

def lines(c):
    return "".join("LightingResults: Warning: %s.%s Object has %s UVs.\n" % (k, k.rsplit("/", 1)[-1], w) * n for k, (a, b) in c.items() for w, n in (("wrapping", a), ("overlapping", b)))
BEFORE = {"/Game/RecoveredMaps/CollFix/SM_MERGED_RedSideBox": [2, 0], "/Game/RestrictedAssets/CWL/CWLDoor_Blue_N": [0, 4],
          "/Game/RestrictedAssets/Environments/Outside/Meshes/Rocks/Pebbles/Pebbles_01_pblUV001": [0, 9], "/Game/RestrictedAssets/Environments/Tuba/Meshes/SM_Tuba_FireCage": [0, 4]}
AFTER = {"/Game/RecoveredMaps/CollFix/SM_MERGED_RedSideBox": [2, 0], "/Game/RestrictedAssets/CWL/CWLDoor_Blue_N": [0, 4],
         "/Game/RestrictedAssets/CWL/CWLwoodpillar_2016-03-06-10-47-38_N": [0, 129], "/Game/RestrictedAssets/CWL/CWLbridge2_N": [0, 9]}
text = open(sys.argv[1], encoding="utf-8", errors="replace").read() if len(sys.argv) > 1 else "noise\n" + lines(AFTER) + "LogInit: Display: x\n"
after = uc.counts(text)
assert after == AFTER, after
assert sum(v[0] for v in after.values()) == 2 and sum(v[1] for v in after.values()) == 142
before = uc.counts(lines(BEFORE)); assert sum(v[1] for v in before.values()) == 17
d = tempfile.mkdtemp(); p = os.path.join(d, "a.tsv"); uc.write_tsv(after, p); assert uc.read_tsv(p) == after

bad, line = uc.compare(before, after); print(line)
assert bad and line.startswith("BAKE-CHECK FAIL UV-REGRESSION total 19 -> 144 (+125): CWLwoodpillar_2016-03-06-10-47-38_N +129, CWLbridge2_N +9"), line
assert "Door" not in line and len(line) < 300          # unchanged meshes are not named; the check loop cuts the claim text at 300
fixed = {k: v for k, v in after.items() if "woodpillar" not in k and "bridge2" not in k}     # the two meshes repaired
bad, line = uc.compare(after, fixed); print(line); assert not bad and line.startswith("UV-REGRESSION none: total 144 -> 6 (-138)"), line
bad, line = uc.compare(after, before); assert bad and "Pebbles_01_pblUV001 +9" in line, line   # a mesh that gains is named even when the total falls
# the clone and its source are one mesh: a bake that uses X where the last one used X_N has not regressed
sw = {(k[:-2] if k.endswith("_N") else k): v for k, v in after.items()}
bad, line = uc.compare(after, sw); assert not bad, line
# "more than a few": +3 on one mesh passes, +4 fails; the map rule needs more than 10 % AND more than a few
m1 = dict(BEFORE); m1["/Game/A/M1"] = [0, 3]; assert not uc.compare(BEFORE, m1)[0]
m1["/Game/A/M1"] = [0, 4]; bad, line = uc.compare(BEFORE, m1); assert bad and "M1 +4" in line, line
big = {"/Game/A/M%d" % i: [0, 10] for i in range(10)}; up = {k: [0, 11] for k in big}
bad, line = uc.compare(big, up); assert not bad, line                       # 100 -> 110: exactly 10 %, not more
up["/Game/A/M0"] = [0, 13]; bad, line = uc.compare(big, up); print(line); assert bad and "total 100 -> 112" in line and "M0 +3" in line, line
assert not uc.compare({}, {})[0] and not uc.compare({}, {"/Game/A/M1": [0, 3]})[0] and uc.compare({}, {"/Game/A/M1": [0, 4]})[0]
print("uvwarn_check OK (%s)" % ("real 02:37Z log" if len(sys.argv) > 1 else "synthesised after-log"))
