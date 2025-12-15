# Makefile for autodep reboot

VENV = .venv
PYTHON = $(VENV)/bin/python
PIP = $(VENV)/bin/pip

.PHONY: help install run test format clean

help:
	@echo "📦 autodep Makefile"
	@echo "make install   - Setup venv and install dependencies"
	@echo "make run       - Run the CLI"
	@echo "make test      - Run tests"
	@echo "make format    - Format code (black)"
	@echo "make clean     - Remove artifacts"

install:
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	$(PIP) install -r requirements-dev.txt
	$(PIP) install -e .

run:
	$(PYTHON) launch.py

test:
	$(PYTHON) -m pytest tests/

format:
	$(PYTHON) -m black autodep/ tests/

clean:
	rm -rf $(VENV) __pycache__ */__pycache__ *.egg-info .pytest_cache