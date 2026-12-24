#!/usr/bin/env python3
"""t3d_to_dump.py <map.t3d> <out extract dir> [--source-umap <file>]

Uncooked-source path into mapsrc v1.  editor_export_t3d.py exports a real
(uncooked) map from the editor as T3D; this converts that text into the
dump-shaped export list (`actors.json`, same shape the cooked-pak dumper
writes: Type / Name / Outer / ClassPath / OuterIdx / Properties, references as
ObjectName + ObjectPath index) so `mapsrc.py export --origin uncooked-source`
handles real sources and reconstructed ones identically.

What a T3D carries that a cooked pak does not: the BSP SOURCE BRUSHES (every
ABrush with its builder and polygon list) and editor-only actors/components.
Brush polygons land in the brush Model object's `Polys`.
Pure python, no engine.
"""
import sys, os, re, json, hashlib

NUM = re.compile(r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$")
REFQ = re.compile(r"^(?:([A-Za-z0-9_./]+))?'\"?([^'\"]*)\"?'$")

def split_top(s, sep=","):
    out, depth, q, cur, i = [], 0, False, [], 0
    while i < len(s):
        c = s[i]
        if q:
            cur.append(c)
            if c == "\\" and i + 1 < len(s):
                cur.append(s[i + 1]); i += 1
            elif c == '"':
                q = False
        elif c == '"':
            q = True; cur.append(c)
        elif c == "(":
            depth += 1; cur.append(c)
        elif c == ")":
            depth -= 1; cur.append(c)
        elif c == sep and depth == 0:
            out.append("".join(cur)); cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur))
    return out

def top_eq(s):
    depth, q = 0, False
    for i, c in enumerate(s):
        if q:
            if c == '"' and s[i - 1] != "\\": q = False
        elif c == '"': q = True
        elif c == "(": depth += 1
        elif c == ")": depth -= 1
        elif c == "=" and depth == 0: return i
    return -1

class Ref(object):
    def __init__(self, cls, path):
        self.cls, self.path = cls, path

def unq(s):
    return s[1:-1].replace('\\"', '"').replace("\\\\", "\\").replace("\\n", "\n") if len(s) >= 2 and s[0] == '"' and s[-1] == '"' else s

def parse_val(s):
    s = s.strip()
    if s == "":
        return ""
    if s[0] == "(" and s[-1] == ")":
        inner = s[1:-1]
        if inner.strip() == "":
            return []
        parts = split_top(inner)
        if all(top_eq(p) > 0 and re.match(r"^\s*[A-Za-z_][\w ]*(\(\d+\))?\s*$", p[:top_eq(p)]) for p in parts):
            d = {}
            for p in parts:
                e = top_eq(p); k = p[:e].strip(); v = parse_val(p[e + 1:])
                mm = re.match(r"^(.*)\((\d+)\)$", k)
                if mm:
                    d.setdefault(mm.group(1), []).append(v)
                else:
                    d[k] = v
            return d
        return [parse_val(p) for p in parts]
    for fn in ("NSLOCTEXT", "LOCTEXT", "INVTEXT"):
        if s.startswith(fn + "(") and s.endswith(")"):
            a = [unq(x.strip()) for x in split_top(s[len(fn) + 1:-1])]
            if fn == "NSLOCTEXT" and len(a) == 3:
                return {"Namespace": a[0], "Key": a[1], "SourceString": a[2]}
            if fn == "LOCTEXT" and len(a) == 2:
                return {"Namespace": "", "Key": a[0], "SourceString": a[1]}
            return {"CultureInvariantString": a[-1]}
    if s[0] == '"' and s[-1] == '"':
        u = unq(s)
        m = re.match(r"^([A-Za-z0-9_./]+)'(.*)'$", u)
        if m:
            return Ref(m.group(1), m.group(2))
        return u
    m = re.match(r"^([A-Za-z0-9_./]+)'\"?([^'\"]*)\"?'$", s)
    if m:
        return Ref(m.group(1), m.group(2))
    if s in ("True", "False"):
        return s == "True"
    if s == "None":
        return None
    if NUM.match(s):
        return float(s) if ("." in s or "e" in s.lower()) else int(s)
    return s

def attrs(line):
    """Key=Value pairs of a Begin line (values may be quoted)"""
    d = {}
    for m in re.finditer(r'(\w+)=("(?:[^"\\]|\\.)*"|\S+)', line):
        d[m.group(1)] = unq(m.group(2))
    return d

def vec(s):
    return [float(x) for x in s.strip().split(",")]

def parse_t3d(text):
    lines = text.replace("\r\n", "\n").split("\n")
    pkg = None
    objs = []            # dicts: Type, Name, ClassPath, outer(index|None), Properties, extra
    def new(cls, name, outer):
        o = {"ClassPath": cls, "Name": name, "outer": outer, "Properties": {}, "decl": {}, "byname": {}}
        objs.append(o); return len(objs) - 1
    level = new("/Script/Engine.Level", "PersistentLevel", None)
    surfaces, stack = [], []       # stack of object indices
    i, n = 0, len(lines)
    def setprop(o, k, v):
        mm = re.match(r"^(.*)\((\d+)\)$", k)
        if mm:
            arr = o["Properties"].setdefault(mm.group(1), [])
            if not isinstance(arr, list):
                arr = o["Properties"][mm.group(1)] = []
            idx = int(mm.group(2))
            while len(arr) <= idx: arr.append(None)
            arr[idx] = v
        else:
            o["Properties"][k] = v
    while i < n:
        raw = lines[i]; s = raw.strip(); i += 1
        if not s:
            continue
        low = s.lower()
        if low.startswith("begin map"):
            pkg = attrs(s).get("Name"); continue
        if low.startswith("begin level") or low in ("end level", "end map"):
            continue
        if low.startswith("begin actor"):
            a = attrs(s)
            ai = new(a.get("Class"), a.get("Name"), level)
            if a.get("Archetype"): objs[ai]["ArchetypePath"] = re.sub(r"^.*?'(.*)'$", r"\1", a["Archetype"])
            if a.get("ParentActor"): objs[ai]["ParentActor"] = a["ParentActor"]
            stack.append(ai); continue
        if low == "end actor":
            stack.pop(); continue
        if low.startswith("begin object"):
            a = attrs(s); owner = stack[-1] if stack else level
            name = a.get("Name")
            oi = objs[owner]["byname"].get(name)
            if oi is None:
                oi = new(a.get("Class"), name, owner); objs[owner]["byname"][name] = oi
            elif a.get("Class") and not objs[oi]["ClassPath"]:
                objs[oi]["ClassPath"] = a["Class"]
            if a.get("Archetype") and "ArchetypePath" not in objs[oi]:
                objs[oi]["ArchetypePath"] = re.sub(r"^.*?'(.*)'$", r"\1", a["Archetype"])
            stack.append(oi); continue
        if low == "end object":
            stack.pop(); continue
        if low.startswith("begin brush"):
            a = attrs(s); owner = stack[-1]
            name = a.get("Name")
            oi = objs[owner]["byname"].get(name)
            if oi is None:
                oi = new("/Script/Engine.Model", name, owner); objs[owner]["byname"][name] = oi
            polys = []
            while i < n:
                t = lines[i].strip(); i += 1; tl = t.lower()
                if tl == "end brush":
                    break
                if tl.startswith("begin polygon"):
                    p = attrs(t); p["Vertices"] = []
                    while i < n:
                        u = lines[i].strip(); i += 1; ul = u.lower()
                        if ul == "end polygon":
                            break
                        k, _, rest = u.partition(" ")
                        if k == "Vertex": p["Vertices"].append(vec(rest))
                        elif k in ("Origin", "Normal", "TextureU", "TextureV"): p[k] = vec(rest)
                        else: p.setdefault("Other", []).append(u)
                    polys.append(p)
            if polys:
                objs[oi]["Polys"] = polys
            continue
        if low.startswith("begin surface"):
            sf = []
            while i < n and lines[i].strip().lower() != "end surface":
                sf.append(lines[i].strip()); i += 1
            i += 1
            if sf: surfaces.append(sf)
            continue
        if low.startswith("begin ") or low.startswith("end "):
            continue                      # foliage / other custom blocks: skipped
        if low.startswith("customproperties"):
            objs[stack[-1] if stack else level]["Properties"].setdefault("CustomProperties", []).append(s[len("CustomProperties"):].strip())
            continue
        e = top_eq(s)
        if e <= 0 or not stack:
            continue
        try:
            v = parse_val(s[e + 1:])
        except RecursionError:
            v = s[e + 1:]
        setprop(objs[stack[-1]], s[:e].strip(), v)
    return pkg, objs, level, surfaces

def to_exports(pkg, objs, level, surfaces):
    pkgleaf = pkg.rsplit("/", 1)[-1]
    def path(i):
        p = []
        while i is not None:
            p.append(objs[i]["Name"]); i = objs[i]["outer"]
        return list(reversed(p))
    bypath = {".".join(path(i)): i for i in range(len(objs))}
    def typ(i):
        return (objs[i]["ClassPath"] or "Object").rsplit(".", 1)[-1]
    def actor_of(i):
        while objs[i]["outer"] not in (None, level):
            i = objs[i]["outer"]
        return i
    stats = {"internal": 0, "external": 0, "unresolved": 0}
    def conv(v, owner):
        if isinstance(v, Ref):
            p = v.path
            cls = v.cls.rsplit(".", 1)[-1]
            if ":PersistentLevel" in p:
                tail = "PersistentLevel" + p.split(":PersistentLevel", 1)[1]
                j = bypath.get(tail)
                if j is not None:
                    stats["internal"] += 1
                    return {"ObjectName": "%s'%s:%s'" % (typ(j), pkgleaf, tail), "ObjectPath": "%s.%d" % (pkg, j)}
                stats["unresolved"] += 1
                return {"ObjectName": "%s'%s'" % (cls, p), "ObjectPath": pkg}
            if "/" not in p:                 # sub-object of the same actor, by name
                j = find_local(p, owner)
                if j is not None:
                    stats["internal"] += 1
                    return {"ObjectName": "%s'%s:%s'" % (typ(j), pkgleaf, ".".join(path(j))), "ObjectPath": "%s.%d" % (pkg, j)}
                stats["unresolved"] += 1
                return p
            stats["external"] += 1
            pk, _, inner = p.partition(".")
            return {"ObjectName": "%s'%s'" % (cls, inner.replace(":", ".") or pk.rsplit("/", 1)[-1]), "ObjectPath": pk}
        if isinstance(v, str) and owner is not None and re.match(r"^[A-Za-z_][\w]*$", v):
            return v
        if isinstance(v, list):
            return [conv(x, owner) for x in v]
        if isinstance(v, dict):
            return {k: conv(x, owner) for k, x in v.items()}
        return v
    def find_local(name, owner):
        a = actor_of(owner)
        todo = [a]
        while todo:
            k = todo.pop()
            j = objs[k]["byname"].get(name)
            if j is not None:
                return j
            todo.extend(objs[k]["byname"].values())
        return None
    # component-reference properties are written as bare quoted names
    COMPREF = re.compile(r"(Component|^RootComponent$|^AttachParent$|^Brush$|^BrushBuilder$)")
    ex = []
    for i, o in enumerate(objs):
        props = {}
        for k, v in o["Properties"].items():
            if isinstance(v, str) and COMPREF.search(k):
                j = find_local(v, i)
                if j is not None:
                    stats["internal"] += 1
                    v = {"ObjectName": "%s'%s:%s'" % (typ(j), pkgleaf, ".".join(path(j))), "ObjectPath": "%s.%d" % (pkg, j)}
            props[k] = conv(v, i)
        e = {"Type": typ(i), "Name": o["Name"],
             "Outer": objs[o["outer"]]["Name"] if o["outer"] is not None else None,
             "Class": "UScriptClass'%s'" % typ(i), "Properties": props,
             "ClassPath": o["ClassPath"], "ArchetypePath": o.get("ArchetypePath"),
             "OuterIdx": o["outer"] if o["outer"] is not None else -1, "Flags": 0}
        if "Polys" in o:
            e["Polys"] = o["Polys"]
        if o.get("ParentActor"):
            e["ParentActor"] = o["ParentActor"]
        if i == level and surfaces:
            e["Surfaces"] = surfaces
        ex.append(e)
    return ex, stats

def level_order(text, order_file):
    """The T3D exporter writes the level's actors grouped by class and by name, not in Level->Actors order - which
    is the CSG order of the brushes.  editor_export_t3d.py records the real order beside the T3D; the top-level
    actor blocks are put back into it here (actors it does not name - world settings, builder brush - stay in front)."""
    if not os.path.exists(order_file):
        return text
    rank = {n: i for i, n in enumerate(json.load(open(order_file))) if n}
    lines = text.split("\n"); head = []; blocks = []; tail = []; cur = None; ind = None
    for ln in lines:
        st = ln.lstrip(" "); sp = len(ln) - len(st)
        if cur is None:
            if st.startswith("Begin Actor ") and (ind is None or sp == ind):
                ind = sp; cur = [ln]
            else:
                (tail if blocks else head).append(ln)
        else:
            cur.append(ln)
            if sp == ind and st.rstrip("\r").strip() == "End Actor":
                blocks.append(cur); cur = None
    if cur: blocks.append(cur)
    def name(b):
        m_ = re.search(r" Name=(\"[^\"]*\"|\S+)", b[0]); return m_.group(1).strip('"') if m_ else ""
    old = [name(b) for b in blocks]
    blocks.sort(key=lambda b: rank.get(name(b), -1))     # not named: world settings and the builder brush, first in Level->Actors
    print("t3d level order: %d actor blocks, %d named by the level, %d moved" % (
        len(blocks), sum(1 for b in blocks if name(b) in rank), sum(1 for x, b in zip(old, blocks) if x != name(b))))
    return "\n".join(head + [ln for b in blocks for ln in b] + tail)

def main():
    src, out = sys.argv[1], sys.argv[2]
    raw = open(src, "rb").read()
    text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")
    text = level_order(text, src + ".order.json")
    pkg, objs, level, surfaces = parse_t3d(text)
    if not pkg:
        sys.exit("FATAL: no 'Begin Map Name=' in " + src)
    ex, stats = to_exports(pkg, objs, level, surfaces)
    os.makedirs(out, exist_ok=True)
    json.dump(ex, open(os.path.join(out, "actors.json"), "w"))
    if "--source-umap" in sys.argv:
        u = sys.argv[sys.argv.index("--source-umap") + 1]
        h = hashlib.sha256(open(u, "rb").read()).hexdigest()
        open(os.path.join(out, "pak.sha256"), "w").write(h + "\n")
        open(os.path.join(out, "pak.md5"), "w").write(hashlib.md5(open(u, "rb").read()).hexdigest() + "\n")
        open(os.path.join(out, "pak.name"), "w").write(os.path.basename(u) + "\n")
    nact = sum(1 for o in objs if o["outer"] == level)
    nbr = sum(1 for e in ex if "Polys" in e)
    open(os.path.join(out, "DONE"), "w").write("ok t3d actors=%d objects=%d brush_models=%d refs=%s\n" % (nact, len(ex), nbr, stats))
    print("t3d %s: package=%s actors=%d objects=%d brush models with polys=%d refs=%s" % (os.path.basename(src), pkg, nact, len(ex), nbr, stats))

if __name__ == "__main__":
    main()
