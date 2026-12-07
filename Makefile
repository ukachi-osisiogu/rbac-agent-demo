.PHONY: help env setup up down logs reset test lint fmt dev seed requirements

help:          ## Show available commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

env:           ## Create .env from the template (does not overwrite)
	@test -f .env || (cp .env.example .env && echo "Created .env - add your LLM_API_KEY")

setup: env     ## Create .venv and install all dependencies from uv.lock
	uv sync --frozen

up: env        ## Build and start PocketBase + agent with Docker Compose
	docker compose up --build -d
	@echo "Chat UI:          http://localhost:8000"
	@echo "PocketBase admin: http://localhost:8090/_/"

down:          ## Stop the services (keeps data)
	docker compose down

logs:          ## Follow service logs
	docker compose logs -f

reset:         ## Stop and delete all data volumes (users and database are re-seeded next start)
	docker compose down -v

test:          ## Run the test suite (no Docker or API key needed)
	uv run pytest -q

lint:          ## Lint and check formatting
	uv run ruff check .
	uv run ruff format --check .

fmt:           ## Auto-format
	uv run ruff format .
	uv run ruff check --fix .

dev: env       ## Run PocketBase in Docker and the agent locally with hot reload
	docker compose up --build -d pocketbase
	uv run uvicorn rbac_agent.main:create_app --factory --reload --port 8000

seed:          ## Create and seed the local SQLite database
	uv run rbac-agent-seed

requirements:  ## Regenerate requirements.txt from uv.lock (for pip users)
	uv export --frozen --no-dev --no-hashes --no-emit-project -o requirements.txt
