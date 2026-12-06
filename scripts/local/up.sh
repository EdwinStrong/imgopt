#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$root"

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not running. Start Docker Desktop (or the daemon) and try again." >&2
  exit 1
fi

if [[ ! -f .env.local ]]; then
  cp .env.local.example .env.local
  echo "Created .env.local from .env.local.example"
fi

if [[ ! -d node_modules ]]; then
  pnpm install --frozen-lockfile
fi
pnpm --filter @imgopt/web build

"$root/scripts/local/build-worker.sh"
"$root/scripts/local/build-ocr.sh"

docker compose up -d --build floci api edge
docker compose --profile tools run --rm --build provision

for _ in $(seq 1 60); do
  if curl -fsS http://localhost:8080/healthz >/dev/null; then
    break
  fi
  sleep 2
done

echo
echo "imgopt local is ready: http://localhost:8080"
echo "Logs: docker compose logs -f edge api floci"
echo "Stop: ./scripts/local/down.sh"
