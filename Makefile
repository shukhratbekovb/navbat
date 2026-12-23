COMPOSE := docker compose
BACKEND := backend

-include .env
export

POSTGRES_USER ?= navbat
POSTGRES_DB   ?= navbat

.DEFAULT_GOAL := help
.PHONY: help env up down restart stop logs ps psql redis-cli db-reset \
        install sync add run lint format typecheck imports check test test-unit test-integration hooks clean \
        migrate migration migrate-down migrate-history migrate-check

help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

env: ## Create .env from .env.example (if missing)
	@test -f .env && echo ".env already exists" || (cp .env.example .env && echo ".env created")

# ---------- Infrastructure (docker) ----------

up: ## Start postgres and redis
	$(COMPOSE) up -d --wait

down: ## Stop and remove containers
	$(COMPOSE) down

stop: ## Stop containers without removing them
	$(COMPOSE) stop

restart: down up ## Restart containers

logs: ## Follow logs (make logs s=postgres)
	$(COMPOSE) logs -f $(s)

ps: ## Show container status
	$(COMPOSE) ps

psql: ## Open psql shell
	$(COMPOSE) exec postgres psql -U $(POSTGRES_USER) -d $(POSTGRES_DB)

redis-cli: ## Open redis-cli shell
	$(COMPOSE) exec redis redis-cli

db-reset: ## Remove containers AND volumes (all data is lost)
	@read -p "Delete all postgres/redis data? [y/N] " ans && [ "$$ans" = "y" ]
	$(COMPOSE) down -v

# ---------- Backend (uv) ----------

install: sync ## Alias for sync

sync: ## Install backend dependencies
	cd $(BACKEND) && uv sync

add: ## Add backend dependency (make add p=fastapi)
	cd $(BACKEND) && uv add $(p)

HOST ?= 127.0.0.1
PORT ?= 8000

run: ## Run backend with autoreload (make run PORT=8080)
	cd $(BACKEND) && uv run uvicorn navbat.main:app --reload --host $(HOST) --port $(PORT)

lint: ## Lint backend with ruff
	cd $(BACKEND) && uv run ruff check .

format: ## Format backend with ruff
	cd $(BACKEND) && uv run ruff format . && uv run ruff check --fix .

typecheck: ## Type-check backend with mypy
	cd $(BACKEND) && uv run mypy

imports: ## Check architecture contracts (import-linter)
	cd $(BACKEND) && uv run lint-imports

check: lint typecheck imports test ## Lint + typecheck + import contracts + tests

test: ## Run backend tests
	cd $(BACKEND) && uv run pytest

test-unit: ## Run only unit tests (no Docker needed)
	cd $(BACKEND) && uv run pytest -m "not integration"

test-integration: ## Run only integration tests (needs Docker)
	cd $(BACKEND) && uv run pytest -m integration

hooks: ## Install pre-commit git hooks
	cd $(BACKEND) && uv run pre-commit install -c ../.pre-commit-config.yaml

# ---------- Migrations (Alembic) ----------

migrate: ## Apply all migrations (upgrade head)
	cd $(BACKEND) && uv run alembic upgrade head

migration: ## Autogenerate migration from models (make migration m="create bookings")
	@test -n "$(m)" || (echo 'Usage: make migration m="describe change"' && exit 1)
	cd $(BACKEND) && uv run alembic revision --autogenerate -m "$(m)"

migrate-down: ## Roll back one migration
	cd $(BACKEND) && uv run alembic downgrade -1

migrate-history: ## Show migration history
	cd $(BACKEND) && uv run alembic history --verbose

migrate-check: ## Fail if models differ from migrations
	cd $(BACKEND) && uv run alembic check

clean: ## Remove python caches
	find $(BACKEND) -type d \( -name __pycache__ -o -name .pytest_cache -o -name .ruff_cache -o -name .mypy_cache \) -prune -exec rm -rf {} +
