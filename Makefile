SHELL := /bin/bash
.DEFAULT_GOAL := help

DATA_DIR ?= data
TIMEOUT ?= 240
RETRIES ?= 4
WORKERS ?= 4
JITTER ?= 0.1
PROXY ?= http://127.0.0.1:7890
PORT ?= 8501
LOG_LIMIT ?= 80
SOURCE ?=
PY := uv run
WEB := web
CRAWL := uv run eval-crawler --data-dir "$(DATA_DIR)" --timeout $(TIMEOUT) \
	--retries $(RETRIES) --workers $(WORKERS) --log-limit $(LOG_LIMIT) \
	--proxy "$(PROXY)" $(if $(SOURCE),--source $(SOURCE),)

.PHONY: help install lock crawl due daemon start stop status logs export stats datasets \
	dashboard test fmt typecheck check clean

help:
	@echo "Sources: Epoch · OpenCompass · SuperCLUE · LiveBench · Artificial Analysis · LMArena · SWE-bench · Aider · LiveCodeBench · ARC Prize"
	@echo "make install       uv sync + bun install"
	@echo "make crawl         crawl every source once (SOURCE=aider limits it)"
	@echo "make due           crawl only sources whose own interval elapsed"
	@echo "make daemon        foreground scheduler, per-source intervals"
	@echo "make start         background scheduler (log: $(DATA_DIR)/crawler.log)"
	@echo "make stop          stop background scheduler"
	@echo "make status        scheduler pid status"
	@echo "make logs          follow scheduler log"
	@echo "make dashboard     Bun dashboard on :$(PORT)"
	@echo "make export        write JSONL/CSV + dashboard manifest"
	@echo "make stats         DB coverage + source freshness + raw size"
	@echo "make datasets      source intervals and datasets"
	@echo "make check         format check + Python/TypeScript checks + tests"
	@echo ""
	@echo "PROXY=$(PROXY) is used only by proxy=True sources (Artificial Analysis)."
	@echo "Example: make crawl SOURCE=aider PROXY=  # direct only"

install:
	uv sync
	cd $(WEB) && bun install

lock:
	uv lock
	cd $(WEB) && bun install --frozen-lockfile

crawl:
	$(CRAWL) crawl

due:
	$(CRAWL) due

daemon:
	$(CRAWL) daemon --jitter $(JITTER)

start: install
	@mkdir -p "$(DATA_DIR)"
	@if [ -f "$(DATA_DIR)/crawler.pid" ] && kill -0 "$$(cat "$(DATA_DIR)/crawler.pid")" 2>/dev/null; then \
		echo "already running (pid $$(cat "$(DATA_DIR)/crawler.pid"))"; exit 1; \
	fi
	@nohup .venv/bin/eval-crawler --data-dir "$(DATA_DIR)" --timeout $(TIMEOUT) \
		--retries $(RETRIES) --workers $(WORKERS) --log-limit $(LOG_LIMIT) \
		--proxy "$(PROXY)" $(if $(SOURCE),--source $(SOURCE),) \
		daemon --jitter $(JITTER) >> "$(DATA_DIR)/crawler.log" 2>&1 & echo $$! > "$(DATA_DIR)/crawler.pid"
	@echo "started pid $$(cat "$(DATA_DIR)/crawler.pid"); log: $(DATA_DIR)/crawler.log"

stop:
	@if [ -f "$(DATA_DIR)/crawler.pid" ] && kill -0 "$$(cat "$(DATA_DIR)/crawler.pid")" 2>/dev/null; then \
		kill "$$(cat "$(DATA_DIR)/crawler.pid")" && rm -f "$(DATA_DIR)/crawler.pid" && echo "stopped"; \
	else \
		rm -f "$(DATA_DIR)/crawler.pid"; echo "not running"; \
	fi

status:
	@if [ -f "$(DATA_DIR)/crawler.pid" ] && kill -0 "$$(cat "$(DATA_DIR)/crawler.pid")" 2>/dev/null; then \
		echo "running (pid $$(cat "$(DATA_DIR)/crawler.pid"))"; \
	else \
		echo "stopped"; \
	fi

logs:
	@tail -n 80 -F "$(DATA_DIR)/crawler.log"

export:
	uv run eval-crawler --data-dir "$(DATA_DIR)" export

stats:
	uv run eval-crawler --data-dir "$(DATA_DIR)" stats

datasets:
	uv run eval-crawler datasets

web-install:
	cd $(WEB) && bun install --frozen-lockfile

dashboard: web-install
	cd $(WEB) && EVAL_DB="$(abspath $(DATA_DIR)/evals.db)" \
		EVAL_MANIFEST="$(abspath $(DATA_DIR)/datasets.json)" PORT=$(PORT) bun run start

test:
	$(PY) pytest

fmt:
	uv format
	cd $(WEB) && bun run format

typecheck:
	uv tool run ty check
	cd $(WEB) && bun run check

check:
	uv format --check
	uv tool run ty check
	$(PY) pytest
	cd $(WEB) && bun run check
	cd $(WEB) && bun run format:check

clean:
	rm -rf .pytest_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
