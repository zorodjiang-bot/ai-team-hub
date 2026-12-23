#!/usr/bin/env bash
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST="127.0.0.1"
PORT="8765"

if [[ "${1:-}" == "--lan" ]]; then
  HOST="0.0.0.0"
fi

echo "Starting AI Team Hub at http://${HOST}:${PORT} ..."
exec python3 "${SCRIPT_DIR}/cli.py" serve --host "${HOST}" --port "${PORT}"
