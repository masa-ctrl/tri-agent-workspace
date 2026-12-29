#!/bin/sh
# Create a project (wrapper for macOS, Linux and Git Bash).
# Usage: sh .devconfig/new-project.sh <category>/<project_name> [options]
# devctl.py does all the work. This script only passes the arguments on.
set -eu

SCRIPT_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)

for PYTHON in python3 python; do
    # Actually start it, to avoid old versions and Windows Store stubs that exist in name only.
    if "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
        exec "$PYTHON" "$SCRIPT_DIR/devctl.py" new-project "$@"
    fi
done

echo "Error: Python 3.9 or later was not found" >&2
exit 1
