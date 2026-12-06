#!/usr/bin/env bash
# Offline verification for sy300-mcp: never touches MIDI hardware.
set -euo pipefail
cd "$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
.venv/bin/pytest -q
echo "==> All checks passed."
