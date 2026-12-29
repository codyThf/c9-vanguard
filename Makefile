.PHONY: ingest export test verify-leak api frontend-dev frontend-build

PYTHON := .venv/bin/python

ingest:
	PYTHONPATH=. $(PYTHON) -m backend.ingest

export:
	PYTHONPATH=. $(PYTHON) -m backend.export_demo

test:
	PYTHONPATH=. .venv/bin/pytest -v

verify-leak:
	$(PYTHON) scripts/verify_no_grid_leak.py

api:
	PYTHONPATH=. .venv/bin/uvicorn backend.api:app --reload --port 8000

frontend-dev:
	cd frontend && npm run dev

frontend-build:
	cd frontend && npm run build
