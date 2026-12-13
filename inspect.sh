#!/usr/bin/env bash
# Launch the MCP Inspector against this server (stdio).
# Usage: ./inspect.sh        (works from any directory)
set -euo pipefail

# Project root = the folder this script lives in, wherever it's called from.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if [[ ! -f .env ]]; then
  echo "No .env found. Create it first:  cp .env.example .env" >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "Docker isn't running. Start Docker Desktop and try again." >&2
  exit 1
fi

echo "==> Starting Postgres..."
docker compose up -d --wait

echo "==> Applying migrations..."
uv run alembic upgrade head

echo "==> Opening MCP Inspector (Ctrl+C to stop)..."
# MCP_TRANSPORT=stdio overrides any .env setting: the Inspector spawns the server and talks over stdio.
exec npx -y @modelcontextprotocol/inspector \
  -e MCP_TRANSPORT=stdio \
  uv run --directory "$ROOT" hirepath-mcp
