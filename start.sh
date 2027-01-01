#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if [ ! -d ".venv" ]; then
  echo "Khởi tạo Python virtualenv..."
  python3 -m venv .venv
  .venv/bin/pip install -r backend/requirements.txt
fi

if [ ! -d "frontend/dist" ]; then
  echo "Build giao diện Web UI..."
  (cd frontend && npm install && npm run build)
fi

echo "🧠 Khởi chạy My2Brain tại http://127.0.0.1:${MY2BRAIN_PORT:-8000}"
echo "📂 Thư mục Drop-Zone tự động: ${ROOT_DIR}/My2Brain_Data/00_Inbox"
exec .venv/bin/uvicorn backend.app.main:app --host "${MY2BRAIN_HOST:-127.0.0.1}" --port "${MY2BRAIN_PORT:-8000}"
