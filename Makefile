# Sargam developer commands. PYTHON can be overridden: make test PYTHON=python
PYTHON ?= python3

.PHONY: install test test-all roundtrip

install:
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest -q

# Includes the slow audio robustness tests.
test-all:
	$(PYTHON) -m pytest -q -m ""

roundtrip:
	$(PYTHON) -m pytest -q tests/test_roundtrip.py
