#!/usr/bin/env bash
# Runs the ledger's unit tests.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m unittest discover -s tests
