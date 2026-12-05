#!/usr/bin/env bash
# Stop the SubGuard server and any orphaned probe process.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$DIR/subguard_cli.py" stop "$@"
