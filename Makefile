.PHONY: load ratios test report dashboard api clean

VENV_PYTHON := ./.venv/bin/python
PYTEST := ./.venv/bin/pytest

# Sprint 1 — functional now
load:
	$(VENV_PYTHON) src/etl/loader.py --data-dir data --db-path data/nifty100.db --output-dir output

test:
	PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 $(PYTEST) -p metadata -p html tests/ --html=output/pytest_report.html --self-contained-html -v

ratios:
	$(VENV_PYTHON) src/analytics/engine.py --db-path data/nifty100.db --output-dir output

report:
	@echo "Not implemented yet — lands in Sprint 5 (Module 8: PDF Report Generator)."

dashboard:
	@echo "Not implemented yet — lands in Sprint 4 (Module 5: Streamlit Dashboard)."

api:
	@echo "Not implemented yet — lands in Sprint 6 (Module 11: FastAPI Server)."

clean:
	find . -type f -name "*.pyc" -delete
	find . -type d -name "__pycache__" -exec rm -rf {} +
	rm -rf .pytest_cache
