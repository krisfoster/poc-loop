#!/usr/bin/env bash
set -euo pipefail
# The success check starts a container, so it needs a running Docker engine.
got="$(docker run --rm alpine:3.20 cat /etc/alpine-release)"
case "$got" in
  3.20.*) echo "check passed: the container ran Alpine $got" ;;
  *) echo "check failed: expected Alpine 3.20.x, got $got" >&2; exit 1 ;;
esac
