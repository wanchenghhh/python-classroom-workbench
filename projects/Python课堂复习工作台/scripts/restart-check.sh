#!/usr/bin/env bash
set -eu
product="$(cd "$(dirname "$0")/.." && pwd)"
python="$product/backend/.venv/bin/python"
case "$(uname -s)" in
  MINGW*|MSYS*)
    python="$product/backend/.venv/Scripts/python.exe"
    export RESTART_CHECK_DIR="$(cygpath -aw "$RESTART_CHECK_DIR")"
    ;;
esac

cd "$product/backend"
exec "$python" ../scripts/restart_check.py "$@"
