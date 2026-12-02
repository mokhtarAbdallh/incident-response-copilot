# Recipes are kept shell-neutral (no ;, &&, or sh-only syntax) so they work under
# GNU make on Windows (cmd.exe) as well as Linux/macOS/CI (sh).

# Keep uv's managed Python inside the project (gitignored). See README "Windows note".
export UV_PYTHON_INSTALL_DIR := $(CURDIR)/.uv-python
export UV_LINK_MODE := copy

.PHONY: help install up down db-check ingest test lint fmt eval mcp-metrics mcp-runbooks mcp-smoke inspect-metrics inspect-runbooks demo

help:
	@echo "make install   - create .venv and install deps (uv sync)"
	@echo "make up        - start Postgres+pgvector and wait until healthy"
	@echo "make down      - stop containers (data volume kept)"
	@echo "make db-check  - print installed pgvector version"
	@echo "make ingest    - chunk + embed runbooks into pgvector (needs make up)"
	@echo "make test      - run pytest"
	@echo "make lint      - ruff check + format check"
	@echo "make fmt       - ruff auto-fix + format"
	@echo "make eval      - run every eval/eval_*.py and print metrics"
	@echo "make demo      - start the 3 A2A agents and triage a demo alert (ARGS=--approve|--reject)"
	@echo "make mcp-smoke - spawn both MCP servers over stdio and call every tool"
	@echo "make inspect-metrics / inspect-runbooks - open the MCP Inspector (needs Node)"

install:
	uv sync

up:
	docker compose up -d --wait

down:
	docker compose down

db-check:
	docker compose exec -T db psql -U irc -d irc -tAc "SELECT 'pgvector ' || extversion FROM pg_extension WHERE extname='vector'"

ingest:
	uv run python -m irc.rag.ingest

test:
	uv run pytest

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff check --fix .
	uv run ruff format .

eval:
	uv run python eval/run_all.py

mcp-metrics:
	uv run python -m irc.mcp_servers.metrics

mcp-runbooks:
	uv run python -m irc.mcp_servers.runbooks

mcp-smoke:
	uv run python scripts/mcp_smoke.py

inspect-metrics:
	npx @modelcontextprotocol/inspector uv run python -m irc.mcp_servers.metrics

inspect-runbooks:
	npx @modelcontextprotocol/inspector uv run python -m irc.mcp_servers.runbooks

demo:
	uv run python scripts/demo.py $(ARGS)
