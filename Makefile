.DEFAULT_GOAL := help
.PHONY: help hooks test lint format-check check clean-tmp

PYTHON := $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)
PYTEST := $(shell if [ -x .venv/bin/pytest ]; then echo .venv/bin/pytest; else echo pytest; fi)
RUFF   := $(shell if [ -x .venv/bin/ruff ]; then echo .venv/bin/ruff; else echo ruff; fi)

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_-]+:.*## / {printf "  %-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

hooks: ## Enable local Git hooks in .githooks/
	git config core.hooksPath .githooks

test: ## Run automated tests with pytest
	$(PYTEST)

lint: ## Lint code with ruff
	$(RUFF) check .

format-check: ## Check formatting with ruff
	$(RUFF) format --check .

check: lint test ## Run linting and tests

clean-tmp: ## Remove temporary atomic-write files and Python caches
	find . \( -path ./.git -o -path ./.venv -o -path ./raw_data -o -path ./example_data -o -path ./data \) -prune -o \
		\( -name '*.part' -o -name '*.tmp' -o -name '*.pyc' -o -name '*.pyo' \) -type f -delete
	find . \( -path ./.git -o -path ./.venv -o -path ./raw_data -o -path ./example_data -o -path ./data \) -prune -o \
		\( -name '__pycache__' -o -name '.pytest_cache' -o -name '.ruff_cache' -o -name '.mypy_cache' \) -type d -prune -exec rm -rf {} +
