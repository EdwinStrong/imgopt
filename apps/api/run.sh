#!/usr/bin/env bash
set -euo pipefail

export PYTHONPATH="${LAMBDA_TASK_ROOT:-.}/src:${LAMBDA_TASK_ROOT:-.}/python:${LAMBDA_TASK_ROOT:-.}:/opt/python:${PYTHONPATH:-}"

exec python -m uvicorn imgopt.adapters.inbound.http.app:create_app \
  --factory \
  --host 0.0.0.0 \
  --port "${PORT:-8080}"
