#!/usr/bin/env bash
# note.sh known|broken <Map> "<sentence>"   ("" removes): one catalog sentence, committed and pushed
set -e; cd ~/ut4-publish/work/catalog-origsrc/f; git pull -q --rebase
F=docs/data/known-issues.json; [ "$1" = broken ] && F=docs/data/broken-59.json
python3 -I - "$F" "$2" "$3" <<'P'
import json,sys
p,m,t=sys.argv[1:]; raw=open(p).read(); d=json.loads(raw)
if t: d[m]=t
else: d.pop(m,None)
open(p,'w').write(json.dumps(d,indent=1,ensure_ascii=raw.isascii())+'\n')
P
git commit -qam "Catalog note: $2" && { git push -q origin HEAD:main || { git pull -q --rebase && git push -q origin HEAD:main; }; }; git status -sb | head -1
