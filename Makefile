# The same checks run here and on GitHub (see .github/workflows/ci.yml).
.DEFAULT_GOAL := help
.PHONY: help install run format lint types test licenses self check pr merge tool release protect clean

UV := $(shell command -v uv 2>/dev/null)
PY := .venv/bin/python

help: ## Show this list
	@grep -E '^[a-z]+:.*##' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  make %-10s %s\n", $$1, $$2}'

install: ## Create .venv with autodep and the development tools
ifdef UV
	uv sync
else
	python3 -m venv .venv
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet --editable . --group dev
endif

run: ## Open the interactive session
	$(PY) -m autodep

format: ## Tidy the code
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .

lint: ## Check style, common bugs and security patterns
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

types: ## Check types
	$(PY) -m mypy

test: ## Run the tests with coverage (works offline)
	$(PY) -m pytest --cov --cov-report=term:skip-covered

licenses: ## Check that every dependency has a permissive licence
	$(PY) scripts/check_licenses.py

self: ## Let autodep check itself
	$(PY) -m autodep . --check --strict

check: lint types test licenses self ## Run everything, one step after the other
	@echo "All checks passed."

pr: ## Run every check, push this branch and open a pull request
	@sh scripts/open_pr.sh

merge: ## Wait for the checks on GitHub, merge the pull request and update main
	@sh scripts/merge_pr.sh

tool: ## Install the autodep command from this folder, for use anywhere (needs uv)
	uv tool install --force --reinstall .

release: ## Tag main and start a release (GitHub asks before publishing)
	@sh scripts/release.sh

protect: ## Protect main: pull request and green checks required (run once)
	gh api --method POST repos/{owner}/{repo}/rulesets --input .github/ruleset.json

clean: ## Remove .venv and generated files
	rm -rf .venv build dist .pytest_cache .mypy_cache .ruff_cache .coverage *.egg-info
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
