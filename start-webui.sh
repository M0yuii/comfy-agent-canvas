#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "✦ Starting Comfy Agent Canvas WebUI..."
python3 webui/server.py --open
