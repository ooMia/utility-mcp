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
cp -L "$(uv tool dir --bin)/ast-grep" "$bin/"
cp -L "${TUNNEL_BINARY:-$(brew --prefix tunnel-client)/libexec/tunnel-client}" "$bin/tunnel-client"
node_dir=${NODE_DIR:-$HOME/.local/share/vite-plus/js_runtime/node/$(node -p 'process.versions.node')}
cp -L "$node_dir/bin/node" "$bin/"
cp -r "$node_dir/lib/node_modules/@trailhq/trail-code" "$r/opt/trail"
printf '#!/bin/sh\nexec /opt/runtime/bin/python3 -m utility_mcp.observation.live_usage "$@"\n' >"$bin/utility-mcp-usage"
chmod 755 "$bin/utility-mcp-usage" "$r/opt/trail/dist/bin/trail.js"
if [[ -n ${UTILITY_IMAGE_REVISION:-} ]]; then
  [[ $UTILITY_IMAGE_REVISION =~ ^[a-f0-9]{40}$ ]] || exit 2
  docker build -t "utility-mcp:$UTILITY_IMAGE_REVISION" \
    --label "org.opencontainers.image.revision=$UTILITY_IMAGE_REVISION" -f deploy/Dockerfile "$ctx"
else
  docker build -t utility-mcp:production -f deploy/Dockerfile "$ctx"
fi
