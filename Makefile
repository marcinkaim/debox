# Makefile for Debox

.PHONY: all build clean install bump test test-integration
APP_NAME = debox
BUILD_DIR = build
SCRIPTS_DIR = scripts
PYTEST ?= $(shell if [ -x venv/bin/python ]; then echo "venv/bin/python -m pytest"; else echo "python3 -m pytest"; fi)

# Default target
all: build

# Bump version, commit, and create signed tag (uses Git SSH signing)
# Usage: make bump TYPE=minor MSG="Feature release"
# Types: patch, minor, major, rel
bump:
	@echo "--- 🆙 Bumping Version ---"
	@bash $(SCRIPTS_DIR)/bump_version.sh $(TYPE) "$(MSG)"

# Build the Debian package locally
build:
	@echo "--- 🔨 Building Package ---"
	@bash $(SCRIPTS_DIR)/build_deb.sh

# Run fast unit tests (no Podman required)
test:
	@echo "--- 🧪 Running Unit Tests ---"
	@PYTHONPATH=. $(PYTEST) -m "not integration"

# Run lightweight Podman integration tests
test-integration:
	@echo "--- 🐳 Running Integration Tests ---"
	@PYTHONPATH=. $(PYTEST) -m integration

# Clean build artifacts
clean:
	@echo "--- 🧹 Cleaning up ---"
	@rm -rf $(BUILD_DIR)
	@rm -f *.deb *.asc SHA256SUMS
	@echo "Done."

# Local installation for testing
install:
	@echo "--- 📦 Installing locally ---"
	@sudo apt install ./$(APP_NAME)_*_all.deb
