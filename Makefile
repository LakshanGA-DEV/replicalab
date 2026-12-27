.DEFAULT_GOAL := help
PY := cd backend && uv run
IMAGE ?= python:3.12-slim-bookworm

help: ## Show this list
	@grep -hE '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

install: ## Install the backend and the frontend
	cd backend && uv sync
	cd frontend && npm ci

images: ## Build the sandbox image for scikit-learn experiments and repositories
	docker build --build-arg BASE_IMAGE=$(IMAGE) -t replicalab/runner-sklearn:1.3.0 backend/runner

image-torch: ## Build the sandbox image for PyTorch experiments (large)
	docker build --build-arg BASE_IMAGE=$(IMAGE) --build-arg REQUIREMENTS=requirements-torch.txt \
	  --build-arg EXTRA_INDEX=https://download.pytorch.org/whl/cpu -t replicalab/runner-torch:1.3.0 backend/runner

dev: ## Run API, worker and web together. Open http://localhost:3000
	@trap 'kill 0' INT TERM EXIT; (cd backend && uv run replicalab serve) & (sleep 4; cd backend && uv run replicalab worker) & \
	  (cd frontend && npm run dev) & wait

worker: ## Run only a worker
	$(PY) replicalab worker

demo: ## Run the synthetic demonstration from paper to report
	$(PY) replicalab demo

evaluate: ## Measure extraction and decision quality and store the results
	$(PY) replicalab evaluate --split development
	$(PY) replicalab evaluate --split held-out

evaluate-papers: ## Measure reading of 47 published papers and 36 public scripts (downloads them once)
	$(PY) replicalab evaluate --split papers --folder var/papers
	$(PY) replicalab evaluate --split repositories --folder var/repositories

types: ## Write the API description and generate the frontend types from it
	$(PY) replicalab openapi ../frontend/openapi.json
	cd frontend && npm run types

docs: ## Write the API and database references from the code
	$(PY) python ../scripts/generate_docs.py

lint: ## Check style and types on both sides
	$(PY) ruff check . && uv run ruff format --check . && uv run mypy && uv run python ../scripts/generate_docs.py --check
	cd frontend && npm run lint && npm run typecheck

test: ## Run all tests that need no browser. Docker tests run when the image exists
	$(PY) pytest
	cd frontend && npm test

test-postgres: ## Run the integration tests on PostgreSQL. Set TEST_DATABASE_URL
	$(PY) pytest tests/integration -m "not docker"

e2e: ## Start a temporary installation and test it in a browser
	./scripts/e2e.sh

load: ## Measure response times against a running installation
	$(PY) python ../scripts/load_test.py

measure: ## Time papers, uploads, experiments and reports against a running installation
	$(PY) python ../scripts/measure.py

restore-drill: ## Back up and restore PostgreSQL and compare every row count and file
	./scripts/restore_drill.sh

# CVE-2026-137940: division in Pillow's ImageMath. No fixed release exists, and nothing here calls
# ImageMath. Pillow comes with pdfplumber and reportlab. Remove the exception when a fix is out.
audit: ## Look for known vulnerabilities in the dependencies
	$(PY) pip-audit --skip-editable --ignore-vuln CVE-2026-137940
	cd frontend && npm audit --omit=dev

sbom: ## Write a software bill of materials for both sides
	mkdir -p sbom
	cd backend && uv export --quiet --no-dev --format cyclonedx1.5 -o ../sbom/backend.cdx.json
	cd frontend && npm sbom --omit=dev --sbom-format cyclonedx > ../sbom/frontend.cdx.json

.PHONY: help install images image-torch dev worker demo evaluate evaluate-papers types lint test test-postgres e2e load restore-drill audit sbom docs measure
