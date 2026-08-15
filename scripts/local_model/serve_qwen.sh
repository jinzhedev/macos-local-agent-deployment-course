#!/bin/sh
set -eu

MODEL="${LOCAL_SECRETARY_MODEL:-mlx-community/Qwen3.5-9B-4bit}"
HOST="${LOCAL_SECRETARY_MODEL_HOST:-127.0.0.1}"
PORT="${LOCAL_SECRETARY_MODEL_PORT:-8081}"

exec uv run --extra local-model mlx_vlm.server \
  --model "$MODEL" \
  --host "$HOST" \
  --port "$PORT" \
  --max-tokens 512 \
  --max-kv-size 4096 \
  --max-num-seqs 1 \
  --log-progress-interval 10
