#!/usr/bin/env bash
# test_preflight_name.sh: the preflight's container name carries the worker id.  With one fixed name ("<prefix>-preflight") the second lane of a host that
# starts its job while another lane's preflight runs fails with "Conflict. The container name is already in use" and the job is refused (2026-12-26: a lane lost four claims that way).
HERE="$(cd "$(dirname "$0")" && pwd)"; f="$HERE/rootless/rootless_preflight.sh"
n=$(grep -c -- '--name "\$RL_PREFIX-preflight-w\$RL_WORKER_ID"' "$f"); o=$(grep -c -- '--name "\$RL_PREFIX-preflight"' "$f")
r=$(grep -c "docker rm -f \"\$RL_PREFIX-preflight-w\$RL_WORKER_ID\"" "$f")
[ "$n" = 1 ] && [ "$o" = 0 ] && echo "PASS preflight container name has the worker id" || { echo "FAIL preflight container name (with id: $n, fixed name: $o)"; exit 1; }
