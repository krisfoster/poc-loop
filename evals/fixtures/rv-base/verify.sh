#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -B -c "
import app
assert len(app.sign('k', b'x')) == 64
print('OK')
"
