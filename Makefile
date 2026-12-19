# Sargam developer commands. PYTHON can be overridden: make test PYTHON=python
PYTHON ?= python3

.PHONY: install test test-all roundtrip examples

install:
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest -q

# Includes the slow audio robustness tests.
test-all:
	$(PYTHON) -m pytest -q -m ""

roundtrip:
	$(PYTHON) -m pytest -q -m "" tests/test_roundtrip.py

# Regenerate every example .sargam from its .sasm source. Examples are never hand-edited.
examples:
	$(PYTHON) examples/generate.py
