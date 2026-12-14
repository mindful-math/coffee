#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec venv/bin/python roaster_locations.py "$@"
