.PHONY: up down build logs seed smoke test lint fmt

up:
	docker compose up -d --build

down:
	docker compose down -v

build:
	docker compose build

logs:
	docker compose logs -f --tail=200

seed:
	docker compose run --rm --no-deps -e DATABASE_URL=postgresql://savora:savora@postgres:5432/savora \
		orchestrator-agent python -m scripts.seed_db

smoke:
	bash scripts/smoke_test.sh

test:
	pip install -q -r shared/requirements-dev.txt
	pytest -q shared services tests --maxfail=1

lint:
	ruff check shared services tests
	black --check shared services tests

fmt:
	ruff check --fix shared services tests
	black shared services tests
