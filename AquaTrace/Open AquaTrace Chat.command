#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin"
export OCEAN_TRACE_OPEN_CHAT=1
exec ./start_local.sh
