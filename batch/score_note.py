#!/usr/bin/env python3
"""score_note.py <Map> <label> <pak sha256> <text> [--file-only]      (runs ON the build host, in the converter's env;
the check loops feed it over stdin: `python3 - <args> < score_note.py`)

Bot-match result of a check loop, report-only mode (batch59_check.sh, SCORECHECK_HOLD=0).

1. batch59/botmatch/<Map> = "<utc>\t<label>\t<pak sha256>\t<text>" (one line; replaced atomically): the latest
   bot-match verdict of the map and the pak it was played on.  A later check of the SAME pak by a loop that cannot run
   the match (SCORECHECK=defer) takes its note from here instead of queueing the map again.
2. Unless --file-only: the text is put into the map's READY record as a note, and nothing else changes.  It goes through
   ready_record.py's own --note path (a plain call: no --from-checker, no --hold, no --fail), with the record's own
   mapsrc / origin / host / checked platforms, and the other parts of the old note kept (only an older "bot match..."
   part is replaced).  The record is left alone - the result stays in the botmatch file - when
     * there is no record, or it is not `ready` (a pending / failed record keeps its reason; the next check that turns
       it ready reads the botmatch file),
     * its Linux pak is not the one the match was played on (the map was rebuilt since: it will be checked again),
     * claims/<Map>/hold exists (ready_record.py would turn the ready record pending: not this script's decision).
   After the call status, pak hashes and the dark acceptance must be what they were; if not, the old record is put back.
Prints one line: "botmatch: <what happened>".  Exit 0 unless the arguments are wrong.
Env: MAPPORT_WORK (as ready_record.py); SCORE_NOTE_RR = path of ready_record.py (default: next to the converter's
mapport_env, i.e. ./ut4-map-converter/ready_record.py under the current directory).
"""
import json, os, subprocess, sys, time


def merge_note(old, text):
    """old note with every 'bot match...' part dropped, the new text appended before a trailing 'checked with client' part"""
    parts = [p for p in (old or "").split("; ") if p and not p.startswith("bot match")]
    tail = [p for p in parts if p.startswith("checked with client")]
    head = [p for p in parts if not p.startswith("checked with client")]
    return "; ".join(head + [text] + tail)


def main(argv):
    file_only = "--file-only" in argv; argv = [x for x in argv if x != "--file-only"]
    if len(argv) != 4:
        print(__doc__); return 2
    M, label, sha, text = argv
    text = " ".join(text.replace("\t", " ").replace("'", "").split())[:400]
    W = os.environ.get("MAPPORT_WORK", os.path.join(os.environ.get("MAPPORT_DATA", "/path/to/data"), "work-mapport"))
    bd = os.path.join(W, "batch59", "botmatch"); os.makedirs(bd, exist_ok=True)
    tmp = os.path.join(bd, ".%s.%d" % (M, os.getpid()))
    with open(tmp, "w") as f:
        f.write("%s\t%s\t%s\t%s\n" % (time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), label, sha, text))
    os.replace(tmp, os.path.join(bd, M))
    if file_only:
        print("botmatch: file written"); return 0
    rp = os.path.join(W, "ready", M + ".json")
    try:
        raw = open(rp, "rb").read(); old = json.loads(raw)
    except Exception:
        print("botmatch: file written; no record"); return 0
    if old.get("status") != "ready":
        print("botmatch: file written; record is %s, left alone" % old.get("status")); return 0
    lin = (old.get("paks") or {}).get("linux") or {}
    if lin.get("sha256") != sha:
        print("botmatch: file written; the record's Linux pak is another build (%s), left alone" % str(lin.get("sha256"))[:12]); return 0
    if os.path.exists(os.path.join(W, "batch59", "claims", M, "hold")):
        print("botmatch: file written; the map has a hold file, record left alone"); return 0
    note = merge_note(old.get("notes"), text)
    rr = os.environ.get("SCORE_NOTE_RR", os.path.join("ut4-map-converter", "ready_record.py"))
    cmd = [sys.executable, rr, M, "--origin", old.get("origin") or "mapsrc", "--note", note,
           "--checked", ",".join(sorted(p for p, v in (old.get("paks") or {}).items() if v.get("client_checked")))]
    if old.get("host"): cmd += ["--host", old["host"]]
    if old.get("mapsrc"): cmd += ["--mapsrc", os.path.dirname(old["mapsrc"])]
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try: new = json.load(open(rp))
    except Exception: new = {}
    key = lambda j: (j.get("status"), j.get("accepted_dark"), sorted((p, v.get("sha256"), v.get("client_checked")) for p, v in (j.get("paks") or {}).items()))
    if r.returncode != 0 or key(new) != key(old) or new.get("notes") != note:
        with open(rp + ".botnote.tmp", "wb") as f: f.write(raw)
        os.replace(rp + ".botnote.tmp", rp)
        print("botmatch: file written; record PUT BACK unchanged (the note call changed more than the note: rc=%s %s)" % (r.returncode, (r.stdout or "").strip()[-160:])); return 0
    print("botmatch: file written; record note updated"); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
