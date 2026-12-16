# Dev and test commands. See CONTRIBUTING.md.
#
#   make dev        start Home Assistant on localhost:$(HA_PORT) and seed it
#   make reset      stop everything and wipe the dev config (fresh onboarding)
#   HA_VERSION=beta make dev   (or `make beta`) to try the next release

HA_VERSION ?= stable
HA_PORT ?= 8123
HA_TZ ?= America/Denver
# Start the card watcher with `make dev` (set to 0 in CI).
CARD_WATCH ?= 1
export HA_VERSION HA_PORT HA_TZ
# The card watcher runs as you, so the bundle it writes stays yours.
export UID := $(shell id -u)
export GID := $(shell id -g)

COMPOSE := docker compose
PYTHON_IMAGE := ghcr.io/astral-sh/uv:python3.14-bookworm-slim
NODE_IMAGE := node:22
# Use the local venv when it exists, otherwise run in a throwaway container.
VENV := .venv

.PHONY: help dirs dev up seed e2e venv reset restart logs down test lint build-card card-watch beta

help:
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-12s %s\n", $$1, $$2}'

# Bind-mount sources must exist first, or Docker creates them as root.
dirs:
	@mkdir -p dev/.config custom_components/ics_importer

dev: dirs ## Start Home Assistant and seed it (dev/dev)
	$(COMPOSE) up -d --wait homeassistant
	$(COMPOSE) run --rm seed
	@# Card watcher, once the frontend exists (logs: docker compose logs -f card).
	@if [ "$(CARD_WATCH)" = 1 ] && [ -f frontend/package.json ]; then $(COMPOSE) --profile dev up -d card; fi

up: dev

seed: ## Re-run the seed (idempotent)
	$(COMPOSE) run --rm seed

e2e: ## Import every sample over REST and check calendar.get_events
	$(COMPOSE) run --rm seed uv run --quiet --script /work/e2e.py $(ARGS)

beta: ## Like `make dev`, with the Home Assistant beta image
	$(MAKE) dev HA_VERSION=beta

reset: ## Stop everything and wipe dev/.config
	$(COMPOSE) --profile dev down --remove-orphans
	@# Home Assistant writes dev/.config as root, so delete it from a container.
	docker run --rm -v "$(CURDIR)/dev:/work" $(PYTHON_IMAGE) rm -rf /work/.config
	@echo "dev/.config wiped. Run 'make dev' to start fresh."

down: ## Stop everything, keep dev/.config
	$(COMPOSE) --profile dev down --remove-orphans

restart: ## Restart Home Assistant (picks up Python changes)
	$(COMPOSE) restart homeassistant

logs: ## Follow Home Assistant logs
	$(COMPOSE) logs -f --tail=200 homeassistant

# Container fallback for test/lint: fresh venv with requirements_test.txt plus
# the ical/icalendar versions that the installed HA pins (dev/ha_requirements.py).
CONTAINER_VENV := uv venv -q /tmp/venv && export VIRTUAL_ENV=/tmp/venv PATH=/tmp/venv/bin:$$PATH \
	&& uv pip install -q -r requirements_test.txt \
	&& python dev/ha_requirements.py > /tmp/ha-req.txt && uv pip install -q -r /tmp/ha-req.txt

venv: ## Create/refresh .venv for `make test` and `make lint`
	uv venv --python 3.14 --allow-existing $(VENV)
	VIRTUAL_ENV=$(VENV) uv pip install -r requirements_test.txt
	$(VENV)/bin/python dev/ha_requirements.py > $(VENV)/ha-requirements.txt
	VIRTUAL_ENV=$(VENV) uv pip install -r $(VENV)/ha-requirements.txt

test: ## Run pytest (local .venv, else in a container)
ifneq ($(wildcard $(VENV)/bin/pytest),)
	$(VENV)/bin/pytest $(ARGS)
else
	docker run --rm -v "$(CURDIR):/app" -w /app -e UV_LINK_MODE=copy $(PYTHON_IMAGE) \
		sh -c '$(CONTAINER_VENV) && pytest -p no:cacheprovider $(ARGS)'
endif

lint: ## ruff + mypy (local .venv, else in a container)
ifneq ($(wildcard $(VENV)/bin/ruff),)
	$(VENV)/bin/ruff check .
	$(VENV)/bin/ruff format --check .
	$(VENV)/bin/mypy
else
	docker run --rm -v "$(CURDIR):/app" -w /app -e UV_LINK_MODE=copy $(PYTHON_IMAGE) \
		sh -c '$(CONTAINER_VENV) && ruff check --no-cache . && ruff format --no-cache --check . && mypy --cache-dir=/dev/null'
endif

build-card: ## Build the card bundle with Node 22 (in a container)
	docker run --rm -u $(UID):$(GID) -e HOME=/tmp -e npm_config_cache=/tmp/.npm \
		-v "$(CURDIR):/app" -w /app/frontend $(NODE_IMAGE) sh -c 'npm ci && npm run build'

card-watch: ## Rebuild the card on save (compose profile `dev`)
	$(COMPOSE) --profile dev up card
