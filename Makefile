.PHONY: help install lint format typecheck test coverage clean build check

PYTHON ?= python3
SRC := src tests

help:
	@echo "Available targets:"
	@echo "  install     Install package in editable mode with dev extras"
	@echo "  lint        Run ruff linter checks"
	@echo "  format      Format source and tests with ruff"
	@echo "  typecheck   Run mypy strict type checks"
	@echo "  test        Run pytest suite"
	@echo "  coverage    Run pytest with branch coverage report"
	@echo "  build       Build sdist and wheel distributions"
	@echo "  check       Run lint, typecheck, and tests"
	@echo "  clean       Remove build, cache, and coverage artifacts"

install:
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dev]"

lint:
	$(PYTHON) -m ruff check $(SRC)

format:
	$(PYTHON) -m ruff format $(SRC)
	$(PYTHON) -m ruff check --fix $(SRC)

typecheck:
	$(PYTHON) -m mypy src/aite

test:
	$(PYTHON) -m pytest

coverage:
	$(PYTHON) -m pytest --cov=aite --cov-report=term-missing --cov-report=xml

build:
	$(PYTHON) -m build

check: lint typecheck test

clean:
	rm -rf build dist .pytest_cache .mypy_cache .ruff_cache htmlcov coverage.xml .coverage
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name "*.egg-info" -exec rm -rf {} +
