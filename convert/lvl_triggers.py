#!/usr/bin/env python3
"""lvl_triggers.py -- what a level blueprint's overlap events do to Matinee actors, read from the cooked bytecode.

A community map's level blueprint is cooked: the actor dump has no graph.  `tools/levelscript` (CUE4Parse with
ReadScriptData=true) writes the level's Function exports (event functions + the ubergraph, Kismet bytecode as JSON)
to level_funcs.json.  This reader walks the bytecode from every bound-event entry and says, per event, WHAT it does
and whether anything restricts WHO triggers it or WHEN.  The proof the door repair stands on:

  unconditional = true   every statement on every path from the event is one of: Matinee Play/Reverse/Stop/Pause/
                         PlayFromStart, a Delay, a sound, a jump / flow pop.  No branch, no cast, no team or
                         state test, no variable read, no other call.  Anyone (or anything) that overlaps the
                         volume starts it, at any time, in either team.
  unconditional = false  something else is on the path (named in "other"): the finding is the name, not a repair.

usage: lvl_triggers.py level_funcs.json [out.json]      (prints one line per event, writes the JSON when given)
Output {"events": [{"volume", "event", "function", "unconditional", "steps": [{"t", "op", "matinee"}], "other": [...]}]}.
"""
import json, re, sys

MATINEE_OPS = {"Play", "Reverse", "Stop", "Pause", "PlayFromStart", "SetPosition", "ChangePlaybackDirection", "SetLoopingState", "EnableGroupByName"}
HARMLESS_CALLS = {"GameplayStatics:PlaySoundAtLocation", "GameplayStatics:PlaySound2D", "GameplayStatics:SpawnSoundAtLocation"}
EVENT_RE = re.compile(r"^BndEvt__(?P<vol>.+?)_K2Node_(?P<kind>\w+?)_\d+_(?P<ev>\w+?)Signature__DelegateSignature$")
REF_RE = re.compile(r"^(?P<m>.+?)_ExecuteUbergraph_.*_RefProperty$")


def _nm(o):
    """short name of an object ref / property dict / plain string"""
    if isinstance(o, str):
        return o
    if isinstance(o, dict):
        if "ObjectName" in o:
            s = o["ObjectName"]
            return s.split("'")[-2] if s.count("'") >= 2 else s
        if "Name" in o:
            return o["Name"]
    return str(o)


def _fn(x):
    f = x.get("Function")
    if f is None:
        f = x.get("StackNode")
    return _nm(f)


def _statements(fn):
    return [s for s in (fn.get("ScriptBytecode") or []) if isinstance(s, dict)]


def _find_latent_resume(expr):
    """offset a latent call resumes at: the SkipOffsetConst inside its LatentActionInfo struct"""
    found = []

    def walk(o):
        if isinstance(o, dict):
            if o.get("Inst") == "EX_SkipOffsetConst" and "Value" in o:
                found.append(int(o["Value"]))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(expr)
    return found[0] if found else None


def _delay_seconds(params):
    for p in params or []:
        if isinstance(p, dict) and p.get("Inst") == "EX_FloatConst":
            return float(p.get("Value"))
    return None


def walk_event(ubergraph, entry):
    """follow the flow from `entry`: ([steps], [other], unconditional)"""
    stm = _statements(ubergraph)
    at = {int(s["StatementIndex"]): i for i, s in enumerate(stm)}
    steps, other = [], []
    todo, seen = [(entry, 0.0)], set()
    while todo:
        off, t = todo.pop(0)
        if (off, t) in seen or off not in at:
            if off not in at:
                other.append("jump to unknown offset %s" % off)
            continue
        seen.add((off, t))
        i = at[off]
        while i < len(stm):
            s = stm[i]
            inst = s.get("Inst", "")
            if inst in ("EX_PopExecutionFlow", "EX_Return", "EX_EndOfScript"):
                break
            if inst == "EX_Jump":
                todo.append((int(s["CodeOffset"]), t)); break
            if inst == "EX_Context":
                ce = s.get("ContextExpression") or {}
                ci = ce.get("Inst", "")
                fn = _fn(ce) if ce else ""
                if ci in ("EX_VirtualFunction", "EX_LocalVirtualFunction") and fn in MATINEE_OPS:
                    m = REF_RE.match(_nm(((s.get("ObjectExpression") or {}).get("Variable")) or {}))
                    steps.append({"t": t, "op": fn, "matinee": m.group("m") if m else "?"})
                    if not m:
                        other.append("matinee call on an object this reader cannot name")
                elif fn == "KismetSystemLibrary:Delay":
                    sec = _delay_seconds(ce.get("Parameters"))
                    resume = _find_latent_resume(ce)
                    if sec is None or resume is None:
                        other.append("Delay with a computed time or no resume address")
                    else:
                        todo.append((resume, t + sec))
                elif fn in HARMLESS_CALLS:
                    pass
                else:
                    other.append(fn or ci)
            elif inst in ("EX_PushExecutionFlow",):
                other.append("PushExecutionFlow")        # a flow stack the reader does not model: not proven
            else:
                other.append(inst[3:] if inst.startswith("EX_") else inst)
            i += 1
    return steps, sorted(set(other)), not other


def read(funcs):
    """funcs: the list of Function exports (level_funcs.json) -> list of event records"""
    uber = next((f for f in funcs if str(f.get("Name", "")).startswith("ExecuteUbergraph_")), None)
    out = []
    for f in funcs:
        name = str(f.get("Name", ""))
        mt = EVENT_RE.match(name)
        if not mt:
            continue
        entry = None
        for s in _statements(f):
            if s.get("Inst") in ("EX_VirtualFunction", "EX_LocalVirtualFunction", "EX_FinalFunction", "EX_LocalFinalFunction") and _fn(s).startswith("ExecuteUbergraph"):
                p = s.get("Parameters") or []
                if p and isinstance(p[0], dict) and "Value" in p[0]:
                    entry = int(p[0]["Value"])
        rec = {"volume": mt.group("vol"), "event": mt.group("ev"), "function": name, "entry": entry}
        if uber is None or entry is None:
            rec.update(steps=[], other=["no ubergraph entry"], unconditional=False)
        else:
            st, ot, ok = walk_event(uber, entry)
            rec.update(steps=st, other=ot, unconditional=ok)
        out.append(rec)
    return out


def main(argv):
    if not argv:
        print(__doc__); return 2
    funcs = json.load(open(argv[0], encoding="utf-8"))
    ev = read(funcs)
    for e in ev:
        print("%s %s unconditional=%s steps=%s other=%s" % (e["volume"], e["event"], e["unconditional"],
              ";".join("%s@%.1f %s" % (s["matinee"], s["t"], s["op"]) for s in e["steps"]), e["other"]))
    if len(argv) > 1:
        json.dump({"events": ev}, open(argv[1], "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
