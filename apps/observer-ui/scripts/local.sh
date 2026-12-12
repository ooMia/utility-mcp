#!/usr/bin/env bash
set -euo pipefail

export NODEPULSE_LOCAL=1
exec bash scripts/dev.sh
