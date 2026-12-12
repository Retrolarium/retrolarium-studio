.DEFAULT_GOAL := help

# Checks before a commit. `make hooks` once per clone makes Git run them on
# every commit and push (retrolarium_core.hooks): the stop words in the staged
# changes, the commit message and what a push sends, then `make lint` and
# `make format-check`. The stop-word list lives outside the repositories, in
# a .stopwords file above this one (see retrolarium_core/stop_words.py).

# python3 on Linux and macOS, where python may not exist; python on Windows,
# the name the python.org installer and setup-python provide there.
ifeq ($(OS),Windows_NT)
PYTHON ?= python
else
PYTHON ?= python3
endif
CORE ?= ../retrolarium-core/python/retrolarium_core

.PHONY: lint format format-check hooks

# Stop words in the files Git tracks, their contents and their paths.
lint:
	$(PYTHON) $(CORE)/stop_words.py check .
	$(PYTHON) tools/check_gui_recipe_data.py

# Every tracked file through its language's formatter (retrolarium_core.formatting).
format:
	$(PYTHON) $(CORE)/hooks.py format .

format-check:
	$(PYTHON) $(CORE)/hooks.py format . --check

hooks:
	$(PYTHON) $(CORE)/hooks.py install .

# The same Python entrypoint on every host; make is optional.
.PHONY: test test-python
test:
	$(PYTHON) tools/test.py

test-python:
	$(PYTHON) tools/test.py --suite python

# Docker and the pinned Longreach LLVM images are required. No target programs
# are executed by these build commands; runtime acceptance is a separate step.
JOBS ?= 4
VERSION ?= 0.3.0-local
QT_KIT ?= ../longreach-qt
OUT ?= build/release
BUILD_ARGS ?=
BUILD = $(PYTHON) tools/build
.PHONY: help build-win build-win-i386 build-win-amd64 build-linux-amd64 build-macos-amd64 build-all release-check
help:
	@echo "Build: build-win (x86 + x64), build-linux-amd64, build-macos-amd64, build-all"
	@echo "Options: QT_KIT=path JOBS=4 VERSION=0.3.0-local OUT=build/release"
	@echo "Checks: lint format-check; release-check verifies the complete package set"

build-win: build-win-i386 build-win-amd64
build-win-i386:
	$(BUILD)/win.py --arch i386 --qt-kit "$(QT_KIT)" --jobs $(JOBS) --version $(VERSION) --out "$(OUT)" $(BUILD_ARGS)
build-win-amd64:
	$(BUILD)/win.py --arch amd64 --qt-kit "$(QT_KIT)" --jobs $(JOBS) --version $(VERSION) --out "$(OUT)" $(BUILD_ARGS)
build-linux-amd64:
	$(BUILD)/linux.py --jobs $(JOBS) --version $(VERSION) --out "$(OUT)" $(BUILD_ARGS)
build-macos-amd64:
	$(BUILD)/macos.py --jobs $(JOBS) --version $(VERSION) --out "$(OUT)" $(BUILD_ARGS)
build-all: build-win build-linux-amd64 build-macos-amd64

release-check:
	$(PYTHON) tools/release.py matrix "$(OUT)" --version $(VERSION)
	$(PYTHON) tools/release.py notes "$(OUT)"
