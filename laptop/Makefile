# Makefile for Laptop Component

.PHONY: test test-cov test-quick test-unit lint clean

# Default Python
PYTHON = python

# Test commands
test:
	@echo "Running all tests..."
	$(PYTHON) -m pytest tests/ -v

test-cov:
	@echo "Running tests with coverage..."
	$(PYTHON) -m pytest tests/ --cov=src --cov-report=term-missing --cov-fail-under=80

test-quick:
	@echo "Running fast tests only..."
	$(PYTHON) -m pytest tests/ -v -m "not slow and not integration and not database"

test-unit:
	@echo "Running unit tests only..."
	$(PYTHON) -m pytest tests/ -v -m "not integration and not database"

# Linting
lint:
	@echo "Running linter..."
	$(PYTHON) -m pylint src/ --disable=C0114,C0115,C0116

# Clean
clean:
	@echo "Cleaning build artifacts..."
	rm -rf __pycache__/ */__pycache__/ .pytest_cache/ .coverage htmlcov/

# Default target
all: test-cov

# Help
help:
	@echo "Available targets:"
	@echo "  test          - Run all tests"
	@echo "  test-cov      - Run tests with coverage (80% minimum)"
	@echo "  test-quick    - Run fast tests only"
	@echo "  test-unit     - Run unit tests only"
	@echo "  lint          - Run linter"
	@echo "  clean         - Clean build artifacts"
	@echo "  all           - Run tests with coverage (default)"
