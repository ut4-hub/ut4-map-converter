#!/usr/bin/env python3
"""run_regress.py - the regression set of the converter.  python3 tools/batch59/regress/run_regress.py [--level A]  [--only substr] [--stamp DIR] [--list]
Run it IN the flat run folder (bash runtime.sh <dir>), not in the repository checkout: the scripts lie in folders there.

LEVEL A (default, offline, pure Python, about a minute on the Mac): the existing unit tests of the repo, plus cases_a.py (cases cut from real
dumps: fixtures/).  Every guard must PASS the good input and FAIL the recorded bad one; every rule must give the expected value.
  --stamp DIR  on a full pass of a CLEAN checkout, write DIR/<commit>.A (install_legs.sh looks for it, else runs this itself on the commit)
LEVEL B needs Unreal and a host: tools/batch59/regress/level_b.sh (the coordinator starts it).
Exit 0 = every case passed."""
import os, subprocess, sys, time, argparse
os.environ['REGRESS_INNER'] = '1'      # the install tests below run install_legs.sh: no gate recursion
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE); sys.path.insert(0, ROOT)
# existing tests that run offline.  Not in the set (need Unreal, or fail on the Mac for reasons unrelated to the converter):
# test_kconvex*.py, test_smbuild.py (import unreal); test_score_note.sh, tools/batch59/test_check_claims.sh, tools/batch59/test_reconvert_map.sh (red on the Mac, see HANDOFF).
SCRIPTS = ["test_qa_findings.py", "test_cc_check.py", "test_collision_guard_swap.sh", "test_source_floor.py", "test_lift_cols.py", "test_spline_bodies.py", "test_author_hulls.py", "test_matstandin_parent.py", "test_lift_stops.py", "test_liv_max.py", "test_collfix_names.py", "test_lift_exits.py", "test_volume_props.py", "test_ppv_fidelity.py", "test_bp_light_values.py", "test_bp_light_create.py", "test_hull_resolve.py", "test_bp_ucs.py", "test_hull_env.py", "test_grid_rule.py", "test_killz_rule.py", "test_landscape_xform.py", "tools/batch59/auto/test_auto.py", "tools/matcolor/test_matcolor.py", "tools/matcolor/test_landscape.py",
           "test_blitz_objectives.py", "test_nav_bounds_guard.py", "test_hull_geom.py", "test_uv_match.py", "test_uvwarn_check.py", "test_score_digest.py", "test_fcoll_walk_judge.py", "test_bp_classes.py", "test_bp_sky.py", "test_bp_steps.sh",
           "test_map_name_ok.sh", "test_convert_calls.sh", "tools/batch59/test_runtime.sh", "tools/batch59/test_notrun.sh", "tools/batch59/test_notrun_groups.sh", "tools/batch59/test_lvc_guard.sh", "tools/batch59/test_class_rot_default.py", "tools/batch59/test_killz_landscape.py", "tools/batch59/test_fp_drift.sh", "test_notjudged.sh", "test_score_decide.sh", "tools/batch59/test_install_legs.sh", "tools/batch59/test_ddc_private_mac.sh", "tools/batch59/test_script_drift.sh", "tools/batch59/test_handoff_clear.py", "tools/batch59/test_preflight_name.sh", "tools/batch59/test_push_early_fail.sh", "tools/batch59/test_mem_gate.py", "tools/batch59/test_mem_gate_wiring.sh", "tools/batch59/rootless/test_rootless_guard.sh", "tools/batch59/auto/test_fp_import_check.sh", "tools/batch59/test_zn_precheck.sh", "tools/batch59/test_push_job_caps.sh", "tools/batch59/test_handoff_fresh.sh", "tools/batch59/test_handoff_fill_empty.sh", "tools/batch59/test_handoff_own_packages.py", "tools/batch59/test_pak_sanity.py", "tools/batch59/test_pak_verify.sh", "tools/batch59/test_fp_setcheck.sh", "tools/batch59/test_wronghost_stop.sh", "tools/batch59/test_prep_cap.sh", "tools/batch59/test_job_scripts_clone.sh", "tools/batch59/regress/test_private_scan.py", "test_status_public.py", "tools/batch59/test_write_probe.sh", "tools/batch59/test_mainloop_memgate.sh", "tools/batch59/test_mac_checkout_note.py", "tools/batch59/test_ddc_private.sh", "tools/batch59/test_collision_ready.py", "tools/batch59/test_mac_overlay.sh", "tools/batch59/test_mac_noshare.sh", "tools/batch59/test_cook_missing_report.py", "tools/batch59/test_cook_missing_guard.py"]
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--level", default="A"); ap.add_argument("--only"); ap.add_argument("--stamp"); ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.level.upper() != "A": print("level B: bash tools/batch59/regress/level_b.sh (needs a host)"); return 2
    import cases_a
    if a.list:
        for s in SCRIPTS: print("script", s)
        for n, _ in cases_a.CASES: print("case  ", n)
        return 0
    res = []; t0 = time.time()
    # the private-details check over every tracked file (private IP ranges, home dirs, and the host/user names of the local host file)
    if not a.only or a.only in "private_scan":
        t = time.time(); p = subprocess.run([sys.executable, os.path.join(HERE, "private_scan.py"), "--tree", "--root", ROOT], capture_output=True, text=True)
        res.append(("private details in tracked files", p.returncode == 0, "%.0fs" % (time.time() - t), (p.stderr.strip().splitlines() or [""])[0] if p.returncode else ""))
        print(p.stdout.strip().splitlines()[-1] if p.stdout.strip() else "")
    for s in SCRIPTS:
        if a.only and a.only not in s: continue
        t = time.time(); cmd = ["bash", s] if s.endswith(".sh") else [sys.executable, s]
        try: p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=900); rc, tail = p.returncode, (p.stdout + p.stderr).strip().splitlines()[-1:]
        except subprocess.TimeoutExpired: rc, tail = 124, ["timeout"]
        res.append((s, rc == 0, "%.0fs" % (time.time() - t), "" if rc == 0 else (tail[0] if tail else "")))
    for n, f in cases_a.CASES:
        if a.only and a.only not in n: continue
        t = time.time()
        try: f(); res.append(("case " + n, True, "%.1fs" % (time.time() - t), ""))
        except Exception as e: res.append(("case " + n, False, "%.1fs" % (time.time() - t), "%s: %s" % (type(e).__name__, e)))
    for n, ok, dt, why in res: print("%-4s %-52s %6s  %s" % ("PASS" if ok else "FAIL", n, dt, why[:150]))
    bad = [r for r in res if not r[1]]
    print("level A: %d of %d passed in %.0fs" % (len(res) - len(bad), len(res), time.time() - t0))
    if not bad and a.stamp and not a.only:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip() if os.path.isdir(os.path.join(ROOT, ".git")) or os.path.isfile(os.path.join(ROOT, ".git")) else ""
        if head and not dirty:
            os.makedirs(a.stamp, exist_ok=True); open(os.path.join(a.stamp, head + ".A"), "w").write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) + "\n"); print("stamp", head[:10])
        else: print("no stamp: %s" % ("dirty tree" if dirty else "not a git checkout"))
    return 1 if bad else 0
sys.exit(main())
