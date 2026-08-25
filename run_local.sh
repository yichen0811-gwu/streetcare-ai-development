#!/bin/sh
set -eu

export OLLAMA_MODEL="${OLLAMA_MODEL:-qwen3:4b-instruct}"
export OLLAMA_URL="${OLLAMA_URL:-http://127.0.0.1:11434}"
export OLLAMA_KEEP_ALIVE="${OLLAMA_KEEP_ALIVE:-30m}"
export OLLAMA_DYNAMIC_QUESTIONS="${OLLAMA_DYNAMIC_QUESTIONS:-0}"
export OLLAMA_VALIDATE_ANSWERS="${OLLAMA_VALIDATE_ANSWERS:-1}"

exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
