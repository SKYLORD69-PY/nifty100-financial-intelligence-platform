.PHONY: load ratios screener test report dashboard api clean

# Sprint 1 — functional now
load:
	python3 src/etl/loader.py --data-dir data --db-path data/nifty100.db --output-dir output

test:
	pytest tests/ --html=output/pytest_report.html --self-contained-html -v

# Sprint 2 — functional now
ratios:
	python3 src/analytics/engine.py
	python3 src/analytics/edge_case_review.py

# Sprint 3 — functional now
screener:
	python3 src/screener/run_sprint3.py
	@echo "peer_comparison.xlsx MEDIAN formulas will calculate automatically when opened in Excel/LibreOffice."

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
