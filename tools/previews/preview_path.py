#!/usr/bin/env python3
"""Camera path of a preview clip, from a short bot match in the cooked map itself.

  preview_path.py probe-cmds                      the console commands of the probe run (stdout)
  preview_path.py path <probe.log> <Map> <out>    the camera poses -> console commands of the record run

The probe samples every capsule while bots play.  Where a bot walked, the camera can fly: the
tracks are joined into a graph and the flight follows it (flag to delivery point in Blitz, base to
base in CTF, the longest route in the other modes), so no clip goes through a wall.  A map whose
bots do not move gets slow pans at the objectives and player starts instead.
`path` prints one line "frames=N shots=M mode=route|pans" and writes the command string to <out>.
"""
import heapq, math, re, sys

PROBE_FIRST, PROBE_STEP, PROBE_N = 600, 9, 240
FPS, WARM, SHOT_STEP, SETTLE_CUT, RES = 15, 600, 8, 40, "960x540"


def probe_cmds():
    c = ["30:ke * StartMatch", "%d:getall SceneComponent RelativeLocation" % (PROBE_FIRST - 20)]
    c += ["%d:getall CapsuleComponent RelativeLocation" % (PROBE_FIRST + i * PROBE_STEP) for i in range(PROBE_N)]
    return ",".join(c), PROBE_FIRST + PROBE_N * PROBE_STEP + 20


VEC = re.compile(r"PersistentLevel\.([^.\s]+)\.([^.\s]+)\.RelativeLocation = \(X=([-\d.]+),Y=([-\d.]+),Z=([-\d.]+)\)")


def read_probe(path, mapname):
    """-> (samples: list of {pawn: xyz}, actors: {actor: xyz of its root}, starts)"""
    samples, actors, starts, cur = [], {}, [], None
    own = "/%s.%s:" % (mapname, mapname)
    for line in open(path, errors="replace"):
        if "CsvExecCommand : getall CapsuleComponent" in line:
            cur = {}
            samples.append(cur)
            continue
        if "CsvExecCommand : getall SceneComponent" in line:
            cur = None
            continue
        if own not in line:
            continue
        m = VEC.search(line)
        if not m:
            continue
        actor, comp = m.group(1), m.group(2)
        p = (float(m.group(3)), float(m.group(4)), float(m.group(5)))
        if "Character" in actor and comp == "CollisionCylinder":
            if cur is not None:
                cur[actor] = p
        elif re.search(r"FlagSpawner|DeliveryPoint|FlagBase", actor):
            # the root component carries the world position; the others are small offsets from it
            if actor not in actors or abs(p[0]) + abs(p[1]) > abs(actors[actor][0]) + abs(actors[actor][1]):
                actors[actor] = p
        elif "PlayerStart" in actor and comp in ("CollisionCapsule", "CollisionCylinder"):
            if p not in starts:
                starts.append(p)
    return samples, actors, starts


def dist(a, b):
    return math.dist(a, b)


def graph(samples):
    nodes, grid, edges = [], {}, []

    def node(p):
        k = (int(p[0] // 130), int(p[1] // 130), int(p[2] // 90))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for i in grid.get((k[0] + dx, k[1] + dy, k[2] + dz), ()):
                        q = nodes[i]
                        if math.hypot(q[0] - p[0], q[1] - p[1]) < 120 and abs(q[2] - p[2]) < 80:
                            return i
        nodes.append(p)
        edges.append({})
        grid.setdefault(k, []).append(len(nodes) - 1)
        return len(nodes) - 1

    def link(a, b, cost):
        if a != b and cost < edges[a].get(b, 1e18):
            edges[a][b] = cost

    prev = {}
    for s in samples:
        now = {}
        for pawn, p in s.items():
            i = node(p)
            now[pawn] = (i, p)
            if pawn in prev:
                j, q = prev[pawn]
                d = dist(p, q)
                if d < 500:
                    link(j, i, d)
                    link(i, j, d)
                elif d < 1500:          # jump pad, lift, fall: one way, and only where nothing else leads
                    link(j, i, d * 3)
        prev = now
    for i, p in enumerate(nodes):       # join tracks of different bots that pass each other
        k = (int(p[0] // 130), int(p[1] // 130), int(p[2] // 90))
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                for dz in (-1, 0, 1):
                    for j in grid.get((k[0] + dx, k[1] + dy, k[2] + dz), ()):
                        q = nodes[j]
                        if math.hypot(q[0] - p[0], q[1] - p[1]) < 220 and abs(q[2] - p[2]) < 60:
                            link(i, j, dist(p, q) * 1.2)
    return nodes, edges


def dijkstra(edges, src):
    D, P, h = {src: 0.0}, {}, [(0.0, src)]
    while h:
        d, i = heapq.heappop(h)
        if d > D[i]:
            continue
        for j, c in edges[i].items():
            if d + c < D.get(j, 1e18):
                D[j], P[j] = d + c, i
                heapq.heappush(h, (d + c, j))
    return D, P


def trace(P, src, dst):
    out = [dst]
    while out[-1] != src:
        out.append(P[out[-1]])
    return out[::-1]


def length(pts):
    return sum(dist(a, b) for a, b in zip(pts, pts[1:]))


def objectives(actors, mapname):
    """-> (start xyz or None, goal xyz or None)"""
    def pick(rx):
        return [p for a, p in sorted(actors.items()) if re.search(rx, a) and "Icon" not in a and abs(p[0]) + abs(p[1]) + abs(p[2]) > 1]
    if mapname.startswith("FR-"):
        spawn, deliv = pick("FlagSpawner"), pick("DeliveryPoint")
        if spawn:
            return spawn[0], max(deliv, key=lambda p: dist(p, spawn[0])) if deliv else None
    bases = pick("FlagBase")
    if len(bases) >= 2:
        a = bases[0]
        return a, max(bases, key=lambda p: dist(p, a))
    return None, None


def route(nodes, edges, start, goal):
    """the route the camera follows, as a list of points"""
    if len(nodes) < 20:
        return []
    near = lambda p: min(range(len(nodes)), key=lambda i: dist(nodes[i], p))
    if start is not None and goal is not None:
        s = near(start)
        D, P = dijkstra(edges, s)
        g = min(D, key=lambda i: (dist(nodes[i], goal), D[i]))
        pts = [nodes[i] for i in trace(P, s, g)]
        if length(pts) > 3000 and dist(nodes[s], start) < 1200:
            return pts
    # no usable objective route: the longest of a few shortest paths across the tracks
    best = []
    seed = max(range(len(nodes)), key=lambda i: len(edges[i]))
    for _ in range(4):
        D, P = dijkstra(edges, seed)
        far = max(D, key=D.get)
        pts = [nodes[i] for i in trace(P, seed, far)]
        if length(pts) > length(best):
            best = pts
        seed = far
    return best


def resample(pts, step=50.0):
    out, carry = [pts[0]], 0.0
    for a, b in zip(pts, pts[1:]):
        d = dist(a, b)
        t = step - carry
        while t <= d:
            out.append(tuple(a[k] + (b[k] - a[k]) * t / d for k in range(3)))
            t += step
        carry = (carry + d) % step
    out.append(pts[-1])
    return out


def smooth(seq, half):
    out = []
    for i in range(len(seq)):
        h = min(half, i, len(seq) - 1 - i)
        w = seq[i - h:i + h + 1]
        out.append(tuple(sum(p[k] for p in w) / len(w) for k in range(len(seq[0]))))
    return out


def look(frm, to):
    d = [to[k] - frm[k] for k in range(3)]
    return (math.degrees(math.atan2(d[2], math.hypot(d[0], d[1]))), math.degrees(math.atan2(d[1], d[0])))


def segment(line, s0, s1, frames, aim=None, ahead=700.0, step=50.0):
    """frames poses along the smoothed route from arc length s0 to s1; aim = look at this point, else ahead"""
    def at(s):
        x = max(0.0, min(len(line) - 1.001, s / step))
        i = int(x)
        return tuple(line[i][k] + (line[i + 1][k] - line[i][k]) * (x - i) for k in range(3))
    pos, views = [], []
    for f in range(frames):
        u = f / (frames - 1)
        u = 0.5 * u + 0.5 * u * u * (3 - 2 * u)      # gentle ease in and out
        s = s0 + (s1 - s0) * u
        p = at(s)
        p = (p[0], p[1], p[2] + 75.0)
        if aim is not None:
            t = (aim[0], aim[1], aim[2] + 40.0)
        else:
            q = at(s + ahead)
            if dist(q, at(s)) < 200:
                q = at(s - ahead)
                q = tuple(2 * at(s)[k] - q[k] for k in range(3))
            t = (q[0], q[1], q[2] + 40.0)
        pitch, yaw = look(p, t)
        pos.append(p)
        views.append((math.cos(math.radians(yaw)), math.sin(math.radians(yaw)), pitch))
    views = smooth(views, 7)
    return [(p, (max(-30.0, min(18.0, v[2])), math.degrees(math.atan2(v[1], v[0])))) for p, v in zip(pos, views)]


def flight(pts, start, goal, mapname):
    line = resample(pts)
    line = smooth(smooth(line, 5), 5)
    L = (len(line) - 1) * 50.0
    if start is not None and goal is not None and mapname.startswith(("FR-", "CTF-")):
        end_near = dist(line[-1], goal) < 1500
        a = segment(line, min(1100.0, L * 0.3), 300.0, 34, aim=start)       # the flag
        b0 = L * 0.33
        b = segment(line, b0, b0 + min(3200.0, L * 0.34), 38)              # the main route
        c = segment(line, max(L - 2200.0, L * 0.67), L - 250.0, 33, aim=goal if end_near else None)
        return [a, b, c]
    n = min(2400.0, L * 0.3)
    return [segment(line, L * f, L * f + n, 35) for f in (0.03, 0.38, 0.69)]


def pans(points):
    """no usable tracks: stand at up to three places and sweep the view; three sweeps even with fewer places"""
    segs = []
    for n in range(3):
        p, to = points[n % len(points)]
        yaw = (look(p, to)[1] if to is not None else 0.0) + 120.0 * (n // len(points))
        segs.append([((p[0], p[1], p[2] + 60.0), (-6.0, yaw - 40 + 80 * f / 34)) for f in range(35)])
    return segs


def record_cmds(segs):
    # the camera is the player's own pawn (a spectator's view does not follow BugItGo): no damage, no gravity,
    # no weapon or arms in view (inventory discarded, weapon hidden), no HUD. Skeletal meshes stay on:
    # the CTF and Blitz flags and the weapon pickups are skeletal meshes
    c = ["30:ke * StartMatch", "35:ke * SetWeaponHand HAND_Hidden", "300:ke * SetWeaponHand HAND_Hidden",
         "%d:set CharacterMovementComponent GravityScale 0" % (WARM - 110), "%d:ke * DiscardAllInventory" % (WARM - 100), "%d:God" % (WARM - 95),
         "%d:ke * SetWeaponHand HAND_Hidden" % (WARM - 90), "%d:r.MotionBlurQuality 0" % (WARM - 40),
         "%d:ShowFlag.Particles 0" % (WARM - 25), "%d:ShowHUD" % (WARM - 20)]
    # BugItGo teleports the pawn: no teleport effect classes, or its strands stay in front of the camera
    c.append("%d:set UTCharacter TeleportEffect ()" % (WARM - 105))
    f, shots = WARM, 0
    for seg in segs:
        (p, r) = seg[0]
        c.append("%d:BugItGo %.0f %.0f %.0f %.1f %.1f 0" % ((f,) + p + r))
        f += SETTLE_CUT                   # a cut: streaming and exposure settle
        for p, r in seg:
            c.append("%d:BugItGo %.0f %.0f %.0f %.1f %.1f 0" % ((f,) + p + r))
            c.append("%d:HighResShot %s" % (f + 2, RES))
            f += SHOT_STEP
            shots += 1
    return ",".join(c), f + 20, shots


def main():
    if sys.argv[1] == "probe-cmds":
        text, frames = probe_cmds()
        print(frames)
        print(text)
        return
    log, mapname, out = sys.argv[2:5]
    samples, actors, starts = read_probe(log, mapname)
    nodes, edges = graph(samples)
    start, goal = objectives(actors, mapname)
    pts = route(nodes, edges, start, goal)
    if length(pts) >= 2500:
        segs, mode = flight(pts, start, goal, mapname), "route"
    else:
        spots = [p for p in (start, goal) if p is not None]
        others = starts + nodes
        while len(spots) < 3 and others:      # the places farthest from those already picked
            best = max(others, key=lambda s: min([dist(s, q) for q in spots] or [abs(s[0]) + abs(s[1])]))
            if spots and min(dist(best, q) for q in spots) < 600:
                break
            spots.append(best)
        if not spots:
            sys.exit("no objective, start or track found: did the map load? (%d samples, %d actors)" % (len(samples), len(actors)))
        centre = tuple(sum(p[k] for p in spots) / len(spots) for k in range(3))
        segs, mode = pans([(p, centre if dist(p, centre) > 100 else None) for p in spots]), "pans"
    text, frames, shots = record_cmds(segs)
    open(out, "w").write(text)
    print("frames=%d shots=%d mode=%s nodes=%d route=%.0f objectives=%s/%s" % (
        frames, shots, mode, len(nodes), length(pts), "yes" if start else "no", "yes" if goal else "no"))


if __name__ == "__main__":
    main()
