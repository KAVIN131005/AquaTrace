#!/bin/sh
set -eu
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:/usr/sbin"
cd "$(dirname "$0")"
root=$(pwd -P)
stop_server() {
  port=$1
  folder=$2
  name=$3
  for pid in $(lsof -nP -t -iTCP:"$port" -sTCP:LISTEN 2>/dev/null || true); do
    info=$(lsof -a -p "$pid" -d cwd -Fcn 2>/dev/null || true)
    cwd=$(printf '%s\n' "$info" | sed -n 's/^n//p')
    proc=$(printf '%s\n' "$info" | sed -n 's/^c//p')
    [ "$cwd" = "$folder" ] || continue
    case "$proc" in "$name"*) ;; *) continue ;; esac
    echo "Stopping AquaTrace on port $port (PID $pid)"
    kill -TERM "$pid"
    for attempt in 1 2 3 4 5 6 7 8 9 10; do
      if ! lsof -a -p "$pid" -iTCP:"$port" -sTCP:LISTEN -t >/dev/null 2>&1; then break; fi
      sleep 0.5
    done
  done
}
[ -f "$root/api.py" ] && [ -x "$root/start_local.sh" ] || exit 1
stop_server 5187 "$root/ocean-trace-web" node
for port in 8001 8002; do
  stop_server "$port" "$root" Python
  stop_server "$port" "$root" python
done
exec ./start_local.sh
