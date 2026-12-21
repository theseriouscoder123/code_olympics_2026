# Sargam developer commands. PYTHON can be overridden: make test PYTHON=python
PYTHON ?= python3

.PHONY: install test test-all roundtrip examples robustness playground site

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

# Measure where the audio round trip breaks; rewrites docs/ROBUSTNESS.md (about ten minutes).
robustness:
	$(PYTHON) tools/robustness.py

# Rebuild the package bundle the browser playground loads (tests fail if it is out of date).
playground:
	$(PYTHON) tools/build_playground.py

# Rebuild the website in docs/ from site/ (pages, tables and terminal output come from the package).
site: playground
	$(PYTHON) tools/build_site.py
