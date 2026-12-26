"""handoff_clear.py -- the build findings of a map may carry "HANDOFF-CHECK FAIL ..." (the job's own staging failed, e.g. an old script copy) and the record's reason
"HANDOFF: ...".  Both are text written once.  A later staging (by hand, by the retry) does not clear them, so a reviewer kept stopping at a hand-off that was right.
clear(text, hand-off folder, level sha of the Linux pak or "-", mtime of the pak) -> (text without the HANDOFF parts, note), but ONLY when handoff_fresh.sh says OK for exactly
that pak; any other finding in the text stays.  A refusal or a missing folder leaves the text as it is."""
import os, re, subprocess

PART = re.compile(r"(^|; ?)(HANDOFF-CHECK FAIL|HANDOFF:)[^;\n]*")

def has(text):
    return bool(PART.search(text or ""))

def clear(text, folder, level, mtime, fresh):
    """fresh = path of handoff_fresh.sh"""
    if not has(text): return text, ""
    if not os.path.isdir(folder) or not os.path.exists(fresh): return text, ""
    try:
        r = subprocess.run(["bash", fresh, folder, level or "-", str(int(mtime)) if mtime else "-"], capture_output=True, text=True, timeout=60)
    except Exception:
        return text, ""
    if r.returncode != 0: return text, ""
    out = PART.sub("", text).strip("; \n")
    return out, "hand-off checked now: " + r.stdout.strip()[:160]
