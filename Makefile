VENV := venv
PYTHON := $(VENV)/bin/python
PIP := $(VENV)/bin/pip
OUTPUT ?= output
MAX_DEPTH ?= 3
MAX_PAGES ?= 200
DELAY ?= 0.5

.PHONY: setup install crawl crawl-file clean help

help:
	@echo "Targets disponiveis:"
	@echo "  make setup                  - cria venv, instala deps e o chromium do playwright"
	@echo "  make crawl URL=<url>        - varre a URL e salva markdown em OUTPUT (default: output)"
	@echo "                                 vars opcionais: OUTPUT, MAX_DEPTH, MAX_PAGES, DELAY"
	@echo "  make crawl-file FILE=<path> - varre todas as URLs listadas em FILE (uma por linha)"
	@echo "                                 vars opcionais: OUTPUT, MAX_DEPTH, MAX_PAGES, DELAY"
	@echo "  make clean                  - remove venv e diretorio de output"

setup: $(VENV)/bin/activate
	$(PYTHON) -m playwright install chromium

$(VENV)/bin/activate: requirements.txt
	python3 -m venv $(VENV)
	$(PIP) install -q -r requirements.txt

crawl: $(VENV)/bin/activate
ifndef URL
	$(error Defina a URL: make crawl URL="https://docs.exemplo.com/")
endif
	$(PYTHON) crawler.py "$(URL)" --output $(OUTPUT) --max-depth $(MAX_DEPTH) --max-pages $(MAX_PAGES) --delay $(DELAY)

crawl-file: $(VENV)/bin/activate
ifndef FILE
	$(error Defina o arquivo: make crawl-file FILE="input.txt")
endif
	$(PYTHON) crawler.py --input-file "$(FILE)" --output $(OUTPUT) --max-depth $(MAX_DEPTH) --max-pages $(MAX_PAGES) --delay $(DELAY)

clean:
	rm -rf $(VENV) $(OUTPUT)
