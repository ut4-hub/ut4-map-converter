#!/usr/bin/env python3
"""Ground-truth ORACLE diff: score a reconstruction against REAL uncooked source.

  oracle_diff.py <truth.json> <recon.json> [--cooked <Map>-actors.json]
                 [--out report.json] [--top 25]

Both inputs come from oracle_dump.py (same UE5.8 editor object domain).
Turns "more correct" into numbers:

  actor recall      truth actors that exist in the reconstruction as the SAME
                    class at the same place (cook-stripped actors, e.g. BSP
                    source brushes, are reported separately: a cooked pak
                    never carried them, so no converter can score on them)
  transform exact   matched actors whose loc/rot/scale agree
  property fidelity truth-side non-default reflected properties (actor +
                    components, incl. component transforms + material slots)
                    that the reconstruction reproduces; properties of MISSING
                    actors count as lost
  spurious          non-default properties the reconstruction carries that
                    the source does not (drift we introduced)

and ranks the loss by class and by Class.Property so the biggest gaps are
fixed first.  Offline, pure python.
"""
import json, sys, re, math, argparse, collections

ap = argparse.ArgumentParser()
ap.add_argument("truth"); ap.add_argument("recon")
ap.add_argument("--cooked"); ap.add_argument("--out"); ap.add_argument("--top", type=int, default=25)
ap.add_argument("--explain", help="actor class: list its lost properties with examples")
A = ap.parse_args()
T = json.load(open(A.truth)); R = json.load(open(A.recon))

LOC_EXACT, LOC_NEAR = 0.5, 60.0
# Not source data: python aliases of another property (counted once), and
# values the 5.8 loader stamps on EVERY object upgraded from a 4.15 package
# (a freshly created object legitimately carries the new class default).
IGNORE_PROPS = {
    "modify_frequency", "brightness", "relative_translation", "relative_scale",   # aliases
    "evaluate_world_position_offset_in_ray_tracing", "auto_calculate_ortho_planes",
    "ortho_near_clip_plane", "ortho_width",                                        # load-upgrade stamps
}
def norm_props(p):
    return {k: norm_val(v) for k, v in p.items() if k not in IGNORE_PROPS}
def norm_val(v):
    # objects living inside the level (dynamic material instances made by a
    # construction script, sub-objects) are named after the MAP: compare by kind
    if isinstance(v, str) and ":PersistentLevel." in v:
        return "@level:" + v.rsplit(".", 1)[-1].rstrip("0123456789_")
    if isinstance(v, list):
        return [norm_val(x) for x in v]
    return v
NUMRE = re.compile(r"-?\d+\.?\d*(?:[eE][-+]?\d+)?")

def numeq(a, b):
    if isinstance(a, str) or isinstance(b, str): return a == b
    if a is None or b is None: return a == b
    return abs(a - b) <= max(1e-2, 1e-3 * max(abs(a), abs(b)))

def texteq(a, b):
    if a == b: return True
    na, nb = NUMRE.findall(a), NUMRE.findall(b)
    if len(na) != len(nb) or NUMRE.sub("#", a) != NUMRE.sub("#", b): return False
    return all(numeq(float(x), float(y)) for x, y in zip(na, nb))

def veq(a, b):
    if type(a) != type(b):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool):
            return numeq(a, b)
        return False
    if isinstance(a, float): return numeq(a, b)
    if isinstance(a, dict):
        if "_n" in a and "_n" in b:
            return len(a["_n"]) == len(b["_n"]) and all(numeq(x, y) for x, y in zip(a["_n"], b["_n"]))
        if "_s" in a and "_s" in b: return texteq(a["_s"], b["_s"])
        if a.keys() != b.keys(): return False
        return all(veq(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(veq(x, y) for x, y in zip(a, b))
    return a == b

def dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a["xf"]["loc"], b["xf"]["loc"])))

def xfeq(a, b):
    return (all(abs(x - y) <= 0.1 for x, y in zip(a["loc"], b["loc"])) and
            all(abs(((x - y + 180) % 360) - 180) <= 0.05 for x, y in zip(a["rot"], b["rot"])) and
            all(abs(x - y) <= 1e-3 * max(1.0, abs(x)) for x, y in zip(a["scale"], b["scale"])))

# ---- which truth actors did the cook strip? (never in the pak => unrecoverable)
cooked_names = None
if A.cooked:
    ck = json.load(open(A.cooked))
    cooked_names = {e.get("Name") for e in ck if e.get("Outer") == "PersistentLevel"}
def stripped(a):
    return cooked_names is not None and a["name"] not in cooked_names

# ---- actor matching: same class, greedy nearest
tr_by, rc_by = collections.defaultdict(list), collections.defaultdict(list)
for a in T["actors"]: tr_by[a["cls"]].append(a)
for a in R["actors"]: rc_by[a["cls"]].append(a)
pairs = []           # (truth, recon, dist)
t_un, used = [], set()
for cls, tl in tr_by.items():
    rl = rc_by.get(cls, [])
    cand = sorted(((dist(t, r), i, j) for i, t in enumerate(tl) for j, r in enumerate(rl)), key=lambda x: x[0])
    ti, rj = set(), set()
    for d, i, j in cand:
        if d > LOC_NEAR: break
        if i in ti or j in rj: continue
        ti.add(i); rj.add(j); pairs.append((tl[i], rl[j], d)); used.add(id(rl[j]))
    # singletons (WorldSettings-like / one-per-map actors) match regardless of position
    rest_t = [t for i, t in enumerate(tl) if i not in ti]
    rest_r = [r for j, r in enumerate(rl) if j not in rj]
    if len(tl) == 1 and len(rl) == 1 and rest_t:
        pairs.append((rest_t[0], rest_r[0], dist(rest_t[0], rest_r[0]))); used.add(id(rest_r[0])); rest_t = []
    t_un.extend(rest_t)
r_un = [r for r in R["actors"] if id(r) not in used]
# class-substituted: an unmatched truth actor with a recon actor of ANOTHER class at the same spot
subst, missing = [], []
for t in t_un:
    best = None
    for r in r_un:
        d = dist(t, r)
        if d <= LOC_EXACT and (best is None or d < best[0]): best = (d, r)
    (subst if best else missing).append((t, best[1] if best else None))

# ---- property scoring
stat = collections.Counter()
loss_cls = collections.Counter()          # truth props lost, by actor class
loss_prop = collections.Counter()         # by "CompClass.prop" -> count
loss_kind = collections.Counter()
spur_prop = collections.Counter()
examples = {}
explain = collections.Counter(); explain_ex = {}

def score_props(owner_cls, tp, rp, actor_cls, missing_all=False):
    tp, rp = norm_props(tp), norm_props(rp)
    for k, tv in tp.items():
        stat["truth_props"] += 1
        if not missing_all and k in rp and veq(tv, rp[k]):
            stat["props_ok"] += 1
        else:
            kind = "actor-missing" if missing_all else ("unset" if k not in rp else "different")
            loss_cls[actor_cls] += 1; loss_prop["%s.%s" % (owner_cls, k)] += 1; loss_kind[kind] += 1
            if A.explain == actor_cls:
                explain["%s.%s [%s]" % (owner_cls, k, kind)] += 1
                explain_ex.setdefault("%s.%s [%s]" % (owner_cls, k, kind), (tv, rp.get(k, "<unset>")))
            if not missing_all:
                examples.setdefault("%s.%s" % (owner_cls, k), (tv, rp.get(k, "<unset>")))
    if not missing_all:
        for k in rp:
            if k not in tp:
                stat["spurious_props"] += 1; spur_prop["%s.%s" % (owner_cls, k)] += 1
                examples.setdefault("+%s.%s" % (owner_cls, k), ("<default>", rp[k]))

def comp_props(c):
    p = dict(c.get("props", {}))
    if "rel" in c and not c.get("root"):
        for k in ("loc", "rot", "scale"): p["@rel_" + k] = {"_n": c["rel"][k]}
    if c.get("materials") is not None: p["@materials"] = c["materials"]
    if "instances" in c: p["@instances"] = c["instances"]
    return p

def score_actor(t, r):
    cls = t["cls"]
    score_props(cls, t.get("props", {}), (r or {}).get("props", {}), cls, r is None)
    rcs = {c["name"]: c for c in (r or {}).get("comps", [])}
    rby = collections.defaultdict(list)
    for c in (r or {}).get("comps", []): rby[c["cls"]].append(c)
    seen = set()
    for c in t.get("comps", []):
        stat["truth_comps"] += 1
        rc = rcs.get(c["name"])
        if rc is None or rc["cls"] != c["cls"]:
            same = [x for x in rby.get(c["cls"], []) if x["name"] not in seen]
            tsame = [x for x in t["comps"] if x["cls"] == c["cls"]]
            rc = same[0] if (len(same) >= 1 and len(tsame) == 1) else None
        if rc is None:
            if r is not None: stat["comps_missing"] += 1; loss_prop["%s.<component missing>" % c["cls"]] += 1
            score_props(c["cls"], comp_props(c), {}, cls, True)
            continue
        seen.add(rc["name"]); stat["comps_ok"] += 1
        score_props(c["cls"], comp_props(c), comp_props(rc), cls)
    if r is not None:
        for c in r.get("comps", []):
            if c["name"] not in seen: stat["comps_spurious"] += 1

rec_total = strip_total = 0
cls_tab = collections.defaultdict(lambda: collections.Counter())
for t, r, d in pairs:
    if stripped(t): strip_total += 1; cls_tab[t["cls"]]["stripped"] += 1; continue
    rec_total += 1; stat["matched"] += 1; cls_tab[t["cls"]]["matched"] += 1
    if xfeq(t["xf"], r["xf"]): stat["xf_exact"] += 1
    else:
        cls_tab[t["cls"]]["xf_off"] += 1
        examples.setdefault("xf:" + t["cls"], (t["xf"], r["xf"]))
    score_actor(t, r)
for t, r in subst:
    if stripped(t): strip_total += 1; cls_tab[t["cls"]]["stripped"] += 1; continue
    rec_total += 1; stat["substituted"] += 1; cls_tab[t["cls"]]["substituted:" + r["cls"]] += 1
    score_actor(t, None)
for t, _ in missing:
    if stripped(t): strip_total += 1; cls_tab[t["cls"]]["stripped"] += 1; continue
    rec_total += 1; stat["missing"] += 1; cls_tab[t["cls"]]["missing"] += 1
    score_actor(t, None)
extra = collections.Counter(r["cls"] for r in r_un)
subst_r = {id(r) for _, r in subst}
synthetic = collections.Counter(r["cls"] for r in r_un if id(r) not in subst_r)

# world settings
tw, rw = T.get("world_settings", {}), R.get("world_settings", {})
if tw: score_props(tw.get("cls", "WorldSettings"), tw.get("props", {}), rw.get("props", {}), "WorldSettings")

pct = lambda a, b: (100.0 * a / b) if b else 0.0
S = {
    "truth_actors": len(T["actors"]), "recon_actors": len(R["actors"]),
    "cook_stripped_actors": strip_total, "recoverable_actors": rec_total,
    "matched_same_class": stat["matched"], "substituted_other_class": stat["substituted"], "missing": stat["missing"],
    "synthetic_recon_actors": sum(synthetic.values()),
    "actor_recall_pct": round(pct(stat["matched"], rec_total), 2),
    "transform_exact_pct": round(pct(stat["xf_exact"], stat["matched"]), 2),
    "truth_components": stat["truth_comps"], "components_matched": stat["comps_ok"],
    "component_recall_pct": round(pct(stat["comps_ok"], stat["truth_comps"]), 2),
    "truth_props": stat["truth_props"], "props_reproduced": stat["props_ok"],
    "property_fidelity_pct": round(pct(stat["props_ok"], stat["truth_props"]), 2),
    "props_lost_by_kind": dict(loss_kind),
    "spurious_props": stat["spurious_props"],
}
S["oracle_score"] = round((S["actor_recall_pct"] + S["transform_exact_pct"] * S["actor_recall_pct"] / 100.0
                           + 2 * S["property_fidelity_pct"]) / 4.0, 2)
rep = {"summary": S,
       "by_class": {k: dict(v) for k, v in sorted(cls_tab.items())},
       "props_lost_by_actor_class": loss_cls.most_common(),
       "props_lost_by_property": loss_prop.most_common(),
       "spurious_by_property": spur_prop.most_common(),
       "synthetic_actor_classes": synthetic.most_common(),
       "examples": {k: [json.dumps(v[0])[:300], json.dumps(v[1])[:300]] for k, v in examples.items()}}
if A.out: json.dump(rep, open(A.out, "w"), indent=1)

print("ORACLE  truth=%s\n        recon=%s" % (T.get("map"), R.get("map")))
for k, v in S.items(): print("  %-26s %s" % (k, v))
print("\nPER-CLASS (recoverable truth actors that are not a clean match):")
for k, v in sorted(cls_tab.items(), key=lambda kv: -sum(n for s, n in kv[1].items() if s not in ("matched", "stripped"))):
    bad = {s: n for s, n in v.items() if s not in ("matched",)}
    if any(s != "stripped" for s in bad): print("  %-34s %s" % (k, dict(v)))
print("  cook-stripped (not in pak): %s" % dict(collections.Counter({k: v["stripped"] for k, v in cls_tab.items() if v["stripped"]})))
print("\nTOP PROPERTY LOSS by actor class:")
for k, n in loss_cls.most_common(A.top): print("  %6d  %s" % (n, k))
print("\nTOP PROPERTY LOSS by Class.property:")
for k, n in loss_prop.most_common(A.top):
    ex = examples.get(k)
    print("  %6d  %-58s %s" % (n, k, ("truth=%s | recon=%s" % (json.dumps(ex[0])[:70], json.dumps(ex[1])[:70])) if ex else ""))
print("\nTOP SPURIOUS (recon non-default, source default):")
for k, n in spur_prop.most_common(A.top):
    ex = examples.get("+" + k)
    print("  %6d  %-58s %s" % (n, k, ("recon=%s" % json.dumps(ex[1])[:80]) if ex else ""))
print("\nSYNTHETIC recon actors (no source counterpart): %s" % dict(synthetic.most_common(15)))

if A.explain:
    print("\nEXPLAIN %s:" % A.explain)
    for k, n in explain.most_common(60):
        ex = explain_ex[k]
        print("  %5d  %-60s truth=%s | recon=%s" % (n, k, json.dumps(ex[0])[:400], json.dumps(ex[1])[:400]))
