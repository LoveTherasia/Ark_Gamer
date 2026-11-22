#!/usr/bin/env bash
set -euo pipefail

PYTHON="${PYTHON:-python3}"
if [[ -x ".venv/bin/python" ]]; then
  PYTHON=".venv/bin/python"
fi

echo "== ruff check =="
"$PYTHON" -m ruff check .

echo "== ruff format --check =="
"$PYTHON" -m ruff format --check .

echo "== pytest =="
"$PYTHON" -m pytest

echo "All checks passed."
