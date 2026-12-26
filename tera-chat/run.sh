#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -d .venv ]; then python3 -m venv .venv; .venv/bin/pip install -q -r requirements.txt; fi
[ -f .env ] || { cp .env.example .env; echo "أُنشئ .env — ضع TERA_API_KEY ثم شغّل مرة ثانية"; exit 1; }
PORT=$(grep -E '^APP_PORT=' .env | cut -d= -f2); PORT=${PORT:-8600}
echo "افتح http://127.0.0.1:$PORT"
exec .venv/bin/uvicorn app:app --host 127.0.0.1 --port "$PORT"
