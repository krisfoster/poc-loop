#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -B -c "
import app
s = app.sign('k', b'x')
assert app.verify('k', s, b'x')
assert not app.verify('k', '00' * 32, b'x')
print('OK')
"
