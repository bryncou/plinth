# SPDX-FileCopyrightText: 2026 Plinth contributors
# SPDX-License-Identifier: GPL-3.0-or-later

ifeq ($(OS),Windows_NT)
PYTHON ?= python
else
PYTHON ?= python3
endif

# Unit tests import OCP in the worker test module, so run pytest with the
# locked worker venv interpreter when CI or a developer exports one.
ifneq ($(strip $(PLINTH_WORKER_PYTHON)),)
UNIT_PYTHON ?= $(PLINTH_WORKER_PYTHON)
else
UNIT_PYTHON ?= $(PYTHON)
endif

# Resolved lazily: only targets that need Blender download it (and cache it).
# PLINTH_BLENDER overrides with a specific executable (e.g. Bryn's Mac 5.2.2 build).
ifneq ($(strip $(PLINTH_BLENDER)),)
BLENDER ?= $(PLINTH_BLENDER)
else
BLENDER ?= $(shell $(PYTHON) tools/fetch_blender.py 2>/dev/null | tail -n 1)
endif

.PHONY: help setup test test-unit test-blender lint lint-ruff lint-mypy reuse \
	notices notices-check startup assets lighting-assets library-assets package clean

help:
	@echo "Plinth targets:"
	@echo "  make setup        install dev tools into .venv (pytest, ruff, mypy, reuse)"
	@echo "  make test         unit tests + headless Blender suite"
	@echo "  make test-unit    pytest tests/unit (no Blender)"
	@echo "  make test-blender headless Blender suite (installs extension into a temp user dir)"
	@echo "  make lint         ruff + mypy (lenient) + reuse lint + notices check"
	@echo "  make startup      regenerate startup.blend into the addon and app_template mirror"
	@echo "  make assets       rebuild finish_types.blend, finishes.blend and the rendered thumbnails"
	@echo "  make lighting-assets  rebuild lighting.blend, preset thumbnails, contact sheet and exposure metrics"
	@echo "  make library-assets  rebuild the Library's environments, backplates, models and colours"
	@echo "  make package      build and validate the extension zip into dist/"
	@echo "  make notices      regenerate THIRD_PARTY_NOTICES.md"

setup:
	$(PYTHON) -m venv .venv
	.venv/bin/python -m pip install -r requirements-dev.txt

test: test-unit test-blender

test-unit:
	"$(UNIT_PYTHON)" -m pytest tests/unit

test-blender:
	@test -n "$(BLENDER)" || { echo "Could not locate Blender. Run: $(PYTHON) tools/fetch_blender.py" >&2; exit 1; }
	"$(BLENDER)" -b --factory-startup --python tests/blender/run.py

lint: lint-ruff lint-mypy reuse notices-check

lint-ruff:
	$(PYTHON) -m ruff check addon importer_service tools tests

lint-mypy:
	$(PYTHON) -m mypy addon importer_service

reuse:
	$(PYTHON) -m reuse lint

notices:
	$(PYTHON) tools/gen_notices.py

notices-check:
	$(PYTHON) tools/gen_notices.py --check

startup:
	@test -n "$(BLENDER)" || { echo "Could not locate Blender. Run: $(PYTHON) tools/fetch_blender.py" >&2; exit 1; }
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/make_startup.py

assets:
	@test -n "$(BLENDER)" || { echo "Could not locate Blender. Run: $(PYTHON) tools/fetch_blender.py" >&2; exit 1; }
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/build_finish_types.py
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/build_finishes.py
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/render_thumbnails.py

lighting-assets:
	@test -n "$(BLENDER)" || { echo "Could not locate Blender. Run: $(PYTHON) tools/fetch_blender.py" >&2; exit 1; }
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/build_lighting.py
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/render_lighting.py

library-assets:
	@test -n "$(BLENDER)" || { echo "Could not locate Blender. Run: $(PYTHON) tools/fetch_blender.py" >&2; exit 1; }
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/build_colours.py
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/build_environments.py
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/build_backplates.py
	"$(BLENDER)" -b --factory-startup --python-exit-code 1 --python tools/build_models.py
	$(PYTHON) tools/gen_library_sources.py

package:
	$(PYTHON) tools/package_extension.py

clean:
	$(PYTHON) -c "import pathlib, shutil; [shutil.rmtree(p, ignore_errors=True) for p in ['.pytest_cache', '.mypy_cache', '.ruff_cache', 'dist', 'build']]; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]"
