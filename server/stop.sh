#!/usr/bin/env bash
# Stop all workshop services on the pod (the pod itself keeps running).
pkill -f "uvicorn gateway:app" || true
pkill -f "vllm serve" || true
echo "Stopped. To end billing and delete everything, TERMINATE the pod in the RunPod console."
