# Everything a change has to pass, in the order a change should pass it.
PYTHON ?= python3

.PHONY: help install test lint format coverage verify clean

help:
	@echo "make install    editable install plus the dev tools"
	@echo "make test       the unit and integration suite"
	@echo "make lint       ruff over the package and the tests"
	@echo "make format     rewrite the files ruff would change"
	@echo "make coverage   the suite under coverage, failing under 90%"
	@echo "make verify     lint, format check and coverage in one go"

install:
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m unittest discover -v

lint:
	$(PYTHON) -m ruff check .

format:
	$(PYTHON) -m ruff format .

coverage:
	$(PYTHON) -m coverage run --source=sanad -m unittest discover -q
	$(PYTHON) -m coverage report -m

verify: lint coverage
	$(PYTHON) -m ruff format --check .

clean:
	rm -rf build dist *.egg-info .coverage htmlcov
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
