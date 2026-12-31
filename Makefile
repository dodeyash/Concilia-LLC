PYTHON_ENV := .venv.nosync
PYTHON := $(PYTHON_ENV)/bin/python

.PHONY: install dev-web dev-api worker-health test lint build

install:
	npm install
	python3 -m venv $(PYTHON_ENV)
	$(PYTHON) -m pip install -e './services/core[dev]' -e './workers/receipt[dev]'

dev-web:
	npm run dev --workspace web

dev-api:
	$(PYTHON) -m uvicorn core_api.main:app --app-dir services/core/src --reload --port 8000

worker-health:
	$(PYTHON) -m receipt_worker --health

test:
	npm run lint --workspace web
	npm run build --workspace web
	$(PYTHON) -m pytest services/core/tests workers/receipt/tests

lint:
	npm run lint --workspace web
	$(PYTHON) -m ruff check services/core workers/receipt

build:
	npm run build --workspace web
	$(PYTHON) -m compileall -q services/core/src workers/receipt/src
