#!/usr/bin/env bash

# Read the exact source passed to the existing image build. A missing VERSION
# belongs to pre-versioning commits; a malformed or changed file stops the build.
rider_source_version() {
    local source=$1 revision=$2
    test "$(git -C "$source" rev-parse HEAD)" = "$revision" || return 1
    "${RIDER_PYTHON:-python3}" - "$source" "$revision" <<'PY'
import re
import subprocess
import sys
from pathlib import Path

root, revision = sys.argv[1:]
path = Path(root, 'src', 'VERSION')
tracked = subprocess.run(
    ['git', '-C', root, 'ls-tree', revision, '--', 'src/VERSION'],
    check=True, capture_output=True,
).stdout
if not tracked:
    if path.exists():
        sys.exit('The checked out Rider VERSION is untracked.')
    print('unknown')
    sys.exit(0)
version = subprocess.check_output(['git', '-C', root, 'show', f'{revision}:src/VERSION'])
if path.is_symlink() or path.read_bytes().replace(b'\r\n', b'\n') != version.replace(b'\r\n', b'\n'):
    sys.exit('The checked out Rider VERSION differs from the source commit.')
if not re.fullmatch(rb'(0|[1-9][0-9]{0,4})(\.(0|[1-9][0-9]{0,4})){2}(\r?\n)?', version):
    sys.exit('Invalid Rider VERSION.')
if any(int(part) > 65534 for part in version.strip().split(b'.')):
    sys.exit('Rider VERSION segment is out of range.')
print(version.strip().decode('ascii'))
PY
}
