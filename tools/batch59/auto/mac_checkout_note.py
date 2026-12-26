#!/usr/bin/env python3
"""mac_checkout_note.py -- a NOTE (never a stop, never an event that blocks a lane) on the Mac loop's checkout.

  mac_checkout_note.py [--checkout DIR] [--ref origin/fidelity-v4] [--state FILE] [--entry a,b,c]

Compares batch59_mac.sh, mac_cook_pak.sh, publish_ready.sh and the scripts they call (found like req_sums.py finds a release) in the checkout's WORKING TREE with the
tip, by git blob.  READ ONLY: only `git ls-tree / show / hash-object` run in the checkout (no fetch, no checkout, no index write); the tip is the checkout's own origin ref, so
a checkout that was not fetched compares with the tip it knows (the line says which).  One line:
  NOTE mac-loop checkout <HEAD 12> (tip <ref> <12>): <n> files differ: <names>
--state FILE: print only when the line differs from the one in FILE (one line per state; FILE is written, outside the checkout).
The checkout path is NOT in the repository: --checkout, else MAC_LOOP_CHECKOUT from the environment, else from <local dir>/mac_checkout.env (key=value), where the local dir is
$MAPPORT_LOCAL or ~/.config/ut4-map-converter/local.  Exit 0 always (a note); 2 when no checkout is known.
"""
import argparse, os, subprocess, sys, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import req_sums

ENTRY = ("batch59_mac.sh", "mac_cook_pak.sh", "publish_ready.sh")


def checkout_path(a):
    if a.checkout: return a.checkout
    if os.environ.get("MAC_LOOP_CHECKOUT"): return os.environ["MAC_LOOP_CHECKOUT"]
    d = os.environ.get("MAPPORT_LOCAL") or os.path.expanduser("~/.config/ut4-map-converter/local")
    try:
        for l in open(os.path.join(d, "mac_checkout.env")):
            if l.startswith("MAC_LOOP_CHECKOUT="): return l.split("=", 1)[1].strip().strip("\"'")
    except OSError: pass
    return None


def blob(path):
    try: d = open(path, "rb").read()
    except OSError: return None
    return hashlib.sha1(b"blob %d\0" % len(d) + d).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--checkout"); ap.add_argument("--ref", default="origin/fidelity-v4"); ap.add_argument("--state"); ap.add_argument("--entry", default=",".join(ENTRY))
    a = ap.parse_args(argv); co = checkout_path(a)
    if not co or not os.path.isdir(co):
        print("NOTE mac-loop checkout unknown: no path (MAC_LOOP_CHECKOUT)"); return 2
    git = lambda *x: subprocess.run(["git", "-C", co] + list(x), capture_output=True, text=True).stdout.strip()
    head = git("rev-parse", "--short=12", "HEAD"); tip = git("rev-parse", "--short=12", a.ref)
    if not tip:
        print("NOTE mac-loop checkout %s: the tip %s is not known in it" % (head, a.ref)); return 0
    files = req_sums.release_set(co, tip, entry=tuple(a.entry.split(",")))
    names = []
    for p in sorted(files):
        have = blob(os.path.join(co, p))
        want = hashlib.sha1(b"blob %d\0" % len(files[p]) + files[p]).hexdigest()
        if have is None: names.append(p + " (missing)")
        elif have != want: names.append(p)
    line = "NOTE mac-loop checkout %s (tip %s %s): %d files differ%s" % (head, a.ref, tip, len(names), (": " + ", ".join(names)) if names else "")
    if len(line) > 300: line = line[:290].rsplit(",", 1)[0] + ", ..."
    if a.state:
        try: old = open(a.state).read().strip()
        except OSError: old = None
        if old == line: return 0
        with open(a.state, "w") as f: f.write(line + "\n")
    print(line); return 0


if __name__ == "__main__":
    sys.exit(main())
