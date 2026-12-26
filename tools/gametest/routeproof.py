#!/usr/bin/env python3
"""routeproof.py PAK MAP --image IMG [--bots 2] [--secs 900] [--difficulty 0] --out DIR
An extra proof with its own name, NOT a normal verdict: a match with as few bots as the game allows (default 2, lowest skill), so that there is almost no fight and a
bot that carries the flag can walk the whole route.  A delivery (FlagCaptures +1 with +3 team score and a Held flag just before) = the route works in the pak, the
missing captures of the normal run were the fight.  A carrier that stops is reported with its position (the defect is ours).
Output DIR/<map>.log and DIR/<map>.routeproof.json: verdict ROUTE-OK / ROUTE-STOP (a carrier stands still: its position) / ROUTE-NO-DELIVERY (carriers move, no delivery) / NO-CARRY, captures, deliveries, carrier positions per sample."""
import argparse, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import headless as H, score_steps


def carriers(lines):
    """-> list of (sample index, carrier pawn, (x,y,z) or None, flag state) for every sample in which a flag has a holder"""
    out = []; n = -1; cur = None
    for l in lines:
        if re.search(r"\]0\) UTTeamInfo\S* \S+\.Score = ", l): n += 1; cur = dict(hold=[], pos={}, obj=[])
        if cur is None: continue
        m = re.search(r"\.HoldingPawn = .*PersistentLevel\.(DefaultCharacter_C_\d+)'", l)
        if m: cur["hold"].append(m.group(1))
        m = re.search(r"PersistentLevel\.(DefaultCharacter_C_\d+)\.CollisionCylinder\.RelativeLocation = \(X=([-\d.]+),Y=([-\d.]+),Z=([-\d.]+)\)", l)
        if m: cur["pos"][m.group(1)] = tuple(round(float(x)) for x in m.groups()[1:])
        m = re.search(r"\.ObjectState = (\w+)", l)
        if m: cur["obj"].append(m.group(1))
        if cur["hold"] and (not out or out[-1][0] != n or out[-1][1] != cur["hold"][-1]):
            pass
        cur.setdefault("n", n)
        yield_ = (n, tuple(cur["hold"]), cur["pos"], cur["obj"])
        if out and out[-1][0] == n: out[-1] = yield_
        else: out.append(yield_)
    res = []
    for n, hold, pos, obj in out:
        for h in hold: res.append((n, h, pos.get(h), ",".join(obj)))
    return res


def judge(lines, secs=900):
    st = score_steps.steps(lines); dl = [x for x in st if x["kind"] == "delivery"]
    caps = max([s["caps"] for s in score_steps.samples(lines)] or [0])
    cs = carriers(lines)
    if caps > 0 and dl: v = "ROUTE-OK"
    elif cs: v = "ROUTE-NO-DELIVERY"
    else: v = "NO-CARRY"
    # a stopped carrier: the same pawn at (nearly) the same place in two or more samples in a row
    stops = []
    for a, b in zip(cs, cs[1:]):
        if a[1] == b[1] and a[2] and b[2] and abs(a[2][0] - b[2][0]) < 150 and abs(a[2][1] - b[2][1]) < 150 and abs(a[2][2] - b[2][2]) < 150 and b[0] == a[0] + 1:
            stops.append(dict(pawn=a[1][-10:], sample=a[0], pos=a[2]))
    if v == "ROUTE-NO-DELIVERY" and stops: v = "ROUTE-STOP"
    return dict(verdict=v, captures=caps, deliveries=len(dl), score_steps=[(x["delta"], x["kind"]) for x in st], carrier_samples=[(c[0], c[1][-10:], c[2], c[3]) for c in cs], stopped=stops[:6])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("pak"); ap.add_argument("map"); ap.add_argument("--image", required=True)
    ap.add_argument("--bots", type=int, default=2); ap.add_argument("--secs", type=int, default=900); ap.add_argument("--tag", default=""); ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--difficulty", type=int, default=-1, help="game option Difficulty (0..7); -1 = leave it out"); ap.add_argument("--start-frame", type=int, default=60); ap.add_argument("--out", required=True)
    ap.add_argument("--mem", default="3g"); ap.add_argument("--name", default="")
    a = ap.parse_args(); H.need_image(a.image); os.makedirs(a.out, exist_ok=True)
    url = (H.umap_url(a.pak) or "/Game/RecoveredMaps/" + a.map) + ("?Difficulty=%d" % a.difficulty if a.difficulty >= 0 else "")
    args = H.server_args(url, "FlagRun", a.secs, a.bots, a.fps, a.start_frame)
    tag = a.map + a.tag; log = os.path.join(a.out, tag + ".log"); name = a.name or "ut4hl-rp-" + re.sub(r"[^A-Za-z0-9_.-]", "_", a.map)
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none", "--memory", a.mem, "--cpus", "1", "--cpu-shares", "128",
           "-v", "%s:%s/%s-Recovered-LinuxNoEditor.pak:ro" % (os.path.abspath(a.pak), H.PAKDIR, a.map), "--entrypoint", H.SERVER, a.image] + args
    with open(log, "w") as f: rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=3000).returncode
    r = judge(open(log, errors="replace").read().splitlines(), a.secs); r.update(map=a.map, bots=a.bots, difficulty=a.difficulty, rc=rc, image=a.image)
    json.dump(r, open(os.path.join(a.out, tag + ".routeproof.json"), "w"), indent=1)
    print(a.map, r["verdict"], "captures", r["captures"], "deliveries", r["deliveries"], "stopped", r["stopped"][:2])


if __name__ == "__main__":
    main()
