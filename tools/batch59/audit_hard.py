#!/usr/bin/env python3
"""audit_hard.py <selfaudit.json> [accepthard file]
Prints the HARD findings of a map's self-audit that hold the map, one line, '; '-separated; nothing when there are none.
Second line (always): the accepted ones, as a note.
A HARD finding is what the audit itself calls one: 'HARD: UNHANDLED actor class <Class> xN' (a source actor no leg
builds: the actor is NOT in the map) or any other 'HARD: <text>'.  Acceptance is per map and per finding, for cases
somebody looked at: claims/<Map>/accepthard holds lines '<Class or text prefix>: <reason>' ('#' lines ignored)."""
import json, re, sys
def findings(path):
    try: txt = json.dumps(json.load(open(path)))
    except Exception: return None
    out = {}
    for c, n in re.findall(r"UNHANDLED actor class (\S+) x(\d+)", txt): out[c] = "unhandled actor class %s x%s" % (c, n)
    for t in re.findall(r"HARD: (?!UNHANDLED actor class)([^|\"\\]{1,120})", txt): out[t.strip()[:60]] = t.strip()
    return out
def accepted(path):
    acc = {}
    try:
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and ":" in line:
                k, r = line.split(":", 1); acc[k.strip()] = r.strip()
    except Exception: pass
    return acc
if __name__ == "__main__":
    f = findings(sys.argv[1]); acc = accepted(sys.argv[2]) if len(sys.argv) > 2 else {}
    if f is None: print(""); print(""); sys.exit(0)
    hold = [v for k, v in sorted(f.items()) if not any(k.startswith(a) for a in acc)]
    ok = ["%s (%s)" % (k, acc[a]) for k in sorted(f) for a in acc if k.startswith(a)]
    print("; ".join(hold)); print("; ".join(ok))
