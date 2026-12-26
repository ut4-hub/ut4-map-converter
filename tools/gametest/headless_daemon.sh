#!/bin/bash
# headless_daemon.sh start|stop|status DIR [extra headless_daemon.py args]: detached runner with a restart-on-crash loop.
# Survives the end of the session that started it (setsid).  One instance per DIR (flock in headless_daemon.py).
cmd=$1; dir=$2; shift 2; here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$dir"
case "$cmd" in
  start)
    if [ -f "$dir/supervisor.pid" ] && kill -0 "$(cat "$dir/supervisor.pid")" 2>/dev/null; then echo "already running"; exit 0; fi
    setsid nohup bash -c 'echo $$ > "$0/supervisor.pid"; while true; do python3 "$1/headless_daemon.py" --home "$0" "${@:2}" >> "$0/daemon.log" 2>&1; sleep 15; done' "$dir" "$here" "$@" >/dev/null 2>&1 &
    sleep 1; echo started ;;
  stop)
    # only a PID this script started, and only after its command line has been looked at
    own() { ps -o args= -p "$1" 2>/dev/null | grep -q "$2"; }
    sp=$(cat "$dir/supervisor.pid" 2>/dev/null); [ -n "$sp" ] && own "$sp" "supervisor.pid" && kill "$sp" 2>/dev/null
    # the python child holds the flock; its pid is in the heartbeat
    pid=$(sed -n 's/.*"pid": \([0-9]*\).*/\1/p' "$dir/heartbeat/heartbeat.json" 2>/dev/null); [ -n "$pid" ] && own "$pid" "headless_daemon.py" && kill "$pid" 2>/dev/null
    echo stopped ;;
  status) cat "$dir/heartbeat/heartbeat.json" 2>/dev/null || echo "no heartbeat" ;;
esac
