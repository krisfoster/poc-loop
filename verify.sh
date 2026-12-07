#!/bin/sh
# The repo's own check, the same four jobs the Python constitution names. The tests take about five minutes.
set -eu
cd "$(dirname "$0")"
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy --strict --disallow-any-explicit .
uv run --locked python -m pytest -q -p no:cacheprovider
