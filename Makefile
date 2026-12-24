# Everything runs from here. PY can be changed: make setup PY=python3.12
PY ?= python3
BIN := .venv/bin

.PHONY: setup avr web test demo dashboard evaluate clean

setup: .venv/ready web            ## Python packages and the dashboard

.venv/ready: pyproject.toml
	$(PY) -m venv .venv
	$(BIN)/python -m pip install -q --upgrade pip
	$(BIN)/python -m pip install -q -e ".[test]"
	touch .venv/ready

avr:                              ## avr-gcc and simavr, built from source
	./scripts/setup_avr.sh

web:
	cd web && npm ci --no-fund --no-audit && npm run build

test:
	./scripts/test.sh

demo:
	$(BIN)/quietfault demo

dashboard:
	$(BIN)/quietfault dashboard

evaluate:                         ## regenerates evaluation/results and the table in docs/REPORT.md
	$(BIN)/quietfault evaluate

clean:
	rm -rf build .cache web/dist
