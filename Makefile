.DEFAULT_GOAL := help
.PHONY: help install dev worker tests test-all typecheck services psql teardown seed ingest up

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

install: ## Install/sync dependencies into .venv
	uv sync

dev: ## Start FastAPI server with hot reload (port 8000)
	uv run main.py

worker: ## Start Celery background worker (needs Redis: make services)
	uv run celery -A app.workers.celery_app.celery_app worker --loglevel=info

tests: ## Run fast test suite — no LLM/API costs
	uv run pytest -m "not llm_eval"

test-all: ## Run everything including live LLM evaluations
	uv run pytest

typecheck: ## Static type checking with pyright
	uvx pyright@latest

services: ## Start Postgres + Redis containers
	docker compose up -d db redis

psql: ## Open a SQL shell inside the running Postgres container
	docker compose exec db psql -U clinic_user -d clinic_db

teardown: ## Stop and remove infrastructure containers
	docker compose down

seed: ## Seed the database with sample clinic data
	uv run python seed_db.py

ingest: ## Ingest clinic documents into the knowledge base
	uv run python scripts/ingest_docs.py

up: ## Start everything: Postgres+Redis -> wait -> seed -> ingest docs -> Celery worker + FastAPI
	docker compose up -d db redis
	@echo "==> Waiting for Postgres to be ready..."
	@n=0; until docker compose exec -T db pg_isready -U clinic_user -d clinic_db >/dev/null 2>&1; do \
		n=$$((n+1)); \
		if [ $$n -gt 30 ]; then echo "Postgres failed to become ready in time"; exit 1; fi; \
		sleep 1; \
	done
	@echo "==> Launching Celery worker (background) + FastAPI (foreground)"
	@worker_pid=""; \
	uv run celery -A app.workers.celery_app.celery_app worker --loglevel=info & \
	worker_pid=$$!; \
	trap 'kill $$worker_pid 2>/dev/null' EXIT INT TERM; \
	uv run main.py
