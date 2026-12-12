#!/usr/bin/env bash
set -euo pipefail

# Use one source for availability and the on-demand product report.
default_db="${XDG_STATE_HOME:-$HOME/.local/state}/utility-mcp/measurement.sqlite3"
export NODEPULSE_MEASUREMENT_DB="${NODEPULSE_MEASUREMENT_DB-${UTILITY_MCP_MEASUREMENT_FILE-$default_db}}"
export NODEPULSE_LOCAL=1
exec bash scripts/dev.sh
