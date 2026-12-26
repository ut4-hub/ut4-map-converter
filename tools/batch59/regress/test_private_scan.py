#!/usr/bin/env python3
"""test_private_scan.py - private_scan.py on synthetic data: generic patterns, placeholders allowed, names from a local file, the pre-push rules (tip files,
added lines, messages; a push that only removes such lines passes).  Level A.  The fake values are assembled at run time: this file names nothing real."""
import os, subprocess, sys, tempfile, shutil
HERE = os.path.dirname(os.path.abspath(__file__)); SCAN = os.path.join(HERE, "private_scan.py")
IP = "192." + "168." + "7.9"; HOME = "/ho" + "me/" + "zed"; MAC = "/Us" + "ers/" + "zed"; NAME = "zebrahost" + "7"; USR = "zedd" + "ie"
fails = []
def check(n, c):
    if not c: fails.append(n)
def run(args, inp="", env=None, cwd=None):
    e = dict(os.environ); e.pop("MAPPORT_LOCAL", None); e["UT4MC_LOCAL"] = "/nonexistent"; e["HOME"] = "/nonexistent"; e.update(env or {})
    p = subprocess.run([sys.executable, SCAN] + args, input=inp, capture_output=True, text=True, env=e, cwd=cwd); return p.returncode, p.stdout + p.stderr
def git(cwd, *a):
    return subprocess.run(["git"] + list(a), cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()

# generic
for bad in (IP, "ssh me@" + IP, HOME + "/x", MAC + "/y", "10." + "0.0.5", "172." + "20.1.1", "100." + "64.0.1", "C:\\Us" + "ers\\" + "zed\\a", "z.ed@" + "gma" + "il.com"):
    rc, o = run(["--stdin", "t"], bad); check("generic refuses: " + bad[:6], rc == 1)
for ok in ("/home/user/x", "run s%d/home/queue/q", "/Users/<name>/x", "/home/ut/x", "/home/$USER/x", "version 10.0.1", "1.10.2.3", "8.8.8.8", "1+z@users.noreply.github.com", "user@host-a", "/path/to/work"):
    rc, o = run(["--stdin", "t"], ok); check("generic allows: " + ok, rc == 0)
rc, o = run(["--stdin", "t"], "x " + IP); check("the output never contains the matched value", IP not in o)
# local file
L = tempfile.mkdtemp(); open(os.path.join(L, "hosts.local.env"), "w").write("ID_BATCH=%s\nSSH_BATCH=%s@%s\nPRIVATE_PATHS=\"/mnt/zz\"\nPRIVATE_USERS=\"%s\"\n" % (NAME, USR, "h.invalid", USR))
for bad in ("the " + NAME + " box", "a-" + NAME + "-b", USR + "@somewhere", "/mnt/zz/data", "H.INVALID"):
    rc, o = run(["--stdin", "t"], bad, {"UT4MC_LOCAL": L}); check("local refuses: " + bad, rc == 1)
rc, o = run(["--stdin", "t"], "pick a map; user@host-a", {"UT4MC_LOCAL": L}); check("local allows neutral text", rc == 0)
# repo
R = tempfile.mkdtemp(); git(R, "init", "-q", "-b", "main"); git(R, "config", "user.email", "t@t.invalid"); git(R, "config", "user.name", "itpick")
def commit(files, msg="c"):
    for k, v in files.items(): open(os.path.join(R, k), "w").write(v)
    git(R, "add", "-A"); git(R, "commit", "-qm", msg); return git(R, "rev-parse", "HEAD")
Z = "0" * 40
c0 = commit({"a.txt": "clean\n"})
rc, o = run(["--tree", "--root", R]); check("--tree clean", rc == 0)
c1 = commit({"a.txt": "clean\nhost " + IP + "\nsecond " + IP + "\n"}, "adds")
rc, o = run(["--tree", "--root", R]); check("--tree finds a tracked file", rc == 1 and "a.txt" in o)
push = lambda l, r, env=None: run(["--pre-push"], "refs/heads/x %s refs/heads/x %s\n" % (l, r), env, cwd=R)
rc, o = push(c1, c0); check("push adding a violation refused", rc == 1 and IP not in o)
c2 = commit({"a.txt": "clean\nhost " + IP + "\n"}, "removes one")
rc, o = push(c2, c1); check("push that only removes such lines passes", rc == 0)
rc, o = push(c2, c1, {"PRIVATE_SCAN_STRICT": "1"}); check("strict: the tip's remaining violation refuses", rc == 1)
c3 = commit({"a.txt": "clean\n"}, "cleans")
rc, o = push(c3, c2); check("push that cleans the tip passes", rc == 0)
c4 = commit({"b.txt": "ok\n"}, "message mentions " + HOME + "/q")
rc, o = push(c4, c3); check("a private value in a commit message refuses", rc == 1 and "message" in o)
git(R, "config", "user.name", "Real Name"); c5 = commit({"b.txt": "ok 2\n"}, "clean text"); git(R, "config", "user.name", "itpick")
rc, o = push(c5, c4); check("a commit with another author name refuses, and the name is not printed", rc == 1 and "author name" in o and "Real Name" not in o)
c5 = commit({"b.txt": "tmp " + IP + "\n"}, "adds then")
c6 = commit({"b.txt": "ok\n"}, "removes it again")
rc, o = push(c6, c3); check("added in one pushed commit, removed in the next: still refused (history is public)", rc == 1)
rc, o = push(c6, Z); check("a new branch is checked in full", rc == 1)
shutil.rmtree(R); shutil.rmtree(L)
for f in fails: print("FAIL", f)
print("%s: %d failed" % ("test_private_scan", len(fails))); sys.exit(1 if fails else 0)
