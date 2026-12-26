import sys
import hull_env as he
ok = bad = 0
def check(n, c):
    global ok, bad
    print(("PASS " if c else "FAIL ") + n); ok += bool(c); bad += (not c)
# a wedge: ramp from z=0 at y=-100 up to z=100 at y=100, x -50..50, bottom at z=-20
wedge = [(-50, -100, -20), (50, -100, -20), (-50, 100, -20), (50, 100, -20), (-50, -100, 0), (50, -100, 0), (-50, 100, 100), (50, 100, 100)]
check("ramp height in the middle is 50", abs(he.top_z([wedge], 0, 0) - 50.0) < 0.01)
check("ramp height at the top edge is 100", abs(he.top_z([wedge], 0, 99.9) - 100.0) < 0.2)
check("outside the hull: None", he.top_z([wedge], 500, 0) is None)
ident = lambda z: z
check("pawn on the author's envelope = authentic", he.authentic([wedge], (0, 0), ident, 50.0 + 3))
check("pawn 30 uu above the envelope = not authentic", not he.authentic([wedge], (0, 0), ident, 80.0))
shifted = [(x, y, z + 40) for x, y, z in wedge]       # a hull put at the wrong place: the engine rides ITS height, the file says 50
check("counter-case: hull at the wrong place (+40) still fails", not he.authentic([wedge], (0, 0), ident, he.top_z([shifted], 0, 0)))
scaled = [(x, y, z * 2) for x, y, z in wedge]          # wrong scale
check("counter-case: hull at the wrong scale (z x2) still fails", not he.authentic([wedge], (0, 0), ident, he.top_z([scaled], 0, 0)))
check("two hulls: the higher one counts", abs(he.top_z([wedge, [(x, y, z + 10) for x, y, z in wedge]], 0, 0) - 60.0) < 0.01)
print("%d passed, %d failed" % (ok, bad)); sys.exit(1 if bad else 0)
