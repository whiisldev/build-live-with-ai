#!/usr/bin/env bash
# Start everything on the pod: vLLM (private), gateway (:4000), Open WebUI (:8080).
# Run from the kit's server folder after pod-setup.sh and make_keys.py:
#   bash start.sh
set -euo pipefail
cd "$(dirname "$0")"

MODEL="${MODEL:-Qwen/Qwen3-30B-A3B-Instruct-2507-FP8}"
SERVED_NAME="${SERVED_NAME:-qwen3-30b-a3b}"
# Keys stop working at this time (Winnipeg is UTC-6 in December)
EXPIRES_AT="${EXPIRES_AT:-2026-12-09T21:00:00-06:00}"
export HF_HOME=/workspace/hf
LOGS=/workspace/logs
mkdir -p "$LOGS"

[ -f keys.json ] || { echo "keys.json missing: run make_keys.py first"; exit 1; }
[ -f webui.key ] || { echo "webui.key missing: run make_keys.py first"; exit 1; }

wait_for() {  # url, name, seconds
  for _ in $(seq 1 "$3"); do
    if curl -sf "$1" >/dev/null 2>&1; then echo "   $2 is up"; return 0; fi
    sleep 1
  done
  echo "   $2 did not come up; check $LOGS"; return 1
}

if ! curl -sf http://127.0.0.1:8000/health >/dev/null 2>&1; then
  echo "== Starting vLLM (first start takes 2-5 minutes)"
  nohup /workspace/venv-vllm/bin/vllm serve "$MODEL" \
    --served-model-name "$SERVED_NAME" \
    --host 127.0.0.1 --port 8000 \
    --max-model-len 32768 \
    --max-num-seqs 64 \
    --gpu-memory-utilization 0.90 \
    > "$LOGS/vllm.log" 2>&1 &
fi
wait_for http://127.0.0.1:8000/health vLLM 900

if ! curl -sf http://127.0.0.1:4000/health >/dev/null 2>&1; then
  echo "== Starting gateway on :4000 (keys expire $EXPIRES_AT)"
  EXPIRES_AT="$EXPIRES_AT" KEYS_FILE="$PWD/keys.json" UPSTREAM=http://127.0.0.1:8000 \
    nohup /workspace/venv-gw/bin/uvicorn gateway:app --host 0.0.0.0 --port 4000 \
    --no-access-log > "$LOGS/gateway.log" 2>&1 &
fi
wait_for http://127.0.0.1:4000/health gateway 30

if ! curl -sf http://127.0.0.1:8080/health >/dev/null 2>&1; then
  echo "== Starting Open WebUI on :8080 (first start takes 1-3 minutes)"
  [ -f /workspace/webui-secret ] || head -c 32 /dev/urandom | base64 > /workspace/webui-secret
  DATA_DIR=/workspace/webui-data \
  WEBUI_SECRET_KEY="$(cat /workspace/webui-secret)" \
  WEBUI_NAME="MAIT UG Build Live" \
  ENABLE_OLLAMA_API=False \
  OPENAI_API_BASE_URL=http://127.0.0.1:4000/v1 \
  OPENAI_API_KEY="$(cat webui.key)" \
  DEFAULT_MODELS="$SERVED_NAME" \
  ENABLE_SIGNUP=True \
  DEFAULT_USER_ROLE=user \
  ENABLE_COMMUNITY_SHARING=False \
  ENABLE_EVALUATION_ARENA_MODELS=False \
  ENABLE_TAGS_GENERATION=False \
  ENABLE_FOLLOW_UP_GENERATION=False \
  ENABLE_AUTOCOMPLETE_GENERATION=False \
  RAG_FULL_CONTEXT=True \
  nohup /workspace/venv-webui/bin/open-webui serve --host 0.0.0.0 --port 8080 \
    > "$LOGS/webui.log" 2>&1 &
fi
wait_for http://127.0.0.1:8080/health "Open WebUI" 300

POD="${RUNPOD_POD_ID:-YOUR-POD-ID}"
echo
echo "All up."
echo "  Code track API:     https://$POD-4000.proxy.runpod.net/v1"
echo "  No-code workspace:  https://$POD-8080.proxy.runpod.net"
echo "Sign up in the workspace NOW: the first account becomes the admin."
