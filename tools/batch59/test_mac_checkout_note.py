#!/usr/bin/env python3
"""test_mac_checkout_note.py: mac_checkout_note.py on a throw-away repository: same = 0 files, a changed or missing file is named (also what a script calls), one line per state, and the checkout is not written to."""
import os, subprocess, sys, tempfile, hashlib
HERE = os.path.dirname(os.path.abspath(__file__)); N = os.path.join(HERE, "auto", "mac_checkout_note.py"); fail = 0
def ok(c, m):
    global fail; print(("ok   " if c else "FAIL ") + m); fail += 0 if c else 1
def run(*a): return subprocess.run([sys.executable, N] + list(a), capture_output=True, text=True)
def sh(d, c): subprocess.run(c, shell=True, cwd=d, check=True, capture_output=True)
d = tempfile.mkdtemp(); env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null")
sh(d, "git init -q && git config user.email t@t && git config user.name t && printf '#!/bin/sh\\nbash helper.sh; python3 pubhelp.py\\n' > batch59_mac.sh && echo 'echo c' > mac_cook_pak.sh && echo 'echo p' > publish_ready.sh && echo 'echo h' > helper.sh && echo 'x=1' > pubhelp.py && echo 'unrelated' > other.sh && git add -A && git commit -qm c1 && git update-ref refs/remotes/origin/fidelity-v4 HEAD")
r = run("--checkout", d); ok(r.returncode == 0 and " 0 files differ" in r.stdout and r.stdout.startswith("NOTE mac-loop checkout "), "same: 0 files differ")
open(os.path.join(d, "helper.sh"), "w").write("echo hand edit\n"); r = run("--checkout", d); ok("1 files differ: helper.sh" in r.stdout, "a called script that differs is named: " + r.stdout.strip()[-40:])
open(os.path.join(d, "other.sh"), "w").write("changed\n"); r = run("--checkout", d); ok("other.sh" not in r.stdout, "a script nothing of the Mac loop calls is not looked at")
os.remove(os.path.join(d, "pubhelp.py")); r = run("--checkout", d); ok("pubhelp.py (missing)" in r.stdout and "2 files differ" in r.stdout, "a missing file is named")
sh(d, "git checkout -q -- helper.sh pubhelp.py")
sh(d, "echo 'echo newer' > helper.sh && git commit -qam c2 && git update-ref refs/remotes/origin/fidelity-v4 HEAD && git checkout -q HEAD~1"); r = run("--checkout", d); ok("1 files differ: helper.sh" in r.stdout, "a checkout behind the tip it knows: the file is named")
st = os.path.join(d, "..", "state-" + os.path.basename(d)); r1 = run("--checkout", d, "--state", st); r2 = run("--checkout", d, "--state", st); ok(r1.stdout and not r2.stdout, "--state: the same state prints once")
def snap():
    out = []
    for r, ds, fs in os.walk(d):
        for f in fs: out.append((os.path.join(r, f), os.stat(os.path.join(r, f)).st_mtime_ns))
    return sorted(out)
subprocess.run("git status --porcelain=v1", shell=True, cwd=d, capture_output=True)      # settle the index once
before = snap(); run("--checkout", d); run("--checkout", d, "--state", st); after = snap()
ok(before == after, "the checkout is not written to (no file in it, .git included, changes its time)")
r = run("--checkout", "/nonexistent-dir"); ok(r.returncode == 2 and "unknown" in r.stdout, "no checkout: a NOTE, rc 2")
print("%d failed" % fail); sys.exit(1 if fail else 0)
