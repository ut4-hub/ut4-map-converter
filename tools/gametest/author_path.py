#!/usr/bin/env python3
"""author_path.py MAPSRC_DIR [FROM_POI TO_POI]     the easiest route through the AUTHOR's navigation graph (nav.json.gz of a map source), edge by edge.
Default POIs: UTBlitzFlagSpawner -> UTBlitzDeliveryPoint (Flag Run).  The route is the one with the lowest 'largest required jump' (ties: fewest hops), so a route that
needs a HighJump above the normal jump says so (the bot cannot take it without a dodge jump).  Prints the counts of edge kinds, then one line per hop
`from -> to kind[/RequiredJumpZ] | from pos | to pos` (positions are only known for nodes with a jump start).  Data only, stdlib only; reuses author_route.graph()."""
import heapq, os, sys, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "batch59", "check"))
import author_route as A


def route(g, src_poi, dst_poi):
    E, pois = g["edges"], g["pois"]
    find = lambda sub: [n for n, p in pois.items() if any(sub in q for q in p)]
    s, d = find(src_poi), find(dst_poi)
    if not s or not d: return None
    best = {n: (1e9, 0, None, None) for n in E}; pq = []
    for x in s: best[x] = (0, 0, None, None); heapq.heappush(pq, (0, 0, x))
    while pq:
        mj, h, u = heapq.heappop(pq)
        if (mj, h) > best[u][:2]: continue
        for v, k, rz in E.get(u, []):
            c = (max(mj, rz if k == "HighJump" else 0), h + 1)
            if v in best and c < best[v][:2]: best[v] = (c[0], c[1], u, k + ("/%d" % rz if rz else "")); heapq.heappush(pq, (c[0], c[1], v))
    x = d[0]
    if best[x][2] is None: return dict(reachable=False, hops=[])
    hops = []; n = x
    while best[n][2]: hops.append((best[n][2], n, best[n][3])); n = best[n][2]
    return dict(reachable=True, bottleneck=best[x][0], hops=list(reversed(hops)))


def main(argv):
    nav = A._load(os.path.join(argv[0], "bundle", "level", "nav.json.gz")); g = A.graph(nav)
    if g is None: print("no navigation graph"); return 1
    print("nodes %d, nodes with a position %d, edges %s" % (len(g["edges"]), len(g["pos"]), dict(collections.Counter(k for v in g["edges"].values() for _, k, _ in v))))
    r = route(g, *(argv[1:3] if len(argv) >= 3 else ("UTBlitzFlagSpawner", "UTBlitzDeliveryPoint")))
    if r is None or not r["reachable"]: print("no route"); return 0
    print("largest required jump on the route: %d, %d hops" % (r["bottleneck"], len(r["hops"])))
    P = lambda n: tuple(round(c) for c in g["pos"][n]) if n in g["pos"] else "?"
    for a, b, k in r["hops"]: print("  %s -> %s %s | from %s | to %s" % (a, b, k, P(a), P(b)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
