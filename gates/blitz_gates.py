#!/usr/bin/env python3
"""blitz_gates.py -- Blitz map acceptance-gate AGGREGATOR + batch summary.

Machine-verifies a reconstructed Blitz (Flag Run) map against a fixed gate list
WITHOUT opening the game client.  This replaces the manual play-testing
bottleneck: no map "passes" until its gates pass.

Two modes:
  (a) per-map:   blitz_gates.py <MAP> [--workdir W] [--recovered REC]
                 Merges the in-editor static gates (blitz_gates_editor.py ->
                 <MAP>-blitz_gates_static.json), the collision QA verdict
                 (<MAP>_cqa.txt -> G4/G5), completeness (completeness.py -> G8),
                 the cook log (G9), and the bot-match harness (G10 ->
                 <MAP>-blitz_gate10.json) into ONE <MAP>-blitz_gates.json + a
                 human verdict line.
  (b) summary:   blitz_gates.py --summary [--workdir W]
                 Emits the batch SUMMARY TABLE across every <MAP>-blitz_gates.json
                 so stragglers + the exact failing gate are visible at a glance.

GATE LIST (G1-G9 HARD, G10 SOFT):
  G1  flag placement          static (editor)   -- offense flag at dump transform
  G2  delivery placement      static (editor)   -- delivery at dump transform
  G3  team/objective wiring   static (editor)   -- offense=0, delivery=1, cast OK
  G4  no fall-through         collision_qa      -- nodes_nofloor=0, grid_passthrough=0
  G5  reachability            collision_qa      -- reach_fail=0 (round completable)
  G6  doors                   static (editor)   -- team/lock config sane
  G7  hazards-correct         static (editor)   -- no pain/kill on walkable floor
  G8  completeness            completeness.py   -- parity O>=C, no invisible meshes
  G9  cook-integrity          cook log          -- 0 shader errors, all Metal/SM5
  G10 bot flag-carry          headless server   -- SOFT: report + evidence

STATUS vocabulary: PASS | FAIL | SOFT | COULD-NOT-VERIFY.
  A gate whose required input is absent is COULD-NOT-VERIFY (never a silent PASS).
  G9/G10 need a cook; in the UNCOOKED batch they are COULD-NOT-VERIFY with
  reason=deferred-to-cook (expected), which does NOT block a static PASS but is
  surfaced.  COULD-NOT-VERIFY for any other reason (a missing artifact from a
  leg that should have run) is reason=blocked and prevents a clean PASS.

VERDICT:
  HELD               any HARD gate FAILed        -> flag/hold, do NOT ship
  NEEDS-VERIFY       a HARD gate is blocked CNV   -> a leg didn't produce its data
  PASS-PENDING-COOK  all runnable HARD gates PASS/SOFT; only cook-deferred gates
                     (G9/G10) remain            -> static acceptance, cook to finish
  PASS               every HARD gate PASS/SOFT (a cook log + bot match were seen)
"""
import argparse, glob, json, os, re, subprocess, sys, time

HARD = {"G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "C1", "C2"}
DEFER_COOK = {"G9", "G10"}     # need a cooked build; deferred in the uncooked batch
ORDER = ["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9", "G10"]
TITLES = {
    "G1": "flag-placement", "G2": "delivery-placement", "G3": "team/objective",
    "G4": "no-fall-through", "G5": "reachability", "G6": "doors",
    "G7": "hazards-correct", "G8": "completeness", "G9": "cook-integrity",
    "G10": "bot-flag-carry",
    "C1": "ctf-bases", "C2": "ctf-bases-on-nav",
}
SELF = os.path.dirname(os.path.abspath(__file__))

def _find(name):
    """completeness.py lives beside this file in the runtime (work-mapport/gates)
    but one level up in the repo (ut4-map-converter/completeness.py); resolve
    either without a symlink."""
    for d in (SELF, os.path.dirname(SELF)):
        p = os.path.join(d, name)
        if os.path.exists(p):
            return p
    return os.path.join(SELF, name)


def cnv(detail, reason="blocked"):
    return {"status": "COULD-NOT-VERIFY", "detail": detail, "reason": reason,
            "evidence": {}}


# ---------------------------------------------------------------- G4 / G5 (cqa)
def cqa_fresh(txt, path, level_sha=None, level_mtime=None, fp=None):
    """None when the collision result is still valid for the level the gates judge, else the reason it is NOT-JUDGED.
    The result carries a fingerprint of the collision-relevant content (QA-FP line: collision_fingerprint.py: mesh actors with transform and collision setting,
    the meshes' collision flags / shape / triangle counts, volumes, doors); the gates' editor leg writes the same value for its level (collision_fp).  Equal =
    fresh, even when lights and nav saved the level afterwards; different = the level changed where a pawn can stand since the check.  A result without a
    fingerprint (an older check) or a gate run without one is accepted only when the result is not older than the level files (mtime).  QA-LEVEL (level
    checksum) is information only: lights and nav change it after every check."""
    mf = re.search(r"QA-FP ([0-9a-f]{64})", txt)
    if mf and fp:
        return None if mf.group(1) == fp else "the collision result is of another state of the level (collision fingerprint %s, the level judged %s): repeat the check" % (mf.group(1)[:12], fp[:12])
    if level_mtime is not None and os.path.getmtime(path) < level_mtime:
        return "the collision result is older than the level files and carries no matching fingerprint (result %s, level %s): repeat the check on this level" % (
            time.strftime("%m-%dT%H:%M", time.localtime(os.path.getmtime(path))), time.strftime("%m-%dT%H:%M", time.localtime(level_mtime)))
    return None


def gates_from_cqa(w, mp, level_sha=None, level_mtime=None, fp=None):
    p = os.path.join(w, "%s_cqa.txt" % mp)
    if not os.path.exists(p):
        d = cnv("no %s_cqa.txt (collision_qa leg [15.5] did not run/produce a verdict)" % mp)
        return dict(d), dict(d)
    txt = open(p, encoding="utf-8", errors="replace").read()
    why = cqa_fresh(txt, p, level_sha, level_mtime, fp)
    if why:
        d = cnv("NOT-JUDGED: " + why, reason="stale")
        return dict(d), dict(d)
    mnj = re.search(r"QA-COLLISION:\s*NOT-JUDGED(.*)", txt)       # the check judged nothing (no author points, or the level's meshes did not load): collision_verdict.py
    if mnj:
        d = cnv("%s_cqa.txt: NOT-JUDGED, the collision check judged nothing:%s" % (mp, mnj.group(1)[:160]), "not-judged")
        return dict(d), dict(d)
    mv = re.search(r"QA-COLLISION:\s*(PASS|FAIL)(.*)", txt)
    if not mv:
        d = cnv("%s_cqa.txt present but no QA-COLLISION verdict line" % mp)
        return dict(d), dict(d)
    line = mv.group(0)
    def f(k):
        mm = re.search(r"\b%s=([^\s]+)" % k, line)
        return mm.group(1) if mm else None
    nn = f("nodes_nofloor")            # "0/91"
    gp = f("grid_passthrough")
    rf = f("reach_fail")               # "0/208"
    nn_bad = nn is not None and not nn.startswith("0/")
    gp_bad = gp not in (None, "0")
    rf_bad = rf is not None and not rf.startswith("0/")
    g4 = {"status": "FAIL" if (nn_bad or gp_bad) else "PASS",
          "detail": "nodes_nofloor=%s grid_passthrough=%s" % (nn, gp),
          "evidence": {"nodes_nofloor": nn, "grid_passthrough": gp,
                       "verdict_line": line.strip()}}
    g5 = {"status": "FAIL" if rf_bad else "PASS",
          "detail": "reach_fail=%s (author walk-graph traversal = round-completable proxy)" % rf,
          "evidence": {"reach_fail": rf, "verdict_line": line.strip()}}
    return g4, g5


# ---------------------------------------------------------------- G8 (completeness)
def gate_completeness(w, rec, mp):
    """G8 as before, and every actor that stands without its function (accounting.json built_without_logic) in the detail text: the reviewer writes the sentence from it"""
    r = _gate_completeness(w, rec, mp)
    try:
        acc = next((json.load(open(x)) for x in (os.path.join(rec, "%s-accounting.json" % mp), os.path.join(w, "%s-accounting.json" % mp)) if os.path.exists(x)), {})
        nl = ["%s x%d: %s" % (cp.rsplit(".", 1)[-1][:-2] if cp.endswith("_C") else cp.rsplit(".", 1)[-1], v.get("n", 1), v.get("what", ""))
              for cp, v in sorted((acc.get("built_without_logic") or {}).items())]
    except Exception:
        nl = []
    if nl and isinstance(r, dict):
        r["detail"] = (r.get("detail") or "") + " | BUILT-WITHOUT-LOGIC (stands, does nothing): " + "; ".join(nl)
        r.setdefault("evidence", {})["built_without_logic"] = nl
    return r


def _gate_completeness(w, rec, mp):
    cj = os.path.join(w, "%s-completeness.json" % mp)
    acc = [x for x in (os.path.join(rec, "%s-accounting.json" % mp), os.path.join(w, "%s-accounting.json" % mp)) if os.path.exists(x)]
    newest = max([os.path.getmtime(x) for x in acc] or [0])
    # the census (accounting.json) is written by the self-audit; legs that ran after it (Blueprint actors, faithful restore) change what it must count.  Older than one of their records = built again
    # (offline, no editor).  FR-CastleTest03 2026-12-26: "BP_TrebuchetSpawn_C unhandled" although the leg built both, its record being 4 minutes newer than the census.
    legs = [os.path.join(w, "%s-%s.json" % (mp, n)) for n in ("bpactors", "faithful")]
    if acc and any(os.path.exists(x) and os.path.getmtime(x) > newest for x in legs) and os.environ.get("MAPPORT_GATES_NO_AUDIT_REFRESH") != "1":
        try:
            subprocess.run([sys.executable, _find("self_audit.py"), mp, "--workdir", w], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
        acc = [x for x in (os.path.join(rec, "%s-accounting.json" % mp), os.path.join(w, "%s-accounting.json" % mp)) if os.path.exists(x)]
        newest = max([os.path.getmtime(x) for x in acc] or [0])
    # a census older than this build's accounting belongs to an earlier build (FR-Farage 2026-12-26: "SkySphere unhandled" out of a two days old file): built again, never reused
    if acc and (not os.path.exists(cj) or os.path.getmtime(cj) < newest):
        try:
            subprocess.run([sys.executable, _find("completeness.py"), mp, rec, w], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
    if not os.path.exists(cj):
        return cnv("no completeness.json and no accounting.json to build it "
                   "(self-audit census leg did not run)")
    if os.path.getmtime(cj) < newest:
        return cnv("completeness.json is older than this build's accounting.json and could not be built again")
    c = json.load(open(cj))
    ev = {k: c.get(k) for k in ("class", "parity_regression", "missing_count",
                                "invisible_mesh_fails", "nomesh_residual",
                                "player_ready", "cooked_items", "accounted")}
    # Classify each parity-miss: a cosmetic map-local artifact (lobby screenshot /
    # thumbnail the cooker refuses) is NOT lost geometry and must not fail the
    # good control (FR-Morbias's only miss is a /Game/maps screenshot).  A hard
    # flag ("HARD:...", e.g. an UNHANDLED actor class) or a real asset package
    # (a material/mesh/BP that WAS in the cooked pak) IS content loss.
    def cosmetic(s):
        s = s.lower()
        return any(k in s for k in ("screenshot", "highresscreenshot", "thumbnail"))
    misses = c.get("missing", []) or []
    real_loss = [x for x in misses if x.startswith("HARD:") or not cosmetic(x)]
    cosmetic_loss = [x for x in misses if x not in real_loss]
    invis = c.get("invisible_mesh_fails", 0) or c.get("nomesh_residual", 0)
    ev["real_loss"] = real_loss[:8]
    ev["cosmetic_loss"] = cosmetic_loss[:8]
    if invis:
        return {"status": "FAIL",
                "detail": "%d invisible/degenerate-bounds mesh(es) would ship" % invis,
                "evidence": ev}
    if real_loss:
        return {"status": "FAIL",
                "detail": "CONTENT LOSS: %d package(s)/class(es) the cooked pak had are "
                          "unaccounted: %s" % (len(real_loss), ", ".join(real_loss[:4])),
                "evidence": ev}
    klass = c.get("class", "?")
    if not cosmetic_loss and klass == "FAITHFUL":
        return {"status": "PASS", "detail": "parity O>=C, no invisible meshes (FAITHFUL)",
                "evidence": ev}
    # cosmetic-only miss, or a faithful-incomplete-original / gaps-recoverable
    # class (residual gaps are cosmetic/known-gap, not lost geometry) = SOFT.
    return {"status": "SOFT",
            "detail": "parity clean of real content (class=%s%s, %d unresolved fidelity)"
                      % (klass, "; %d cosmetic map-local miss" % len(cosmetic_loss)
                         if cosmetic_loss else "", c.get("unresolved_fidelity", 0)),
            "evidence": ev}


# ---------------------------------------------------------------- G9 (cook log)
def gate_cook(w, mp):
    log = os.environ.get("MAPPORT_COOK_LOG", "")
    if not log:
        for cand in ("%s_cook.log" % mp, "%s-cook.log" % mp):
            if os.path.exists(os.path.join(w, cand)):
                log = os.path.join(w, cand); break
        if not log:
            # rebake.sh writes <Map>_cook_<Platform>.log (and keeps a killed first try as <Map>_cook_<Platform>.killed.log, which is no cook): the Linux log first, else the newest other
            cands = [c for c in glob.glob(os.path.join(w, "%s_cook_*.log" % glob.escape(mp))) if not c.endswith(".killed.log")]
            cands.sort(key=lambda c: (not c.endswith("_Linux.log"), -os.path.getmtime(c)))
            if cands: log = cands[0]
    if not log or not os.path.exists(log):
        return cnv("no cook log (map is uncooked; cook-integrity is verified at the "
                   "cook stage)", reason="deferred-to-cook")
    txt = open(log, encoding="utf-8", errors="replace").read()
    # real shader/material compile failures on the target shader platform
    # the base game's own materials (RestrictedAssets, Engine) fail to compile in EVERY cook (24 lines in each of the five finished Linux cooks, 2026-12-26: Vulkan SM5/SM6 of
    # M_RobotMetal_TEMP, M_Invis_Skin_Monster ...): that is no fault of this map and must not hold it.  Only a line about an asset outside the stock trees counts.
    STOCK = ("/RestrictedAssets/", "/Content/Engine/", "/Engine/")
    def own(line):
        m = re.search(r"\[AssetLog\]\s*([^:\n]+?\.uasset)", line)
        return not (m and any(x in m.group(1) for x in STOCK))
    lines = txt.splitlines()
    shader_err = [l for l in lines if re.search(r"Failed to compile( Material)?.*(SF_METAL|PCD3D_SM5|SM5)", l) and own(l)]
    stock_n = len([l for l in lines if re.search(r"Failed to compile( Material)?.*(SF_METAL|PCD3D_SM5|SM5)", l) and not own(l)])
    generic = re.findall(r"LogShaderCompilers:\s*(Error|Warning: .*failed)", txt)
    mat_err = [l for l in lines if re.search(r"LogMaterial:\s*Error", l) and own(l)]
    n = len(shader_err) + len(mat_err)
    if n:
        return {"status": "FAIL",
                "detail": "%d shader/material compile error(s) in cook log "
                          "(shader=%d material=%d)" % (n, len(shader_err), len(mat_err)),
                "evidence": {"shader_errors": len(shader_err),
                             "material_errors": len(mat_err),
                             "sample": (shader_err[:3] + mat_err[:3])}}
    return {"status": "PASS",
            "detail": "cook log clean: 0 shader/material compile errors",
            "evidence": {"log": log, "generic_shader_warnings": len(generic), "stock_asset_compile_failures_ignored": stock_n}}


# ---------------------------------------------------------------- G10 (bot match)
def gate_botmatch(w, mp):
    p = os.path.join(w, "%s-blitz_gate10.json" % mp)
    if not os.path.exists(p):
        return dict(cnv("bot-match harness not run (needs a cooked build + headless "
                        "server); SOFT gate deferred", reason="deferred-to-cook"),
                    **{"soft": True})
    g = json.load(open(p))
    st = g.get("status", "COULD-NOT-VERIFY")
    return {"status": st, "detail": g.get("detail", ""), "evidence": g.get("evidence", {}),
            "soft": True}


# ---------------------------------------------------------------- static (editor)
def gates_static(w, mp):
    p = os.path.join(w, "%s-blitz_gates_static.json" % mp)
    if not os.path.exists(p):
        d = cnv("no %s-blitz_gates_static.json (in-editor gate did not run)" % mp)
        return {g: dict(d) for g in ("G1", "G2", "G3", "G6", "G7")}
    st = json.load(open(p)).get("gates", {})
    out = {}
    for g in ("G1", "G2", "G3", "G6", "G7"):
        out[g] = st.get(g, dict(cnv("gate absent from static report")))
    for g in ("C1", "C2"):            # CTF maps only (the editor gate writes them for game type CTF; G1-G3 are N/A there)
        if g in st: out[g] = st[g]
    return out


# ---------------------------------------------------------------- verdict
def verdict_of(gates):
    hard = {g: gates[g] for g in gates if g in HARD}
    fails = [g for g, r in hard.items() if r["status"] == "FAIL"]
    if fails:
        return "HELD", "HARD gate(s) FAILED: %s" % ",".join(sorted(fails))
    blocked = [g for g, r in hard.items()
               if r["status"] == "COULD-NOT-VERIFY" and r.get("reason") != "deferred-to-cook"]
    if blocked:
        return "NEEDS-VERIFY", "HARD gate(s) unverifiable (missing leg output): %s" \
            % ",".join(sorted(blocked))
    deferred = [g for g, r in hard.items()
                if r["status"] == "COULD-NOT-VERIFY" and r.get("reason") == "deferred-to-cook"]
    if deferred:
        return "PASS-PENDING-COOK", "static gates PASS; cook-stage gate(s) deferred: %s" \
            % ",".join(sorted(deferred))
    return "PASS", "all hard gates PASS"


def level_checksums(mp, rec):
    """level_sha256 of the level files the gates judged (same value as level_sha.sh: sha256 over the two lines <sha256 umap> <sha256 BuiltData>), and pak_sha256 when the
    Linux pak is already there.  The release tool compares both with the pak; a missing field refuses the release.  The level is the one in the editor content tree
    (MAPPORT_CONTENT/RecoveredMaps), which is what the gate step loads and what rebake.sh cooks and checksums."""
    import hashlib
    out = {}
    def sha(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
        return h.hexdigest()
    root = os.environ.get("MAPPORT_CONTENT")
    for d in ([os.path.join(root, "RecoveredMaps")] if root else []) + [rec]:
        u, b = os.path.join(d, mp + ".umap"), os.path.join(d, mp + "_BuiltData.uasset")
        if os.path.exists(u) and os.path.exists(b) and os.path.getsize(u) and os.path.getsize(b):
            out["level_sha256"] = hashlib.sha256(("%s\n%s\n" % (sha(u), sha(b))).encode()).hexdigest(); break
    pk = os.path.join(rec, "paks", "%s-Recovered-LinuxNoEditor.pak" % mp)
    if os.path.exists(pk): out["pak_sha256"] = sha(pk)
    return out


def static_fp(w, mp):
    """collision fingerprint the gates' editor leg wrote for the level it judged (None when absent)."""
    try:
        return json.load(open(os.path.join(w, "%s-blitz_gates_static.json" % mp))).get("collision_fp")
    except Exception:
        return None


def level_mtime(mp, rec):
    """Newest file time of the level files (umap, BuiltData) the gates judge, or None."""
    root = os.environ.get("MAPPORT_CONTENT")
    for d in ([os.path.join(root, "RecoveredMaps")] if root else []) + [rec]:
        u, b = os.path.join(d, mp + ".umap"), os.path.join(d, mp + "_BuiltData.uasset")
        if os.path.exists(u) and os.path.exists(b) and os.path.getsize(u) and os.path.getsize(b):
            return max(os.path.getmtime(u), os.path.getmtime(b))
    return None


def build(mp, w, rec):
    gates = {}
    gates.update(gates_static(w, mp))
    _lc = level_checksums(mp, rec)
    g4, g5 = gates_from_cqa(w, mp, _lc.get("level_sha256"), level_mtime(mp, rec), static_fp(w, mp))
    gates["G4"] = g4
    gates["G5"] = g5
    gates["G8"] = gate_completeness(w, rec, mp)
    gates["G9"] = gate_cook(w, mp)
    gates["G10"] = gate_botmatch(w, mp)
    for g in gates:
        gates[g]["hard"] = g in HARD
        gates[g]["title"] = TITLES[g]
    verdict, why = verdict_of(gates)
    summary = " ".join("%s:%s" % (g, gates[g]["status"].replace("COULD-NOT-VERIFY", "CNV"))
                       for g in ORDER + ["C1", "C2"] if g in gates)
    return dict(level_checksums(mp, rec), **{"schema": "blitz-gates/1", "map": mp,
            "generated": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "verdict": verdict, "verdict_reason": why,
            "gate_summary": summary, "gates": gates})


def per_map(args):
    mp, w, rec = args.map, args.workdir, args.recovered or os.path.join((__import__("os").environ.get("MAPPORT_RECOVERED") or "/path/to/recovered"), args.map)
    report = build(mp, w, rec)
    out = os.path.join(w, "%s-blitz_gates.json" % mp)
    json.dump(report, open(out, "w"), indent=1)
    print("BLITZ-GATES %s: %s -- %s" % (mp, report["verdict"], report["verdict_reason"]))
    for g in ORDER + [x for x in ("C1", "C2") if x in report["gates"]]:
        r = report["gates"][g]
        print("  [%-15s] %-4s %-4s %s"
              % (r["status"], g, "HARD" if r["hard"] else "soft", r["detail"][:150]))
    print("  -> %s" % out)
    # exit 0 on PASS/PASS-PENDING-COOK, 25 on HELD, 26 on NEEDS-VERIFY (never
    # aborts the batch under set +e; run_batch reads the verdict from the json).
    return {"PASS": 0, "PASS-PENDING-COOK": 0, "HELD": 25, "NEEDS-VERIFY": 26}.get(
        report["verdict"], 26)


def summary(args):
    w = args.workdir
    rows = []
    for p in sorted(glob.glob(os.path.join(w, "*-blitz_gates.json"))):
        try:
            r = json.load(open(p))
        except Exception:
            continue
        rows.append(r)
    if not rows:
        print("no *-blitz_gates.json in %s" % w); return 0
    ab = {"PASS": "P", "FAIL": "F", "SOFT": "s", "COULD-NOT-VERIFY": "?", "N/A": "-"}
    hdr = "%-28s %-17s " % ("map", "verdict") + " ".join("%-4s" % g for g in ORDER)
    print(hdr); print("-" * len(hdr))
    n = {"PASS": 0, "PASS-PENDING-COOK": 0, "HELD": 0, "NEEDS-VERIFY": 0}
    for r in sorted(rows, key=lambda r: (r["verdict"] != "HELD", r["map"])):
        cells = " ".join("%-4s" % ab.get(r["gates"][g]["status"], "?") for g in ORDER)
        print("%-28s %-17s %s" % (r["map"][:28], r["verdict"], cells))
        n[r["verdict"]] = n.get(r["verdict"], 0) + 1
    print("-" * len(hdr))
    print("totals: " + "  ".join("%s=%d" % (k, v) for k, v in n.items() if v))
    held = [r["map"] for r in rows if r["verdict"] == "HELD"]
    nv = [r["map"] for r in rows if r["verdict"] == "NEEDS-VERIFY"]
    if held:
        print("HELD (do NOT ship): " + ", ".join(held))
    if nv:
        print("NEEDS-VERIFY (leg output missing): " + ", ".join(nv))
    print("legend: P=PASS F=FAIL s=SOFT ?=COULD-NOT-VERIFY -=N/A | " +
          " ".join("%s=%s" % (g, TITLES[g]) for g in ORDER))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("map", nargs="?")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--workdir", default=os.environ.get("MAPPORT_WORKDIR",
                                                         (__import__("os").environ.get("MAPPORT_WORK") or "/path/to/work-mapport")))
    ap.add_argument("--recovered", default=None)
    args = ap.parse_args()
    if args.summary:
        return summary(args)
    if not args.map:
        ap.error("map name required (or --summary)")
    return per_map(args)


if __name__ == "__main__":
    sys.exit(main())
