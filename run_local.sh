#!/usr/bin/env bash
# Export and verify static weather explorer data, then serve site/ on the local network.

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ -x ".venv/bin/python" ]]; then
    PYTHON=".venv/bin/python"
else
    PYTHON="python3"
fi

echo "Building and verifying static JSON data..."
"$PYTHON" scripts/export_static.py --verify

echo ""
echo "Serving site/ at http://127.0.0.1:8000 (LAN: http://0.0.0.0:8000)"
if command -v hostname >/dev/null 2>&1; then
    for ip in $(hostname -I 2>/dev/null || true); do
        if [[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ && "$ip" != 127.* ]]; then
            echo "  Phone / LAN URL: http://${ip}:8000"
        fi
    done
fi
echo "Press Ctrl+C to stop."
exec "$PYTHON" -m http.server 8000 --bind 0.0.0.0 --directory site
