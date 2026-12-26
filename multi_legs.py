#!/usr/bin/env python3
"""multi_legs.py - several editor legs in ONE editor start (MAPPORT_MULTI_LEGS, off by default).

Every leg of the pipeline is a python script that run_editor.sh starts in its own commandlet process: 69 s to the first line of
python plus about 33 s for the first load of a map, each time.  This driver runs a list of leg scripts one after the other in one
process.  Each leg behaves as it would alone:
  * its own environment (the MAPPORT_* values of its launch line; the base environment is put back after it),
  * fresh globals (__name__ "__main__", __file__ set), so nothing a leg defined is seen by the next one,
  * helper modules a leg imported from the work dir (ue_compat, matcolor, ...) are dropped from sys.modules afterwards: they read
    MAPPORT_* at import or keep caches (ue_compat._scan_state, stock_packages) that a separate start would not carry over,
  * its own status file; its own section of the log (MULTI-LEG BEGIN/END lines, cut into per-leg logs by `split`),
  * SystemExit(0) / SystemExit(None) = the leg ended; any other exit code or an exception ends the GROUP (the exception text goes
    into the leg's status file, so the shell's grep for "done" fails as it does after a failed start),
  * a stop rule ("stop the group unless FILE matches REGEX") and a run rule ("run only if FILE matches REGEX").
Between legs: python gc, and the level is dropped (blank map, unreal gc, unload when still in memory; a reload costs about 1 s once the
first load has compiled the stock Blueprints) so the next leg loads from disk as it would after a new start.  The shell keeps the last word: after the group it repeats its own greps in
the original order.

Shell side (multi_legs.sh):  python3 multi_legs.py add PLAN NAME SCRIPT [@status=F] [@stop=FILE::REGEX] [@runif=FILE::REGEX] [@log=F] [K=V ...]
                             python3 multi_legs.py split LOG PLAN       per-leg logs from the markers
                             python3 multi_legs.py report PLAN          summary lines; exit 0 all legs ran or were skipped, 1 group ended early, 2 no result
                             python3 multi_legs.py ran PLAN NAME        exit 0 when the leg was run or skipped by its run rule
Editor side: MAPPORT_MULTI_PLAN=<plan> in the environment of the editor start; results go to <plan>.result (json lines).
MAPPORT_MULTI_RELOAD = always (default) | saved-or-dirty | dirty | never: when the level is dropped (blank map, gc, unload) between legs.
"""
import builtins, gc, json, os, re, sys, time, traceback

MARK = "MULTI-LEG"


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def rule_ok(rule):
    """rule = [file, regex]: the file exists and the regex is found in it (multi-line)"""
    f, rx = rule
    return re.search(rx, _read(f), re.M) is not None


# ---------------------------------------------------------------- the engine side
class Hooks:
    """what the driver needs from the editor; tests replace it.  Every call is guarded: a missing API is a note, never a failure."""
    def __init__(self):
        try:
            import unreal
            self.u = unreal
        except Exception:
            self.u = None

    def dirty(self):
        u = self.u
        out = []
        if u is None:
            return out
        for getter in ("get_dirty_map_packages", "get_dirty_content_packages"):
            try:
                out += [str(p.get_name()) if hasattr(p, "get_name") else str(p) for p in getattr(u.EditorLoadingAndSavingUtils, getter)()]
            except Exception:
                pass
        return out

    def level_file(self, env):
        """disk file of the level the legs work on (MAPPORT_OUTPKG), or None"""
        pkg = env.get("MAPPORT_OUTPKG", "")
        if not pkg.startswith("/Game/") or self.u is None:
            return None
        try:
            root = str(self.u.Paths.convert_relative_path_to_full(self.u.Paths.project_content_dir()))
            return os.path.join(root, pkg[len("/Game/"):] + ".umap")
        except Exception:
            return None

    def drop_world(self, pkg=""):
        """blank map + unreal gc, then make sure the level package is no longer in memory (a plain load_map of a package that is
        still loaded can hand back the in-memory copy instead of the file); unload_packages is tried when it is"""
        u = self.u
        if u is None:
            return "no unreal"
        notes = []
        try:
            u.EditorLoadingAndSavingUtils.new_blank_map(False)
        except Exception as e:
            notes.append("new_blank_map: %s" % e)
        try:
            u.SystemLibrary.collect_garbage()
        except Exception as e:
            notes.append("collect_garbage: %s" % e)
        if pkg:
            def loaded():
                try:
                    return u.find_object(None, pkg) is not None
                except Exception:
                    return None
            if loaded():
                try:
                    p = u.find_object(None, pkg)
                    r = u.EditorLoadingAndSavingUtils.unload_packages([p])
                    notes.append("unload_packages: %s" % (r,))
                    u.SystemLibrary.collect_garbage()
                except Exception as e:
                    notes.append("unload_packages: %s" % e)
            notes.append("level package still in memory: %s" % loaded())
        return "; ".join(notes) or "ok"

    def gc(self):
        gc.collect()
        if self.u is not None:
            try:
                self.u.SystemLibrary.collect_garbage()
            except Exception:
                pass


def _say(msg):
    print(msg, flush=True)
    try:
        import unreal
        unreal.log(msg)
    except Exception:
        pass


def run_leg(leg, base_env, snap):
    """run one leg script in this process; returns (result, error text).  result: ok | exit:<code> | raised"""
    script = leg["script"]
    env = dict(base_env)
    env.update({k: str(v) for k, v in leg.get("env", {}).items()})
    os.environ.clear()
    os.environ.update(env)
    g = {"__name__": "__main__", "__file__": script, "__builtins__": builtins}
    old_argv = list(sys.argv)
    sys.argv = [script]
    try:
        src = open(script, encoding="utf-8").read()
        exec(compile(src, script, "exec"), g)
        return "ok", ""
    except SystemExit as e:
        code = e.code
        if code in (None, 0):
            return "ok", ""
        return "exit:%s" % (code,), "SystemExit(%r)" % (code,)
    except BaseException:
        return "raised", traceback.format_exc()
    finally:
        sys.argv = old_argv


def purge(snap, dirs):
    """drop modules the leg imported from the work dirs, and the path entries it added"""
    gone = []
    for name in list(sys.modules):
        if name in snap["modules"]:
            continue
        f = getattr(sys.modules[name], "__file__", None) or ""
        if f and os.path.dirname(os.path.realpath(f)) in dirs:
            del sys.modules[name]
            gone.append(name)
    sys.path[:] = snap["path"]
    return gone


def run_plan(plan_path, hooks=None):
    hooks = hooks or Hooks()
    legs = [json.loads(l) for l in _read(plan_path).splitlines() if l.strip()]
    res_path = plan_path + ".result"
    open(res_path, "w").close()
    base_env = dict(os.environ)
    mode = base_env.get("MAPPORT_MULTI_RELOAD", "always")
    snap = {"modules": set(sys.modules), "path": list(sys.path)}
    dirs = set()
    for l in legs:
        dirs.add(os.path.dirname(os.path.realpath(l["script"])))
    if base_env.get("MAPPORT_WORK"):
        dirs.add(os.path.realpath(base_env["MAPPORT_WORK"]))
    t_group = time.time()
    ended = None
    prev_saved = False
    try:
        for i, leg in enumerate(legs):
            name = leg["name"]
            row = {"name": name, "script": leg["script"], "result": "", "sec": 0.0}
            if ended:
                row["result"] = "not-run (group ended at %s)" % ended
                _append(res_path, row)
                continue
            if leg.get("runif") and not rule_ok(leg["runif"]):
                row["result"] = "skipped"
                _append(res_path, row)
                _say("%s BEGIN %s skipped (run rule not met)" % (MARK, name))
                _say("%s END %s result=skipped sec=0.0" % (MARK, name))
                continue
            lvl_env = dict(base_env)
            lvl_env.update({k: str(v) for k, v in leg.get("env", {}).items()})
            lvl_file = hooks.level_file(lvl_env)
            before = os.path.getmtime(lvl_file) if lvl_file and os.path.exists(lvl_file) else None
            _say("%s BEGIN %s script=%s" % (MARK, name, leg["script"]))
            t0 = time.time()
            result, err = run_leg(leg, base_env, snap)
            sec = time.time() - t0
            os.environ.clear()
            os.environ.update(base_env)
            row.update(result=result, sec=round(sec, 1))
            if err:
                row["error"] = err[-1500:]
                sf = leg.get("status") or leg.get("env", {}).get("MAPPORT_STATUS")
                if sf:
                    try:
                        with open(sf, "a") as f:
                            f.write("%s-ERROR %s: %s\n" % (MARK, name, err.strip().replace("\n", "\n  ")))
                    except OSError:
                        pass
                _say("%s ERROR %s: %s" % (MARK, name, err.strip()))
            saved = bool(lvl_file and os.path.exists(lvl_file) and before is not None and os.path.getmtime(lvl_file) != before) \
                or bool(lvl_file and before is None and os.path.exists(lvl_file))
            gone = purge(snap, dirs)
            hooks.gc()
            dirty = hooks.dirty()
            row.update(saved=saved, dirty=len(dirty))
            _say("%s END %s result=%s sec=%.1f saved=%s dirty=%d modules_dropped=%d" % (MARK, name, result, sec, saved, len(dirty), len(gone)))
            if dirty:
                _say("%s DIRTY after %s: %s" % (MARK, name, " ".join(dirty[:20])))
            last = i == len(legs) - 1
            drop = (not last) and (mode == "always" or (mode in ("dirty", "saved-or-dirty") and dirty) or (mode == "saved-or-dirty" and saved))
            if drop and result == "ok":
                t1 = time.time()
                note = hooks.drop_world(lvl_env.get("MAPPORT_OUTPKG", ""))
                row["drop_sec"] = round(time.time() - t1, 1)
                _say("%s DROP-WORLD after %s: %s sec=%.1f" % (MARK, name, note, time.time() - t1))
            _append(res_path, row)
            if result != "ok":
                ended = "%s (%s)" % (name, result)
            elif leg.get("stop") and not rule_ok(leg["stop"]):
                row["stop"] = "stop rule: %s not matching %s" % tuple(leg["stop"])
                _append(res_path, {"name": name, "result": "stop-rule", "why": row["stop"], "sec": 0.0})
                ended = "%s (stop rule)" % name
                _say("%s STOP after %s: %s" % (MARK, name, row["stop"]))
    finally:
        os.environ.clear()
        os.environ.update(base_env)
        _say("%s GROUP sec=%.1f legs=%d ended=%s" % (MARK, time.time() - t_group, len(legs), ended or "no"))
    return ended


def _append(path, row):
    with open(path, "a") as f:
        f.write(json.dumps(row) + "\n")


# ---------------------------------------------------------------- the shell side
def cmd_add(a):
    plan, name, script, rest = a[0], a[1], a[2], a[3:]
    leg = {"name": name, "script": script, "env": {}}
    for t in rest:
        if t.startswith("@stop=") or t.startswith("@runif="):
            k, v = t[1:].split("=", 1)
            f, _, rx = v.partition("::")
            leg[k] = [f, rx]
        elif t.startswith("@status=") or t.startswith("@log="):
            k, v = t[1:].split("=", 1)
            leg[k] = v
        elif "=" in t:
            k, v = t.split("=", 1)
            leg["env"][k] = v
    leg["env"].setdefault("MAPPORT_STATUS", leg.get("status", ""))
    if not leg["env"]["MAPPORT_STATUS"]:
        del leg["env"]["MAPPORT_STATUS"]
    with open(plan, "a") as f:
        f.write(json.dumps(leg) + "\n")
    return 0


def results(plan):
    return [json.loads(l) for l in _read(plan + ".result").splitlines() if l.strip()]


def cmd_ran(a):
    for r in results(a[0]):
        if r.get("name") == a[1] and (r.get("result") in ("ok", "skipped") or r.get("result", "").startswith(("exit:", "raised"))):
            return 0
    return 1


def cmd_notrun(a):
    """notrun PLAN: one line per member, "add STEP REASON" or "clear STEP" (STEP = the script's name, as run_editor.sh names it).  A member that never ran in the group, or ran
    and left no done marker in THIS group start (status file missing, older than the plan, or without ^done / ^quitting), is a step that did not run.  A member skipped by its
    run rule is no failure.  A member that never ran also runs on its own later (ml_ran false): its own run_editor.sh start clears the line again."""
    plan = a[0]
    res = {r.get("name"): r for r in results(plan)}
    try:
        t_plan = os.path.getmtime(plan)
    except OSError:
        t_plan = 0
    for l in _read(plan).splitlines():
        if not l.strip():
            continue
        leg = json.loads(l)
        step = os.path.basename(leg["script"])
        step = step[:-3] if step.endswith(".py") else step
        r = res.get(leg["name"], {}).get("result", "")
        if r == "skipped":
            print("clear\t" + step); continue
        if r == "" or r.startswith("not-run"):
            print("add\t%s\tnot run in the group start (%s)" % (step, r or "no result")); continue
        sf = leg.get("status") or leg.get("env", {}).get("MAPPORT_STATUS")
        if r != "ok":
            print("add\t%s\tthe group start ended it: %s" % (step, r)); continue
        if sf:
            try:
                fresh = os.path.getmtime(sf) >= t_plan
            except OSError:
                fresh = False
            if not fresh:
                print("add\t%s\tno status file written in the group start" % step); continue
            if not re.search(r"^(done|quitting)", _read(sf), re.M):
                print("add\t%s\tended without its done marker in the group start" % step); continue
        print("clear\t" + step)
    return 0


def cmd_report(a):
    rs = results(a[0])
    if not rs:
        print("MULTI-LEG-GROUP NO-RESULT (the editor start gave no result file lines)")
        return 2
    bad = None
    for r in rs:
        line = "  %-22s %-28s %6.1f s%s" % (r["name"], r.get("result", ""), r.get("sec", 0), " drop=%.1f s" % r["drop_sec"] if r.get("drop_sec") else "")
        print(line)
        if r.get("result") not in ("ok", "skipped") and bad is None:
            bad = r
    legs = [json.loads(l) for l in _read(a[0]).splitlines() if l.strip()]
    done = {r["name"] for r in rs}
    missing = [l["name"] for l in legs if l["name"] not in done]
    if missing and bad is None:
        bad = {"name": missing[0], "result": "no result (the editor start ended: killed or crashed)"}
    if bad:
        print("MULTI-LEG-GROUP ENDED at %s: %s" % (bad["name"], bad.get("result") or bad.get("why")))
        return 1
    print("MULTI-LEG-GROUP OK %d legs, %.0f s" % (len(rs), sum(r.get("sec", 0) for r in rs)))
    return 0


def cmd_split(a):
    log, plan = a[0], a[1]
    legs = {json.loads(l)["name"]: json.loads(l) for l in _read(plan).splitlines() if l.strip()}
    cur = None
    outs = {}
    try:
        for line in open(log, encoding="utf-8", errors="replace"):
            m = re.search(MARK + r" BEGIN (\S+)", line)
            if m and m.group(1) in legs:
                cur = m.group(1)
                if legs[cur].get("log"):
                    outs[cur] = open(legs[cur]["log"], "w")
            if cur in outs:
                outs[cur].write(line)
            if re.search(MARK + r" END (\S+)", line) and cur in outs:
                outs[cur].close()
                del outs[cur]
                cur = None
    finally:
        for f in outs.values():
            f.close()
    return 0


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = {"add": cmd_add, "split": cmd_split, "report": cmd_report, "ran": cmd_ran, "notrun": cmd_notrun}.get(argv[0])
    if not cmd:
        print("unknown command " + argv[0])
        return 2
    return cmd(argv[1:])


if os.environ.get("MAPPORT_MULTI_PLAN") and not os.environ.get("MAPPORT_MULTI_NORUN"):
    run_plan(os.environ["MAPPORT_MULTI_PLAN"])
elif __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
