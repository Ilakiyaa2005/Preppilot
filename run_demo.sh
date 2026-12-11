#!/usr/bin/env bash
set -euo pipefail

export PREP_MOCK="${PREP_MOCK:-1}"
echo "Starting PrepPilot on http://127.0.0.1:8000 (PREP_MOCK=$PREP_MOCK)..."
python -m uvicorn prep.main:app --host 127.0.0.1 --port 8000
