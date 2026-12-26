#!/usr/bin/env python3
"""builtdata_same.py <before> <after>: is the built lighting of a level still the same data?

Every editor save of a level also re-saves its <Map>_BuiltData package: the header (names, hashes, save guid) is written
anew, the lighting payload behind it is not (FR-Loh-IV, 2026-12-25: 134,675,423 bytes identical, first 40 KB rewritten).
So: everything from the end of the header on must be byte-identical, i.e. the files share a suffix that leaves at most
HEAD_MAX bytes (and at most 5 % of the file) uncovered.  Prints "BUILTDATA SAME|CHANGED payload=<bytes> header=<bytes>".
Exit 0 same / 1 changed / 2 unreadable."""
import sys
HEAD_MAX = 512 * 1024
def suffix(a, b, step=1 << 20):
    n, done = min(len(a), len(b)), 0
    while done < n:
        k = min(step, n - done)
        x, y = a[len(a) - done - k:len(a) - done], b[len(b) - done - k:len(b) - done]
        if x != y:
            i = 0
            while x[k - 1 - i] == y[k - 1 - i]: i += 1
            return done + i
        done += k
    return done
def main(p, q):
    try: a, b = open(p, "rb").read(), open(q, "rb").read()
    except OSError as e: print("BUILTDATA UNREADABLE %s" % e); return 2
    s = suffix(a, b); h = max(len(a), len(b)) - s
    ok = len(a) > 0 and h <= HEAD_MAX and h <= 0.05 * max(len(a), len(b))
    print("BUILTDATA %s payload=%d header=%d" % ("SAME" if ok else "CHANGED", s, h)); return 0 if ok else 1
if __name__ == "__main__": sys.exit(main(*sys.argv[1:3]))
