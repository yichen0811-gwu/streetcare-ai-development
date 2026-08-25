#!/usr/bin/env bash
set -euo pipefail

export PUBLIC_DEMO_MODE=1
: "${PUBLIC_DEMO_PASSWORD:?Set PUBLIC_DEMO_PASSWORD before starting the public demo}"
export OLLAMA_MODEL="${OLLAMA_MODEL:-qwen3:4b-instruct}"
export OLLAMA_URL="${OLLAMA_URL:-http://127.0.0.1:11434}"
export OLLAMA_KEEP_ALIVE="${OLLAMA_KEEP_ALIVE:-30m}"
export OLLAMA_DYNAMIC_QUESTIONS="${OLLAMA_DYNAMIC_QUESTIONS:-0}"
export OLLAMA_VALIDATE_ANSWERS="${OLLAMA_VALIDATE_ANSWERS:-1}"
export DEMO_MAX_SESSIONS="${DEMO_MAX_SESSIONS:-200}"
export DEMO_RATE_LIMIT="${DEMO_RATE_LIMIT:-120}"

exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${DEMO_PORT:-8001}"
