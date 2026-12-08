#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -e .venv/bin/python ]]; then
  python3 -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.txt
echo 'Abre http://127.0.0.1:8550 en el navegador si no se abre automáticamente.'
exec .venv/bin/python iniciar.py
