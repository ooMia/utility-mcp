set -eu
umask 077
cd -- "$(dirname -- "$0")/../../.."
export RF01_ROOT="${RF01_ROOT:-/tmp/rf01-concurrency-p01-20261208}"
if test -L "$RF01_ROOT"; then echo "Refusing symlink experiment root" >&2; exit 73; fi
if test -e "$RF01_ROOT"; then
  test -f "$RF01_ROOT/.rf01-owner" || { echo "Unowned existing experiment root" >&2; exit 73; }
else
  mkdir -m 700 "$RF01_ROOT"
  printf '%s\n' RF-01-CONC-P01 > "$RF01_ROOT/.rf01-owner"
fi
test "$(cat "$RF01_ROOT/.rf01-owner")" = RF-01-CONC-P01
mkdir -p "$RF01_ROOT"/{home,cache,config,state,tmp,fixtures,raw}
export HOME="$RF01_ROOT/home" XDG_CACHE_HOME="$RF01_ROOT/cache" XDG_CONFIG_HOME="$RF01_ROOT/config" XDG_STATE_HOME="$RF01_ROOT/state" TMPDIR="$RF01_ROOT/tmp"
export UV_CACHE_DIR="$RF01_ROOT/cache/uv" UV_PROJECT_ENVIRONMENT="$RF01_ROOT/venv" UV_PYTHON_DOWNLOADS=never
export UV_PYTHON="${RF01_PYTHON:-/home/mia/.local/share/uv/python/cpython-3.15.2+freethreaded-linux-x86_64-gnu/bin/python3.15}"
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.filemode GIT_CONFIG_VALUE_0=false
for name in ${!UTILITY_MCP_@}; do unset "$name"; done
export UTILITY_MCP_MEASUREMENT_FILE="$RF01_ROOT/state/measurement.sqlite3" UTILITY_MCP_RUN_ID=rf01-isolated RF01_CHECKOUT="$PWD"
export PATH="$UV_PROJECT_ENVIRONMENT/bin:/usr/bin:/bin"
exec "$@"
