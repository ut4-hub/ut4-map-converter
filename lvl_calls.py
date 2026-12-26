#!/usr/bin/env python3
"""lvl_calls.py -- which actors a level blueprint's overlap events call, read from the cooked bytecode.

lvl_triggers.py proves what a bound event does to MATINEE actors.  This reader lists every call an event makes on a named level actor
(Activate / Deactivate / Open Door / Close Door / K2_DestroyActor ...), through custom events of the level and latent Delays, together
with the conditions it found on the way, so a restore step can build the link "button X -> actor Y" from the author's own script and
nothing else.

usage: lvl_calls.py level_funcs.json [out.json]
Output {"events": [{"volume", "event", "function", "calls": [{"target", "fn", "t", "via"}], "conditions": [..], "unreadable": [..]}]}
  conditions: "authority", "match_started", "team", "once" (a DoOnce latch on the path), "state" (any other branch / cast / variable read)
  calls[].t   seconds of latent Delay before the call; calls[].via the custom event the call sits in ('' when in the bound event itself)
  unreadable  the flow did something this reader does not model (loop, unknown jump): the finding is the name, never a guessed link
"""
import json, re, sys

import lvl_triggers as L

EVENT_RE = L.EVENT_RE
REF_RE = re.compile(r"^(?P<a>.+?)_ExecuteUbergraph_[^$]*?_RefProperty$")
CALL_FNS = ("Activate", "Deactivate", "Open Door", "Close Door", "K2_DestroyActor", "Play", "Reverse", "Stop")
MAX_STEPS = 6000


def _target(ctx):
    """name of the level actor an EX_Context object expression refers to ('' when it is not a plain level-actor reference)"""
    v = (ctx or {}).get("Variable") or {}
    nm = str(v.get("Name", ""))
    m = REF_RE.match(nm)
    return m.group("a") if m else ""


def _cond(stmt, inst):
    """conditions a statement adds"""
    txt = json.dumps(stmt)
    out = set()
    if inst in ("EX_JumpIfNot", "EX_PopExecutionFlowIfNot"):
        if "HasAuthority" in txt: out.add("authority")
        elif "HasMatchStarted" in txt: out.add("match_started")
        elif "GetTeamNum" in txt or "EqualEqual_ByteByte" in txt: out.add("team")
        elif "Has_Been_Initd" in txt or "IsClosed" in txt: out.add("once")
        elif "bSuccess" in txt: pass                      # a cast: the next statement tells what it is cast to (character / game state)
        elif (stmt.get("BooleanExpression") or {}).get("Inst") in ("EX_False", "EX_True"): pass   # a constant: no condition
        elif "Switch" in txt: out.add("switch")
        else: out.add("state")
    return out


def _what(e):
    """the shape of an object expression nobody could name: its instruction kinds and the property names inside it, for the finding"""
    txt = json.dumps(e) if e is not None else ""
    kinds = re.findall(r'"Inst": "EX_(\w+)"', txt)[:4]
    props = [x for x in re.findall(r'"(?:PropertyName|Name|ObjectName)": "([^"]{2,60})"', txt) if not x.startswith("Default__")][:4]
    return "%s %s" % ("/".join(kinds), ",".join(props))


def _walk(uber, entry, custom, depth=0, seen_ev=(), t0=0.0, via=""):
    stm = L._statements(uber)
    at = {int(s["StatementIndex"]): i for i, s in enumerate(stm)}
    calls, conds, bad = [], set(), []
    work, seen, steps = [(entry, (), t0, frozenset())], set(), 0
    while work:
        off, st, t, cs = work.pop()
        if (off, st, t) in seen:
            continue
        if off not in at:
            bad.append("jump to unknown offset %s" % off); continue
        seen.add((off, st, t)); i = at[off]
        while i < len(stm):
            steps += 1
            if steps > MAX_STEPS:
                bad.append("flow too long"); return calls, conds, bad
            s = stm[i]; inst = s.get("Inst", "")
            c = _cond(s, inst); conds |= c; cs = cs | c
            if inst == "EX_PushExecutionFlow": st = st + (int(s["PushingAddress"]),)
            elif inst == "EX_PopExecutionFlow":
                if st: work.append((st[-1], st[:-1], t, cs))
                break
            elif inst == "EX_PopExecutionFlowIfNot":
                if st: work.append((st[-1], st[:-1], t, cs))
            elif inst == "EX_Jump": work.append((int(s["CodeOffset"]), st, t, cs)); break
            elif inst == "EX_JumpIfNot": work.append((int(s["CodeOffset"]), st, t, cs))
            elif inst in ("EX_Return", "EX_EndOfScript"): break
            else:
                ce = s.get("ContextExpression") if inst == "EX_Context" else s
                fn = L._fn(ce) if isinstance(ce, dict) and ("Function" in ce or "StackNode" in ce) else ""
                short = fn.split(":")[-1]
                if fn == "KismetSystemLibrary:Delay":
                    sec = L._delay_seconds(ce.get("Parameters")); rs = L._find_latent_resume(ce)
                    if sec is None or rs is None: bad.append("Delay with a computed time or no resume address")
                    else: work.append((rs, st, t + sec, cs))
                    break          # a latent call ends this flow; the flow continues at its resume address
                elif inst == "EX_Context" and short in CALL_FNS:
                    tg = _target(s.get("ObjectExpression"))
                    if tg: calls.append({"target": tg, "fn": short, "t": t, "via": via, "when": sorted(cs)})
                    else: bad.append("%s on an object this reader cannot name (%s)" % (short, _what(s.get("ObjectExpression"))))
                elif fn in custom and fn not in seen_ev and depth < 4:
                    c2, k2, b2 = _walk(uber, custom[fn], custom, depth + 1, seen_ev + (fn,), t, fn)
                    for x in c2: x["when"] = sorted(set(x["when"]) | cs)
                    calls += c2; conds |= k2; bad += b2
            i += 1
    return calls, conds, bad


def read(funcs):
    uber = next((f for f in funcs if str(f.get("Name", "")).startswith("ExecuteUbergraph_")), None)
    custom = {}
    for f in funcs:
        nm = str(f.get("Name", ""))
        if nm.startswith("BndEvt__") or nm.startswith("ExecuteUbergraph") or uber is None:
            continue
        for s in L._statements(f):
            if s.get("Inst") in ("EX_VirtualFunction", "EX_LocalVirtualFunction", "EX_FinalFunction", "EX_LocalFinalFunction") and L._fn(s).startswith("ExecuteUbergraph"):
                p = s.get("Parameters") or []
                if p and isinstance(p[0], dict) and "Value" in p[0]:
                    custom[nm] = int(p[0]["Value"])
    out = []
    for f in funcs:
        name = str(f.get("Name", "")); mt = EVENT_RE.match(name)
        if not mt:
            continue
        entry = None
        for s in L._statements(f):
            if s.get("Inst") in ("EX_VirtualFunction", "EX_LocalVirtualFunction", "EX_FinalFunction", "EX_LocalFinalFunction") and L._fn(s).startswith("ExecuteUbergraph"):
                p = s.get("Parameters") or []
                if p and isinstance(p[0], dict) and "Value" in p[0]:
                    entry = int(p[0]["Value"])
        rec = {"volume": mt.group("vol"), "event": mt.group("ev"), "function": name}
        if uber is None or entry is None:
            rec.update(calls=[], conditions=[], unreadable=["no ubergraph entry"])
        else:
            c, k, b = _walk(uber, entry, custom)
            seen, uniq = set(), []
            for x in c:
                key = (x["target"], x["fn"], x["t"], x["via"])
                if key not in seen: seen.add(key); uniq.append(x)
            rec.update(calls=uniq, conditions=sorted(k), unreadable=sorted(set(b)))
        out.append(rec)
    return out


def main(argv):
    if not argv:
        print(__doc__); return 2
    ev = read(json.load(open(argv[0], encoding="utf-8")))
    for e in ev:
        print("%s %s when=%s -> %s%s" % (e["volume"], e["event"], ",".join(e["conditions"]) or "-",
              "; ".join("%s.%s@%.1f" % (c["target"], c["fn"], c["t"]) for c in e["calls"]) or "-",
              ("  UNREADABLE: " + "; ".join(e["unreadable"])) if e["unreadable"] else ""))
    if len(argv) > 1:
        json.dump({"events": ev}, open(argv[1], "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
