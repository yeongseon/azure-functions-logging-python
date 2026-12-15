VENV_DIR := .venv
# The interpreter that creates $(VENV_DIR), which only hosts Hatch. Hatch chooses the interpreter of
# its own default environment (Python 3.11, see [tool.hatch.envs.default] in pyproject.toml).
PYTHON ?= python3
UV ?= uv
HATCH := $(VENV_DIR)/bin/hatch

# uv builds the bootstrap environment and installs Hatch into it. It is required only when there is
# something to create or install, so a checkout that is already bootstrapped needs no uv.
REQUIRE_UV = command -v "$(UV)" >/dev/null || { echo "uv is required to run bootstrap; install it from https://docs.astral.sh/uv/getting-started/installation/" >&2; exit 1; }

# Created once; routine targets never reinstall Hatch (uv puts no pip in the environment and is never
# upgraded). Hatch counts as installed only if it is an executable regular file: `-x` alone is also
# true for a searchable directory. `uv venv` never downloads an interpreter: $(PYTHON) must exist.
.PHONY: bootstrap
bootstrap:
	@test -d "$(VENV_DIR)" || { $(REQUIRE_UV); echo "Creating virtual environment..."; "$(UV)" venv --no-python-downloads --python "$(PYTHON)" "$(VENV_DIR)"; }
	@{ [ -f "$(HATCH)" ] && [ -x "$(HATCH)" ]; } || { $(REQUIRE_UV); echo "Installing Hatch..."; "$(UV)" pip install --quiet --python "$(VENV_DIR)/bin/python" hatch; }

.PHONY: ensure-hatch
ensure-hatch: bootstrap

.PHONY: install
install: ensure-hatch
	@$(HATCH) env create
	@if [ -n "$$CI" ]; then \
		echo "CI detected: skipping pre-commit hook installation"; \
	else \
		$(MAKE) precommit-install; \
	fi

.PHONY: shell
shell: ensure-hatch
	@$(HATCH) shell

.PHONY: reset
reset: clean-all install
	@echo "Project reset complete."

.PHONY: hatch-clean
hatch-clean: ensure-hatch
	@$(HATCH) env remove || echo "No hatch environment to remove"

.PHONY: format
format: ensure-hatch
	@$(HATCH) run format

.PHONY: format-check
format-check: ensure-hatch
	@$(HATCH) run format-check

.PHONY: format-check-changed
format-check-changed: ensure-hatch
	@$(HATCH) run python tools/check_pr_format.py "$(BASE)" "$(HEAD)"

.PHONY: style
style: ensure-hatch
	@$(HATCH) run style

.PHONY: typecheck
typecheck: ensure-hatch
	@$(HATCH) run typecheck

.PHONY: lint
lint: ensure-hatch
	@$(HATCH) run lint

# Bandit exits 0 for an empty, missing or unparsable scope; the guard rejects those.
# -q: Bandit 1.9.4 prints a progress bar to stdout above 50 files.
SECURITY_SCOPE := src examples scripts tools benchmarks
.PHONY: security
security: ensure-hatch
	@mkdir -p test-results
	@raw=$$(mktemp); $(HATCH) run python -m bandit -r $(SECURITY_SCOPE) -q -f json -o "$$raw" >/dev/null 2>&1; \
	  code=$$?; $(HATCH) run python tools/security_reports.py bandit "$$raw" test-results/bandit.json $$code $(SECURITY_SCOPE); \
	  result=$$?; rm -f "$$raw"; exit $$result

SECURITY_PYTHON ?= python
SEMGREP ?= semgrep
.PHONY: security-semgrep
security-semgrep:
	@mkdir -p test-results
	@raw=$$(mktemp); $(SEMGREP) scan --config p/python --metrics off --disable-version-check --error --strict --disable-nosem --no-git-ignore --jobs 1 --json $(SECURITY_SCOPE) >"$$raw" 2>/dev/null; \
	  code=$$?; $(SECURITY_PYTHON) tools/security_reports.py semgrep "$$raw" test-results/semgrep.json $$code $(SECURITY_SCOPE); \
	  result=$$?; rm -f "$$raw"; exit $$result

# `lint` is style + typecheck (see pyproject.toml); a separate `typecheck` here would run mypy twice.
.PHONY: check
check: lint
	@echo "Lint and type check passed."

.PHONY: lint-workflows
lint-workflows: ensure-hatch
	@$(HATCH) run python tools/lint_release_workflows.py
	@$(HATCH) run python tools/lint_workflow_pins.py
	@$(HATCH) run python tools/lint_hatch_matrix.py

.PHONY: lint-doc-links
lint-doc-links: ensure-hatch
	@$(HATCH) run python tools/lint_doc_links.py

# Read-only: compares Git tags, GitHub Releases, CHANGELOG.md and PyPI. Needs network and a token
# to stay under GitHub's anonymous rate limit: GH_TOKEN=$(gh auth token) make release-audit
.PHONY: release-audit
release-audit: ensure-hatch
	@$(HATCH) run python -m tools.release_audit audit

.PHONY: check-all
check-all: ensure-hatch
	@$(MAKE) lint-workflows
	@$(MAKE) lint-doc-links
	@$(MAKE) check
	@$(MAKE) test
	@$(MAKE) security
	@echo "All checks passed including tests and security scan."

.PHONY: precommit
precommit: ensure-hatch
	@$(HATCH) run precommit

.PHONY: precommit-install
precommit-install: ensure-hatch
	@$(HATCH) run precommit-install

.PHONY: test
test: ensure-hatch
	@echo "Running tests..."
	@$(HATCH) run test

.PHONY: bench
bench: ensure-hatch
	@echo "Running micro-benchmarks..."
	@$(HATCH) run python benchmarks/bench.py

.PHONY: cov
cov: ensure-hatch
	@$(HATCH) run cov
	@echo "Open htmlcov/index.html in your browser to view the coverage report."
	@echo "coverage.xml generated for Codecov upload."

.PHONY: e2e-local
e2e-local: ensure-hatch
	@echo "Local-only HTTP smoke; App Insights may skip. This cannot create a certification record."
	@echo "E2E_EXPECTED_VERSION defaults to the locally installed candidate version (hatch version)."
	@FAIL_ON_SKIP=0 E2E_BASE_URL=$${E2E_BASE_URL:-http://localhost:7071} E2E_EXPECTED_VERSION=$${E2E_EXPECTED_VERSION:-$$($(HATCH) version)} $(HATCH) run e2e-local

.PHONY: e2e-azure
e2e-azure: ensure-hatch
	@echo "Running e2e tests against Azure (E2E_BASE_URL and E2E_EXPECTED_VERSION must both be set)..."
	@FAIL_ON_SKIP=1 $(HATCH) run e2e-azure

.PHONY: build
build: ensure-hatch
	@$(HATCH) build

.PHONY: publish-test
publish-test: ensure-hatch
	@$(HATCH) publish --repo test

.PHONY: version
version: ensure-hatch
	@echo "Current version:"
	@$(HATCH) version

.PHONY: docs
docs:
	@if [ -n "$$CI" ]; then \
		echo "CI detected: running MkDocs directly"; \
		pip install "mkdocs<2.0" "mkdocs-material<10.0" "mkdocstrings[python]<1.0" > /dev/null 2>&1; \
		mkdocs build; \
	else \
		$(MAKE) ensure-hatch > /dev/null; \
		$(HATCH) run mkdocs build; \
	fi

.PHONY: docs-serve
docs-serve: ensure-hatch
	@$(HATCH) run docs

# Read-only: reports what the targets launch and exits non-zero when a required tool is missing.
# `func` and `azurite` are needed only to run the local Functions host that `make e2e-local` calls.
.PHONY: doctor
doctor:
	@missing=0; \
	have() { p="$$(command -v "$$1")"; [ -f "$$p" ] && [ -x "$$p" ]; }; \
	for tool in "$(HATCH)" python3 git; do \
		if have "$$tool"; then echo "ok       $$tool"; \
		else echo "MISSING  $$tool (required)"; missing=1; fi; \
	done; \
	for tool in func azurite; do \
		if have "$$tool"; then echo "ok       $$tool"; \
		else echo "missing  $$tool (optional: only to run a local Functions host)"; fi; \
	done; \
	exit $$missing

.PHONY: clean
clean:
	@rm -rf *.egg-info dist build __pycache__ .pytest_cache

.PHONY: clean-all
clean-all: clean
	@find . -type d -name "__pycache__" -exec rm -rf {} +
	@find . -type f \( -name "*.pyc" -o -name "*.pyo" \) -delete
	@rm -rf .mypy_cache .ruff_cache .pytest_cache .coverage coverage.xml htmlcov .DS_Store $(VENV_DIR) site

.PHONY: help
help:
	@echo "Available commands:" && \
	grep -E '^\.PHONY: ' Makefile | cut -d ':' -f2 | xargs -n1 echo "  - make"
