#!/bin/sh
# Runs the test modules under tests/ on Python 3.9, the floor in the constitution's P4.1. The 3.11 toolchain
# (./verify.sh) cannot see syntax newer than 3.9, so this is the check that the plugin scripts still parse and run there.
#
# Run it by hand, not from verify.sh or CI: 3.9 is outside the dev toolchain, and uv downloads it from GitHub when no
# 3.9 is installed. `--no-project` keeps `requires-python = ">=3.11"` in pyproject.toml out of the way, and only the
# standard library is used. Do not run it in an unattended session: the download is blocked there.
#
# Exit 0: every module ran and passed. Non-zero: a test failed, uv or Python 3.9 is unavailable, or the exclusion
# list below is stale.
set -eu

# Modules left out, one per line as "<module name>: <why>". A module is excluded only for a stated reason: it needs
# 3.11 or a third-party package. Empty on 2026-12-09, when the maintainer reported the whole suite passing on Python 3.9.6.
EXCLUDED='
'

cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
    echo "test-py39: uv is not installed, so Python 3.9 cannot be run. Install uv (https://docs.astral.sh/uv/) and run this again." >&2
    exit 2
fi

if ! uv run --python 3.9 --no-project python -c 'import sys; print("Python %d.%d.%d" % sys.version_info[:3])'; then
    echo "test-py39: Python 3.9 is unavailable: uv found no installed 3.9 and could not download one. Install Python 3.9 or allow uv network access, then run this again." >&2
    exit 2
fi

if printf '%s\n' "$EXCLUDED" | grep -v '^[[:space:]]*$' | grep -qv '^test_[A-Za-z0-9_]*: .\{1,\}'; then
    echo "test-py39: an EXCLUDED entry is not of the form '<module name>: <why>' (for example 'test_foo: needs 3.11'). Fix it in tools/test-py39.sh." >&2
    exit 2
fi

excluded_names=$(printf '%s\n' "$EXCLUDED" | sed -n 's/^\([A-Za-z0-9_]*\):.*/\1/p')

# The list cannot go stale: every name in it must still be a module under tests/.
for name in $excluded_names; do
    if [ ! -f "tests/$name.py" ]; then
        echo "test-py39: the exclusion list names $name, but tests/$name.py does not exist. Remove it from EXCLUDED in tools/test-py39.sh." >&2
        exit 2
    fi
done

modules=""
for file in tests/test_*.py; do
    name=$(basename "$file" .py)
    skip=0
    for ex in $excluded_names; do
        if [ "$ex" = "$name" ]; then
            skip=1
        fi
    done
    if [ "$skip" = 1 ]; then
        echo "test-py39: excluded $name: $(printf '%s\n' "$EXCLUDED" | sed -n "s/^$name: *//p")"
    else
        modules="$modules tests.$name"
    fi
done

# shellcheck disable=SC2086 # the module list is split on purpose
if uv run --python 3.9 --no-project python -m unittest $modules; then
    echo "test-py39: all tests passed on Python 3.9"
else
    echo "test-py39: a test failed on Python 3.9 (see the output above)" >&2
    exit 1
fi
