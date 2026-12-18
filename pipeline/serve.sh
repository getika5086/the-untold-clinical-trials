#!/bin/sh
# Rebuild the site from the cards, then serve it at http://localhost:8000
cd "$(dirname "$0")" || exit 1
python3 -m tested.site --snapshot 2026-12-10 > /dev/null || exit 1
echo "Open http://localhost:8000  (Ctrl+C to stop)"
exec python3 -m http.server "${1:-8000}" --bind 127.0.0.1 -d site
