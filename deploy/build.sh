#!/usr/bin/env bash
# Package locked WSL x86_64 environments without sending the checkout or credentials.
set -euo pipefail
umask 022
cd "$(dirname "$0")/.."
ctx=$(mktemp -d)
trap 'rm -rf -- "$ctx"' EXIT
r=$ctx/root
mkdir -p "$r/opt" "$r/usr/local/bin" "$r/app/backend"
uv sync --locked --no-dev
uv sync --project apps/observer-ui/backend --locked
npm --prefix apps/observer-ui ci --prefer-offline --no-audit --no-fund
npm --prefix apps/observer-ui run build
pack() {
  local base site
  base=$("$1/bin/python" -c 'import sys;print(sys.base_prefix)')
  site=$(cd "$1" && echo lib/python*/site-packages)
  cp -a "$base" "$r/opt/$2"
  cp -a "$1/$site/." "$r/opt/$2/$site/"
}
pack .venv runtime
pack apps/observer-ui/backend/.venv ui
site=$(echo "$r"/opt/runtime/lib/python*/site-packages)
rm -f "$site/utility_mcp.pth"
cp -r src/utility_mcp "$site/"
cp apps/observer-ui/backend/*.py "$r/app/backend/"
cp -r apps/observer-ui/dist "$r/app/"
cp deploy/web.py deploy/wal.py "$r/app/"
bin=$r/usr/local/bin
cp deploy/start-workspace "$bin/"
# Resolve the installed tools independently of the host's package manager.
sg=$(command -v ast-grep || true)
sg=${sg:-$(uv tool dir --bin)/ast-grep}
tunnel=${TUNNEL_BINARY:-$(command -v tunnel-client || true)}
if [[ -z ${TUNNEL_BINARY:-} && -n $tunnel ]]; then
  # Homebrew exposes a shell wrapper. Package its standalone executable.
  libexec=$(dirname "$(readlink -f "$tunnel")")/../libexec/tunnel-client
  if [[ -x $libexec ]]; then tunnel=$libexec; fi
fi
node_binary=$(node -p 'process.execPath')
if [[ -n ${NODE_DIR:-} ]]; then node_binary=$NODE_DIR/bin/node; fi
trail_dir=$(dirname "$node_binary")/../lib/node_modules/@trailhq/trail-code
if [[ ! -f $trail_dir/dist/bin/trail.js ]]; then
  trail_dir=$(npm root -g)/@trailhq/trail-code
fi
for tool in "$sg" "$tunnel" "$node_binary" "$trail_dir/dist/bin/trail.js"; do
  [[ -f $tool ]] || { echo "Install ast-grep, tunnel-client, Node and @trailhq/trail-code before building" >&2; exit 1; }
done
cp -L "$sg" "$bin/ast-grep"
cp -L "$tunnel" "$bin/tunnel-client"
cp -L "$node_binary" "$bin/node"
cp -r "$(readlink -f "$trail_dir")" "$r/opt/trail"
printf '#!/bin/sh\nexec /opt/runtime/bin/python3 -m utility_mcp.observation.live_usage "$@"\n' >"$bin/utility-mcp-usage"
chmod 755 "$bin/utility-mcp-usage" "$r/opt/trail/dist/bin/trail.js"
if [[ -n ${UTILITY_IMAGE_REVISION:-} ]]; then
  [[ $UTILITY_IMAGE_REVISION =~ ^[a-f0-9]{40}$ ]] || exit 2
  docker build -t "utility-mcp:$UTILITY_IMAGE_REVISION" \
    --label "org.opencontainers.image.revision=$UTILITY_IMAGE_REVISION" -f deploy/Dockerfile "$ctx"
else
  docker build -t utility-mcp:production -f deploy/Dockerfile "$ctx"
fi
