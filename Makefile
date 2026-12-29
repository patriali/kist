.PHONY: check

# Needs a virtual environment with: pip install -e ".[dev]"
PYTHON ?= .venv/bin/python

check:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .
	$(PYTHON) -m mypy
	$(PYTHON) -m mypy --python-version 3.10 src/pdbackup tests
	$(PYTHON) -m pytest -q -n auto
