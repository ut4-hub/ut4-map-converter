#!/usr/bin/env bash
# map_name_ok.sh <Map>   (or:  . map_name_ok.sh; map_name_ok <Map>)
# THE ONE rule for a map name the build can carry, called BEFORE a claim / a build / a staging (batch59_worker.sh,
# batch59_worker_remote.sh, reconvert_map.sh, utcc_stage.sh).  The name goes into commandlet switches (-MAP=, -PACKAGE=), find
# patterns, container names and file names; the same character set is what rebake.sh refuses (its inline copy of the pattern
# must stay identical: test_map_name_ok.sh compares them).  "+" is allowed because rebake.sh passes it as -PACKAGE= /
# -PackageListFile=.  Anything else (spaces, brackets, parentheses, umlauts, "(1)") needs an alias directory name
# (<Map>__utccN, map_aliases.json).
# Prints "NAME-CHECK FAIL ..." to stderr and returns 1 when the name is refused; returns 0 silently otherwise.
MAP_NAME_BAD='*[!A-Za-z0-9_.+-]*'
map_name_ok() {
  local n="${1-}"
  [ -n "$n" ] || { echo "NAME-CHECK FAIL empty map name" >&2; return 1; }
  case "$n" in
    $MAP_NAME_BAD) echo "NAME-CHECK FAIL map name '$n' has a character the build cannot pass on (allowed: A-Z a-z 0-9 _ . + -): build it under an alias" >&2; return 1;;
    -*|.*) echo "NAME-CHECK FAIL map name '$n' starts with '-' or '.'" >&2; return 1;;
  esac
  return 0
}
[ "${BASH_SOURCE[0]}" = "$0" ] && { map_name_ok "$@"; exit $?; }
