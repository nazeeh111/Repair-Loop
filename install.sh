#!/bin/sh
# Offline, project-local install. No package downloads or shell startup changes.
set -eu
cd "$(dirname "$0")"
exec "${PYTHON:-python3}" scripts/install.py "$@"
