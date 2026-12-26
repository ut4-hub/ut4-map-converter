"""client_log_scan.py <client stdout.log>: what the client's log says that a server cannot see.  Last line:
  CLIENT-LOG OK | CLIENT-LOG WARN grey materials: A, B; errors: LogX: ... (n) | CLIENT-LOG CRASH <line>
Of 98 maps' logs (2026-12-26) 21 had a material whose shaders are not in the pak ("will use default material"); batch59_check.sh knew only the other wording ("Default Material will be used").
IGNORE = lines every map has; they come from the engine, not from a map."""
import collections, re, sys
IGNORE = re.compile(r"LogEnhancedInput: Error: \[(RemoveTagsFrom|AppendTagsTo)InputMode\]|GetLocalBaseFilenameWithPath|LogMaterial: Error: (Loading a material resource None|Tried to access an uncooked shader map)")
CRASH = re.compile(r"Fatal error:|Assertion failed:|Caught signal|Critical error")


def scan(text):
    grey, err = set(), collections.Counter()
    for l in text.splitlines():
        if CRASH.search(l): return "CLIENT-LOG CRASH " + l.strip()[:200]
        m = re.search(r"caching shaders for '([^']*)', will use default material", l)
        if m: grey.add(m[1]); continue
        if re.search(r": Error: |Ensure condition failed", l) and not IGNORE.search(l):
            err[re.sub(r"\d+", "N", re.sub(r"^(\[[^\]]*\])+", "", l)).strip()[:110]] += 1
    w = (["grey materials: " + ", ".join(sorted(grey)[:8])] if grey else []) + (["errors: " + "; ".join("%s (%d)" % e for e in err.most_common(3))] if err else [])
    return "CLIENT-LOG WARN " + "; ".join(w) if w else "CLIENT-LOG OK"


if __name__ == "__main__":
    print(scan(open(sys.argv[1], errors="replace").read()))
