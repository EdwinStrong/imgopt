#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running. Start Docker Desktop (or the daemon) and try again." >&2
  exit 1
fi

mkdir -p build
docker build -f docker/local/worker-build/Dockerfile -t imgopt-worker-build .
docker run --rm -v "$root/build:/out" imgopt-worker-build

ls -lh build/worker.zip
