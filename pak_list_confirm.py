#!/usr/bin/env python3
"""pak_list_confirm.py <UnrealPak -List output> < MISSING stems (lower-case, unrealtournament/content/... or engine/content/...)
Second, independent check of a 'missing' find: the names come from the pak's own directory listing (mount point + entry name), not from the extracted tree or the package reader.
Prints "<stems read> <stems really absent> <first three absent>"."""
import re, sys
raw = open(sys.argv[1], errors="replace").read()
m = re.search(r'mount point "([^"]*)"', raw); mp = (m.group(1) if m else "../../../").replace("../../../", "").lower()
names = {mp + n.lower() for n in re.findall(r'"([^"]+)" offset', raw)}
miss = [l.strip() for l in sys.stdin if l.strip()]
real = [x for x in miss if not any((x + e) in names for e in (".uasset", ".umap"))]
print(len(miss), len(real), " ".join(real[:3]))
