FROM debian:trixie-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends git ca-certificates libatomic1 libstdc++6 >/dev/null && rm -rf /var/lib/apt/lists/* && useradd -m -u 1000 utility
COPY root/ /
ENV PATH="/opt/runtime/bin:/usr/local/bin:/usr/bin:/bin" HOME=/home/utility PYTHONDONTWRITEBYTECODE=1 PYTHONSAFEPATH=1 PYTHONNOUSERSITE=1
RUN mkdir -p /workspace /state/production /observer && chown utility /workspace /state/production /observer && ln -s /opt/trail/dist/bin/trail.js /usr/local/bin/trail
USER utility
RUN python3 -c 'import sys,utility_mcp.server,ast_grep_py,pygit2;assert not sys._is_gil_enabled()' && trail --version && ast-grep --version && /opt/ui/bin/python3 -c 'import fastapi,uvicorn'
