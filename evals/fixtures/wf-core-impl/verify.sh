#!/usr/bin/env bash
# Runs the unit tests through the locked environment.
set -euo pipefail
cd "$(dirname "$0")"
uv run --locked python -m pytest -q
