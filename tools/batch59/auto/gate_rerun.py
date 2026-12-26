#!/usr/bin/env python3
"""gate_rerun.py <Map> [--wait SECONDS]   Step 2 of the loop (runs ON the batch host, next to the gates driver): the gates of the CURRENT pak of a map built off the batch host.

  1. pak = recovered/<Map>/paks/<Map>-Recovered-LinuxNoEditor.pak, level = its .level_sha256.  The hand-off folder (handoff/<Map>/LEVEL_SHA256) must show exactly that level:
     the directory listing is refreshed first and polled up to --wait seconds (default 0); otherwise exit 79 "hand-off not visible", the driver is NOT run (it would judge the old editor tree).
  2. batch59/gate_rerun.tsv (map, pak12, level12, result, summary, date, installed): the same pak and level with a result that judged everything is never run twice; a row whose
     G4/G5 were NOT-JUDGED may be run again, and a run whose summary equals the last row's is not recorded and not installed again (exit 4).
  3. The gates driver ($GR_DRIVER <Map>) writes the gate file ($GR_RESULT, {M} = map).  When G4 or G5 could not verify because assets are missing in the copy and $GR_COMPLETE_CMD
     is set, that command (the cqa and coverage on completed packages) runs once and the driver runs again; the second result is the one that counts.
  4. The file is read, never softened: a FAIL stays FAIL; COULD-NOT-VERIFY on G4/G5 stays NOT-JUDGED (never PASS); a G4/G5 PASS that tested nothing (0/0 nodes: the author's data has no
     path nodes) becomes status NOTHING-TESTED with that text in its detail (release_map's gate check refuses it unless a gate waiver with a written reason is given); the summary and the
     verdict (HELD) are recomputed from the gates when that happens.
  5. Installed into the work dir ($GR_W/<Map>-blitz_gates.json) ONLY when the file's pak_sha256 is this pak's AND its level_sha256 is this pak's level, and no gate is FAIL.  A FAIL file is
     reported with every finding in full and stays in the driver's directory.
Output lines: RESULT <Map> pak <12> level <12>: <verdict> <summary>; one FINDING line per failed/not-judged gate (full text); INSTALLED / NOT INSTALLED.  Exit 0 done, 1 refused, 4 same result, 79 later.
Env: GR_REC, GR_W (work-mapport), GR_HANDOFF, GR_DRIVER (default: gates_driver.sh beside this file), GR_RESULT (default: GD_S/gc/W3-{M}/{M}-blitz_gates.json), GR_COMPLETE_CMD, GR_ROWS."""
import argparse, datetime, hashlib, json, os, shutil, subprocess, sys, time

REC = os.environ.get("GR_REC", "/mnt/nvme/ut4/mapport/recovered"); W = os.environ.get("GR_W", "/mnt/nvme/ut4/mapport/work-mapport")
HO = os.environ.get("GR_HANDOFF", "/mnt/ut4-ddc/handoff"); ROWS = os.environ.get("GR_ROWS", os.path.join(W, "batch59", "gate_rerun.tsv"))


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def handoff_level(m):
    try: subprocess.run(["ls", "-i", HO], capture_output=True, timeout=60)      # refresh the directory listing of the share
    except Exception: pass
    try: return open(os.path.join(HO, m, "LEVEL_SHA256")).read().strip()
    except OSError: return ""


def judged_all(g):
    return not any(str((g["gates"].get(x) or {}).get("status")) in ("COULD-NOT-VERIFY", "NOT-JUDGED") for x in ("G4", "G5"))


def annotate(d):
    """-> (d, changed): G4/G5 COULD-NOT-VERIFY -> NOT-JUDGED text; a PASS that tested nothing -> NOTHING-TESTED.  Never turns anything towards PASS."""
    ch = False
    for x in ("G4", "G5"):
        r = (d.get("gates") or {}).get(x)
        if not r: continue
        ev = r.get("evidence") or {}; st = str(r.get("status"))
        zero = any(str(ev.get(k, "")).split("/")[0:1] == ["0"] and str(ev.get(k, "")).endswith("/0") for k in ("nodes_nofloor", "reach_fail"))
        if st == "PASS" and zero:
            r["status"] = "NOTHING-TESTED"; r["detail"] = "NOTHING TESTED: the author's data gave no path nodes to judge (" + str(r.get("detail", ""))[:160] + ")"; ch = True
        elif st == "COULD-NOT-VERIFY" and not str(r.get("detail", "")).startswith("NOT-JUDGED"):
            r["detail"] = "NOT-JUDGED: " + str(r.get("detail", "")); ch = True
    if ch:
        d["gate_summary"] = " ".join("%s:%s" % (k, v.get("status")) for k, v in sorted(d["gates"].items(), key=lambda kv: int(kv[0][1:])))
        bad = [k for k, v in d["gates"].items() if v.get("hard") and v.get("status") not in ("PASS", "N/A")]
        d["verdict"] = "HELD" if bad else d.get("verdict", "PASS"); d["verdict_reason"] = "hard gate(s) not PASS: " + ", ".join(sorted(bad)) if bad else d.get("verdict_reason", "")
    return d, ch


def result_word(d):
    st = {k: str(v.get("status")) for k, v in d["gates"].items()}
    if any(v == "FAIL" for v in st.values()): return "FAIL"
    if any(st.get(x) in ("COULD-NOT-VERIFY", "NOT-JUDGED") for x in ("G4", "G5")): return "NOT-JUDGED"
    if any(st.get(x) == "NOTHING-TESTED" for x in ("G4", "G5")): return "NOTHING-TESTED"
    return "PASS" if d.get("verdict") == "PASS" else "HELD"


def run_driver(m):
    drv = os.environ.get("GR_DRIVER") or "bash " + os.path.join(os.path.dirname(os.path.abspath(__file__)), "gates_driver.sh")
    subprocess.run(drv + " " + m, shell=True, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    p = (os.environ.get("GR_RESULT") or os.path.join(os.environ.get("GD_S", "/mnt/nvme/ut4/mapport/bpprops-scratch2"), "gc", "W3-{M}", "{M}-blitz_gates.json")).replace("{M}", m)
    return json.load(open(p)), p


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("map"); ap.add_argument("--wait", type=int, default=0); a = ap.parse_args(argv); m = a.map
    pak = os.path.join(REC, m, "paks", m + "-Recovered-LinuxNoEditor.pak")
    if not os.path.isfile(pak): print("REFUSED %s: no pak" % m); return 1
    try: lv = open(pak + ".level_sha256").read().strip()
    except OSError: lv = ""
    if not lv: print("REFUSED %s: the pak has no level checksum (.level_sha256)" % m); return 1
    ps = sha(pak); t0 = time.time()
    while True:
        if handoff_level(m) == lv: break
        if time.time() - t0 >= a.wait:
            print("LATER %s: hand-off not visible with this pak's level (hand-off has '%s', pak level %s): the gates were not run" % (m, handoff_level(m)[:12], lv[:12])); return 79
        time.sleep(10)
    rows = [l.rstrip("\n").split("\t") for l in open(ROWS)] if os.path.exists(ROWS) else []
    mine = [r for r in rows if r[:3] == [m, ps[:12], lv[:12]]]
    if mine and mine[-1][3] not in ("NOT-JUDGED",): print("ALREADY RAN %s pak %s level %s: %s (not run again)" % (m, ps[:12], lv[:12], mine[-1][3])); return 0
    d, p = run_driver(m)
    if not judged_all(d) and os.environ.get("GR_COMPLETE_CMD") and "assets missing" in json.dumps(d).lower():
        subprocess.run(os.environ["GR_COMPLETE_CMD"] + " " + m, shell=True, stdin=subprocess.DEVNULL, capture_output=True, text=True); d, p = run_driver(m)
    if str(d.get("pak_sha256")) != ps or str(d.get("level_sha256")) != lv:
        print("REFUSED %s: the gate file is for pak %s level %s, this pak is %s level %s: not installed" % (m, str(d.get("pak_sha256"))[:12], str(d.get("level_sha256"))[:12], ps[:12], lv[:12])); return 1
    d, ch = annotate(d); word = result_word(d); summ = d.get("gate_summary", "")
    print("RESULT %s pak %s level %s: %s %s" % (m, ps[:12], lv[:12], word, summ))
    for k, v in sorted(d["gates"].items(), key=lambda kv: int(kv[0][1:])):
        if v.get("status") not in ("PASS", "N/A", "SOFT", "COULD-NOT-VERIFY") or (k in ("G4", "G5") and v.get("status") != "PASS"):
            print("FINDING %s %s: %s" % (k, v.get("status"), v.get("detail")))
            for x in ((v.get("evidence") or {}).get("real_loss") or []): print("FINDING %s item: %s" % (k, x))
    if mine and mine[-1][4] == summ and mine[-1][3] == word: print("SAME RESULT as the last run: not recorded and not installed again"); return 4
    inst = "no"
    if word != "FAIL" and not any(v.get("status") == "FAIL" for v in d["gates"].values()):
        tmp = os.path.join(W, ".%s-blitz_gates.json.new" % m); json.dump(d, open(tmp, "w"), indent=1); os.replace(tmp, os.path.join(W, m + "-blitz_gates.json")); inst = "yes"
        print("INSTALLED %s: gate file for pak %s level %s%s" % (m, ps[:12], lv[:12], " (G4/G5 marked in the file)" if ch else ""))
    else: print("NOT INSTALLED %s: a FAIL stays a FAIL (the file stays with the driver)" % m)
    os.makedirs(os.path.dirname(ROWS), exist_ok=True)
    with open(ROWS, "a") as f: f.write("\t".join([m, ps[:12], lv[:12], word, summ, datetime.date.today().isoformat(), inst]) + "\n")
    return 0


if __name__ == "__main__": sys.exit(main())
