#!/usr/bin/env bash
# test_convert_calls.sh: every script convert_map.sh and rebake.sh call as $W/<name> exists in this repo (a call to a file that exists
# on no host - patch_stairreach.py, 2026-12-25 - runs the editor on nothing and repeats a QA for nothing).  bash test_convert_calls.sh
cd "$(dirname "$0")"; fail=0
for t in convert_map.sh rebake.sh; do
  for f in $(grep -v '^\s*#' $t | grep -oE '\$W/[A-Za-z0-9_]+\.(py|sh)' | sed 's#\$W/##' | sort -u); do
    if [ -f "$f" ] || [ -f "tools/batch59/$f" ]; then :; else echo "FAIL $t calls $f, which is not in the repo"; fail=$((fail+1)); fi
  done
done
grep -v '^\s*#' convert_map.sh | grep -q patch_stairreach && { echo "FAIL convert_map.sh still calls patch_stairreach.py"; fail=$((fail+1)); }
bash -n convert_map.sh || fail=$((fail+1))
[ $fail = 0 ] && echo "ok   every called script exists; no patch_stairreach call"
echo "$fail failed"; exit $((fail>0))
