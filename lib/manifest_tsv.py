#!/usr/bin/env python3
"""Download-manifest reader shared by the batch tools.

Two layouts are accepted, parsed BY HEADER NAME when a header row exists:
  UTCC downloader:  name, utcc_id, gametype, author, url, md5_expected, md5_actual, bytes, status, date
  legacy FR list:   contentId, md5, filename            (no header, no status => ok)

  manifest_tsv.py filter <manifest> <pak>...   print the paks whose manifest row has
        status=ok (matched by md5 of the file); rows with another status are written
        to <manifest>.skipped.tsv for review; paks not in the manifest yet are held.
"""
import sys, os, hashlib
UTCC_COLS = ["name", "utcc_id", "gametype", "author", "url", "md5_expected", "md5_actual", "bytes", "status", "date"]

def load(path):
    """-> {md5: row dict} with keys utcc_id, author, gametype, url, status, name"""
    out = {}
    if not path or not os.path.exists(path):
        return out
    rows = [l.rstrip("\n").split("\t") for l in open(path, encoding="utf-8", errors="replace") if l.strip()]
    if not rows:
        return out
    head = [c.strip().lower() for c in rows[0]]
    if "utcc_id" in head or "md5_actual" in head or "status" in head:
        cols, rows = head, rows[1:]
    elif len(rows[0]) >= 9:
        cols = UTCC_COLS
    else:
        cols = ["utcc_id", "md5_actual", "name"]
    for r in rows:
        d = {cols[i]: r[i].strip() for i in range(min(len(cols), len(r)))}
        md5 = (d.get("md5_actual") or d.get("md5") or d.get("md5_expected") or "").lower()
        if not md5:
            continue
        d.setdefault("status", "ok")
        if d.get("utcc_id") and not d.get("url"):
            d["url"] = "https://utcustomcontent.com/map/%s" % d["utcc_id"]
        out[md5] = d
    return out

def md5_file(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "filter":
        man = load(sys.argv[2])
        skipped = []
        for pak in sys.argv[3:]:
            try:
                row = man.get(md5_file(pak))
            except OSError:
                continue
            if row is None:
                sys.stderr.write("hold (not in manifest yet): %s\n" % os.path.basename(pak))
            elif row.get("status", "ok").lower() == "ok":
                print(pak)
            else:
                skipped.append("%s\t%s\t%s" % (os.path.basename(pak), row.get("status"), row.get("utcc_id", "")))
        if skipped:
            sk = sys.argv[2] + ".skipped.tsv"
            have = set(open(sk).read().splitlines()) if os.path.exists(sk) else set()
            with open(sk, "a") as f:
                for s in skipped:
                    if s not in have:
                        f.write(s + "\n")
            sys.stderr.write("skipped %d paks with a non-ok manifest status (see %s)\n" % (len(skipped), sk))
