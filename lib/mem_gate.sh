#!/usr/bin/env bash
# mem_gate.sh reserve|release|run|record|peak|status ...   (see mem_gate.py): the memory gate before every container start of this host
exec python3 "$(dirname "$(readlink -f "$0" 2>/dev/null || echo "$0")")/mem_gate.py" "$@"
