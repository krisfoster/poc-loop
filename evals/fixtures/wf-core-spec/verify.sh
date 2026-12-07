#!/bin/sh
# The project's one check: the unit tests.
set -eu
python3 -m unittest discover -s tests -t .
