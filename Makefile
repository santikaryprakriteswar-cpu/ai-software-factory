.PHONY: help setup api web test test-api test-web lint fmt up down logs chaos calm seed traffic jira-seed jira-dry metrics demo

help:          ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  %-12s %s\n",$$1,$$2}'

setup:         ## Install API (venv) and web dependencies
	cd apps/api && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
	cd apps/web && npm ci

api:           ## Run API with reload on :8000
	cd apps/api && .venv/bin/uvicorn app.main:app --reload

web:           ## Run web dev server on :5173
	cd apps/web && npm run dev

test: test-api test-web  ## Run all tests

test-api:
	cd apps/api && .venv/bin/pytest --cov=app --cov-report=term-missing

test-web:
	cd apps/web && npm test

lint:          ## Lint + typecheck everything
	cd apps/api && .venv/bin/ruff check . && .venv/bin/ruff format --check .
	cd apps/web && npm run lint && npm run typecheck

fmt:           ## Auto-format
	cd apps/api && .venv/bin/ruff format . && .venv/bin/ruff check --fix .

up:            ## Start full stack (db, api, web, prometheus)
	docker compose --profile observability up -d --build

down:
	docker compose down

logs:
	docker compose logs -f api

chaos:         ## Incident drill: 800ms latency + 20% errors
	CHAOS_ENABLED=true CHAOS_LATENCY_MS=800 CHAOS_ERROR_RATE=0.2 docker compose up -d api

calm:          ## End incident drill
	CHAOS_ENABLED=false docker compose up -d api

seed:          ## Load the Cirventis workspace + 12 months of engineering history into the running API
	python3 scripts/demo/seed_demo.py

traffic:       ## Generate 2 minutes of API traffic for Operations / Log Analyzer
	python3 scripts/demo/traffic.py --seconds 120 --rps 5

jira-dry:      ## Preview the Jira demo backlog
	python3 scripts/jira/seed.py --dry-run

jira-seed:     ## Create the Jira demo backlog (needs .env with JIRA_*)
	python3 scripts/jira/seed.py

metrics:       ## Engineering productivity report from GitHub (needs GITHUB_TOKEN)
	python3 scripts/metrics/eng_metrics.py --days 30

demo:          ## One-shot local demo: API + web (background), seed data, traffic
	@echo "Starting API on :8000 and web on :5173 (Ctrl+C to stop)"
	cd apps/api && .venv/bin/uvicorn app.main:app --port 8000 & \
	cd apps/web && npm run dev & \
	sleep 4 && python3 scripts/demo/seed_demo.py && python3 scripts/demo/traffic.py --seconds 60 && wait
