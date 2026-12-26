#!/usr/bin/env python3
"""deathprobe.py PAK MAP --image IMG [--bots 8] [--secs 600] --out DIR [--header "getall X Y;getall ..."]
One match with a dense pawn sampler: every `--every` frames the positions of all pawns and the death counters, so that the place of every death (the last position of a
pawn that vanished) can be read from the log, plus a header of getall commands for the kill volumes of the level (set with --header).  Output: DIR/<map>.log and
DIR/<map>.deaths.tsv (time, bot, last position, z against KillZ).  Read-only: it only runs the server container (no network) and reads its log."""
import argparse, os, re, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import headless as H, analysis

DENSE = ["UTCarriedObject HoldingPawn", "CapsuleComponent RelativeLocation"]       # the command line is limited (headless.MAX_CMDLINE): two commands per sample, about 160 samples per run


def exec_cmds(secs, fps, start_frame, every, header):
    total = secs * fps
    c = ["50:set UTGameMode AutoRestartTime 1000000", "%d:set UTGameMode bDelayedStart False" % start_frame]
    c += ["%d:getall %s" % (280 + i, h) for i, h in enumerate(["UTWorldSettings KillZ"] + header)]
    f = 400
    while f + len(DENSE) < total - 20:
        c += ["%d:getall %s" % (f + i, g) for i, g in enumerate(DENSE)]
        f += every
    return ",".join(c)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("pak"); ap.add_argument("map"); ap.add_argument("--image", required=True)
    ap.add_argument("--bots", type=int, default=8); ap.add_argument("--secs", type=int, default=600); ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--start-frame", type=int, default=60); ap.add_argument("--every", type=int, default=0, help="frames between samples (default: as dense as the command line allows)")
    ap.add_argument("--header", default=""); ap.add_argument("--out", required=True); ap.add_argument("--mem", default="3g"); ap.add_argument("--name", default="")
    a = ap.parse_args(); H.need_image(a.image); os.makedirs(a.out, exist_ok=True)
    url = H.umap_url(a.pak) or "/Game/RecoveredMaps/" + a.map
    if not a.every: a.every = max(30, (a.secs * a.fps - 450) // 160)
    args = H.server_args(url, "FlagRun", a.secs, a.bots, a.fps, a.start_frame)
    args = [("-csvExecCmds=" + exec_cmds(a.secs, a.fps, a.start_frame, a.every, [h for h in a.header.split(";") if h.strip()])) if x.startswith("-csvExecCmds=") else x for x in args]
    log = os.path.join(a.out, a.map + ".log"); name = a.name or "ut4hl-dp-" + re.sub(r"[^A-Za-z0-9_.-]", "_", a.map)
    cmd = ["docker", "run", "--rm", "--name", name, "--network", "none", "--memory", a.mem, "--cpus", "1", "--cpu-shares", "128",
           "-v", "%s:%s/%s-Recovered-LinuxNoEditor.pak:ro" % (os.path.abspath(a.pak), H.PAKDIR, a.map), "--entrypoint", H.SERVER, a.image] + args
    with open(log, "w") as f: rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=3000).returncode
    deaths(log, os.path.join(a.out, a.map + ".deaths.tsv"), a.fps); print("rc", rc, log)


def deaths(log, out, fps=30):
    lines = open(log, errors="replace").read().splitlines()
    p = analysis.parse(lines, fps); kz = p["killz"]; S = p["samples"]
    last = {}; rows = []
    for i, s in enumerate(S):
        gone = [pw for pw in last if pw not in s["pos"]]          # a pawn that was sampled before and is not any more: it died (or was destroyed) in between
        for pw in gone:
            j, xyz = last.pop(pw)
            rows.append((S[j]["t"], s["t"], pw, xyz))
        for pw, xyz in s["pos"].items(): last[pw] = (i, xyz)
    with open(out, "w") as f:
        f.write("last_seen_s\tgone_by_s\tpawn\tx\ty\tz\tkillz\tbelow_killz\n")
        for t0, t1, pw, (x, y, z) in rows:
            f.write("%.1f\t%.1f\t%s\t%.0f\t%.0f\t%.0f\t%s\t%s\n" % (t0, t1, pw, x, y, z, kz, "yes" if kz is not None and z < kz + 600 else "no"))
    return rows


if __name__ == "__main__":
    main()
