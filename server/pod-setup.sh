#!/usr/bin/env bash
# One-time install on the RunPod pod (about 10-20 minutes, mostly downloads).
# Run from the kit's server folder:   bash pod-setup.sh
set -euo pipefail

MODEL="${MODEL:-Qwen/Qwen3-30B-A3B-Instruct-2507-FP8}"
export HF_HOME=/workspace/hf
mkdir -p /workspace/logs

if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

echo "== 1/4  vLLM (model server)"
[ -d /workspace/venv-vllm ] || uv venv /workspace/venv-vllm --python 3.12
uv pip install --python /workspace/venv-vllm/bin/python vllm --torch-backend=auto

echo "== 2/4  Open WebUI (no-code workspace)"
[ -d /workspace/venv-webui ] || uv venv /workspace/venv-webui --python 3.11
uv pip install --python /workspace/venv-webui/bin/python open-webui

echo "== 3/4  Gateway + tools"
[ -d /workspace/venv-gw ] || uv venv /workspace/venv-gw --python 3.12
uv pip install --python /workspace/venv-gw/bin/python fastapi uvicorn httpx qrcode openai

echo "== 4/4  Downloading the model ($MODEL), about 31 GB"
/workspace/venv-vllm/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('$MODEL')"

nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
echo
echo "Setup done. Next: run make_keys.py (see RUN-SHEET), then:  bash start.sh"
