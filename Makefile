.PHONY: install test lint build up down logs api worker web

install:
	uv sync
	npm --prefix web ci

test:
	uv run pytest

lint:
	uv run pre-commit run --all-files

build:
	docker build -t rag-lab-generator .

up:
	docker compose up --build --detach --wait

down:
	docker compose --profile ollama down

logs:
	docker compose logs --follow

api:
	uv run rag-lab-generator api

worker:
	uv run rag-lab-generator worker

web:
	npm --prefix web run dev
