#!/usr/bin/env bash
# SessionStart hook: make the connector runnable in a fresh web session.
# Installs Python deps so `python -m monday_crm.cli ...` works immediately.
set -euo pipefail

cd "$(dirname "$0")/.."

if command -v python >/dev/null 2>&1; then
  PY=python
elif command -v python3 >/dev/null 2>&1; then
  PY=python3
else
  echo "setup: no python interpreter found" >&2
  exit 0  # don't block the session; surface the issue and continue
fi

"$PY" -m pip install --quiet --disable-pip-version-check -r requirements.txt \
  || echo "setup: 'pip install -r requirements.txt' failed (continuing)" >&2

echo "setup: monday_crm ready ($("$PY" --version 2>&1))"
