#!/usr/bin/env bash
# Start the SubGuard local web GUI.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo "[!] python3 not found — run ./install.sh first" >&2
  exit 1
fi
exec python3 "$DIR/subguard_cli.py" serve "$@"
