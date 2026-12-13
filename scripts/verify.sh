#!/usr/bin/env bash
# Unix wrapper. The canonical command is: python harness/verify.py
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 harness/verify.py "$@"
