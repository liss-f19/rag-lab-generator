.PHONY: install test lint build up up-ollama models health user data restart errors down logs api worker web

# Models pulled by `make models`; override like `make models LLM_MODEL=qwen2.5:3b`.
EMBEDDING_MODEL ?= bge-m3
LLM_MODEL ?= qwen2.5:7b
# Role of the account created by `make user`.
ROLE ?= instructor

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

# The stack with the bundled Ollama service instead of Ollama on the host.
up-ollama:
	docker compose --profile ollama up --build --detach --wait

# Pull the models into the bundled Ollama service (about 6 GB, once).
models:
	docker compose exec ollama ollama pull $(EMBEDDING_MODEL)
	docker compose exec ollama ollama pull $(LLM_MODEL)

health:
	@docker compose ps
	@curl -fsS http://localhost:8000/api/v1/health && echo

# Create an account for the web client; prints a bearer token for scripts.
#   make user EMAIL=you@example.edu [ROLE=student]
# The password is asked for without echo, unless PASSWORD=... is given.
user:
	@test -n "$(EMAIL)" || { echo "Usage: make user EMAIL=you@example.edu [ROLE=$(ROLE)]"; exit 1; }
	@password='$(PASSWORD)'; \
	if [ -z "$$password" ]; then \
		printf 'Password for $(EMAIL) (at least 8 characters): '; \
		stty -echo 2>/dev/null; read -r password; stty echo 2>/dev/null; echo; \
	fi; \
	docker compose exec api rag-lab-generator create-user \
		--email "$(EMAIL)" --role "$(ROLE)" --password "$$password"

# What PostgreSQL holds; run before and after `make restart` to show persistence.
data:
	@docker compose exec -T postgres psql -U rag -d rag_lab -c " \
		SELECT (SELECT count(*) FROM courses) AS courses, \
		       (SELECT count(*) FROM source_documents) AS documents, \
		       (SELECT count(*) FROM document_chunks) AS fragments, \
		       (SELECT count(*) FROM assignments) AS assignments;"

# Restart every running service (Ollama too, if it runs), then wait for the API.
restart:
	docker compose --profile ollama restart
	@printf 'Waiting for the API to become healthy'; \
	for i in $$(seq 1 60); do \
		if curl -fsS http://localhost:8000/api/v1/health >/dev/null 2>&1; then \
			echo ' - ok'; exit 0; \
		fi; \
		printf '.'; sleep 2; \
	done; \
	echo ' - not healthy after 2 minutes; see `make logs`'; exit 1

# Errors in the API and worker logs; fails if there are any.
errors:
	@if docker compose logs --no-color api worker | grep -E 'ERROR|CRITICAL|Traceback'; then \
		exit 1; \
	else \
		echo 'No errors in the api and worker logs.'; \
	fi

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
