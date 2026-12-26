#!/bin/bash
# merges mapsrc-59 into main with the noreply address (GitHub's merge API would write the account's private address)
set -u
R=$HOME/ut4-publish/merge-mapsrc.git
URL=https://github.com/ut4-hub/ut4-map-sources
N=itpick; M=13190002+itpick@users.noreply.github.com
[ -d "$R" ] || git clone -q --bare --filter=blob:none "$URL" "$R" || exit 1
cd "$R" || exit 1
for try in 1 2 3; do
  git fetch -q origin +main:refs/remotes/origin/main +mapsrc-59:refs/remotes/origin/mapsrc-59 || exit 1
  a=$(git rev-parse refs/remotes/origin/main); b=$(git rev-parse refs/remotes/origin/mapsrc-59)
  git merge-base --is-ancestor "$b" "$a" && { echo "merge: nothing to do"; exit 0; }
  if git merge-base --is-ancestor "$a" "$b"; then c=$b; else
    t=$(git merge-tree --write-tree "$a" "$b") || { echo "merge: CONFLICT mapsrc-59 -> main, nothing pushed"; exit 1; }
    c=$(GIT_AUTHOR_NAME=$N GIT_AUTHOR_EMAIL=$M GIT_COMMITTER_NAME=$N GIT_COMMITTER_EMAIL=$M git commit-tree "$t" -p "$a" -p "$b" -m "mapsrc 5.9: merge published maps ($(date -u +%FT%TZ))") || exit 1
  fi
  if [ "${1:-}" = --dry ]; then echo "dry: $c"; git show -s --format='%an %ae | %cn %ce | %s' "$c"; git diff --stat "$a" "$c" | tail -n 1; exit 0; fi
  git push -q origin "$c:refs/heads/main" && { echo "merged mapsrc-59 -> main $c"; exit 0; }
  sleep 3
done
echo "merge: push failed three times"; exit 1
