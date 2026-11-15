# hirepath-mcp

MCP server that tracks job applications. Runs over stdio; Postgres runs in Docker.

## Setup

```bash
cp .env.example .env          # set POSTGRES_PASSWORD
docker compose up -d --wait   # start Postgres
uv run alembic upgrade head   # apply migrations
```

## Run / inspect

```bash
npx @modelcontextprotocol/inspector uv run --directory "$PWD" hirepath-mcp
```

Config is read from environment variables, or from `.env` in the working directory (`uv run --directory` sets it to the project root).

## Migrations

```bash
uv run alembic revision --autogenerate -m "describe change"
uv run alembic upgrade head
uv run alembic downgrade -1
```
