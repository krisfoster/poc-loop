#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/tests"
python3 -B check.py
