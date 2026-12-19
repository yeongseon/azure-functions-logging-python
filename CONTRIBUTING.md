# Contributing Guide

We welcome contributions to the `azure-functions-logging` project.


## Contributor-reserved issues

Issues labeled `good first issue` or `help wanted`, and issues assigned to or actively claimed by an external contributor, are **reserved for outside human-led contributors** (including code prepared with AI tools under a contributor's direction and review).

- You may start an **unclaimed** issue and submit a PR without advance maintainer approval or GitHub Assignee permission. First check the issue, Assignees, discussion and open PRs. A comment expressing interest is encouraged but optional; coordinate rather than duplicate someone else's work.
- The owner, maintainer-operated coding agents, and automated backlog-clearing jobs must not take these issues away, implement competing solutions, silently change their labels/scope or close them. A generic instruction to clear the backlog is **not** an exception.
- Maintainers are available to answer questions, confirm assignments, run protected verification, review and merge contributor PRs. They may change a reservation only through a **documented, issue-specific decision**, after coordinating any active contributor handoff; claims are not automatically expired.
- See [AGENTS.md — Contributor-reserved issues](AGENTS.md#contributor-reserved-issues) for the full owner/agent workflow. Required CI, review and release rules remain unchanged.

## Branch Strategy

Use GitHub Flow and branch from `main`.

Recommended branch prefixes:

- `feat/` for new features
- `fix/` for bug fixes
- `docs/` for documentation-only changes
- `chore/` for tooling and maintenance
- `ci/` for workflow updates

## PR review outcomes

Use the same decision labels for every PR, whether human-authored or AI-assisted:

- **`APPROVE`** a reviewed, non-blocking change; optional suggestions can accompany approval instead of delaying it.
- **`REQUEST_CHANGES`** for an actionable must-fix defect, with the affected code and required correction clearly identified.
- **`COMMENT`** when asking a question or when a review is not yet decisive. The author cannot approve their own PR; never imply an AI review is an independent human approval.
- Code approval and GitHub Actions **run approval** are separate. `action_required`, pending, failed or stale required CI checks do not permit merge, even if a code review is approved. Confirm final-head CI, resolved blocking findings, applicable independent/security/integration requirements and the maintainer's merge decision before merging.

See [AGENTS.md — PR review outcomes](AGENTS.md#pr-review-outcomes-common-decision-rules). Existing repository-specific branch, release, security and required-review safeguards continue to apply.

## Pull Request Review and Merge Policy

Every contribution follows the same review and merge process regardless
of human or AI implementation (OpenCode, Codex, Claude Code, ChatGPT,
Copilot, etc.). No reviewer tool is a prerequisite.

- Explain scope, relevant issue, tests, affected docs, and any checks not run.
- Treat **required GitHub CI checks** at the final PR head as authoritative.
  Local `make check-all` is recommended but not a separate mandatory gate;
  no assumption is made about CI runner hosting.
- Review correctness, tests, compatibility, safety and maintainability.
  Oracle and agent-review outputs are advisory only.
- Address blocking findings and have the responsible maintainer decide on
  merge after verifying CI and relevant Azure integration/release evidence.
  Keep independent review of secrets, write permissions and publishing.

## Development Workflow

1. Create a branch from `main`.
   ```bash
   git checkout main
   git pull origin main
   git checkout -b feat/your-feature-name
   ```
2. Write code and tests.
3. Run the local quality gate when practical; required GitHub CI is authoritative.
   ```bash
   make check-all
   ```
4. Push and create a pull request.
   ```bash
   git push origin feat/your-feature-name
   ```

## Local development quickstart

Local development requires Python 3.11, 3.12, 3.13, or 3.14. No repo-specific services or
tools such as Azure Functions Core Tools, Azurite, or Docker are required for the standard
local checks. Install [uv](https://docs.astral.sh/uv/getting-started/installation/) first:
the `make install` target uses it to create `.venv` and install Hatch into it, then creates
the Hatch environment (Hatch also installs that environment's dependencies with uv) and
installs the pre-commit hook. uv does not download an interpreter here: `make bootstrap`
needs a Python on `PATH` (set `PYTHON=python3.12` to choose one). That interpreter only hosts
Hatch; Hatch's own development environment stays on Python 3.11.

```bash
git clone https://github.com/yeongseon/azure-functions-logging-python.git
cd azure-functions-logging-python
make install
```

The Makefile needs a POSIX `make` and shell, so these commands work on Linux, macOS and
WSL 2 (recommended on Windows; clone inside the Linux filesystem). Native PowerShell has no
`make` and no `.venv/bin/hatch`: install uv, then create the environment and run the Hatch
scripts the `make` targets wrap (defined in `pyproject.toml`) yourself:

```powershell
uv venv --no-python-downloads --python 3.11 .venv
uv pip install --python .venv\Scripts\python.exe hatch
.venv\Scripts\hatch.exe env create
.venv\Scripts\hatch.exe run style
```

The native PowerShell sequence has not been run end to end; WSL 2 is the supported route on
Windows. Make-only targets such as `make security` and `make check-all` need WSL 2.

Run the standard verification commands from the repository root:

```bash
make test
make lint
make typecheck
make build
```

## Project Commands

```bash
make format      # Format code with ruff
make lint        # Lint with ruff
make typecheck   # Type check with mypy
make test        # Run tests
make cov         # Run tests with coverage
make check-all   # Run the full local gate
```

## GitHub Actions Pinning

All external `uses:` references in `.github/workflows/` MUST pin to a
full 40-character commit SHA with a trailing comment documenting the
released version or channel. Example:

```yaml
- uses: actions/checkout@de0fac2e4500dabe0009e67214ff5f5447ce83dd # v6
```

This applies to first-party (`actions/*`, `github/*`, `azure/*`) and
third-party Actions alike.

**Rationale.** Mutable tags (including immutable-looking version tags
like `@v6.0.1`) can be retroactively moved by an attacker who gains
write access to the upstream repository. The
[`tj-actions/changed-files` compromise (CVE-2025-30066, March 2025)](https://github.com/advisories/GHSA-mrrh-fwg8-r2c3)
demonstrated this exact failure mode: ~23,000 repositories had their CI
secrets exfiltrated, and only workflows that pinned to a commit SHA were
safe. GitHub's own guidance now identifies SHA pinning as
[the only way to use an Action as an immutable release](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#using-third-party-actions),
and OpenSSF Scorecard's
[`Pinned-Dependencies` check](https://github.com/ossf/scorecard/blob/main/docs/checks.md#pinned-dependencies)
flags anything weaker as Medium-risk.

Dependabot updates SHA-pinned references on the configured schedule and
keeps the trailing version comment in sync, so the human-readable
context never drifts from the pinned commit.

**Approved exceptions.** The following mutable refs are the only ones
permitted in this repository and are flagged with an inline comment at
the call site:

- `pypa/gh-action-pypi-publish@release/v1` — PyPA-maintained stable
  release channel; this pinning style is explicitly recommended upstream.
- Local composite actions (`uses: ./...`) — versioned with the repo.

When adding a new external Action, resolve the SHA with
`git ls-remote <repo-url> 'refs/tags/<tag>^{}'`. The trailing `^{}`
**dereferences** the ref to its target commit; without it, an
*annotated* tag returns the tag-object SHA instead of the commit SHA,
and the tag-object SHA is **not** a valid `uses:` target.

```bash
# Annotated tag — the two forms return *different* SHAs:
git ls-remote https://github.com/Azure/login 'refs/tags/v3.0.0' 'refs/tags/v3.0.0^{}'
# 93381592...   refs/tags/v3.0.0       <- tag object, do NOT pin to this
# 532459ea...   refs/tags/v3.0.0^{}    <- commit, pin to this one

# Lightweight tag — only the non-deref form returns a row, and it is
# already the commit SHA. Always include the `^{}` form anyway so the
# same command works for both tag types:
git ls-remote https://github.com/actions/setup-python 'refs/tags/v6' 'refs/tags/v6^{}'
```

Single-quote the `refs/...^{}` argument so the `{}` and `^` are not
interpreted by your shell (notably zsh with `EXTENDED_GLOB`).

## Example Coverage Policy

Explain a non-obvious test contract with a one-line English docstring (for example,
which invocation context must be restored after a generator yields). Prefer a
clear test name for simple cases; comments should explain surprising fixtures or
runtime constraints, not repeat empty Given/When/Then headings. Keep assertions
and logger-state cleanup intact when improving readability.

Examples are part of the supported API experience and should stay verified.

- Keep one representative example for the minimal structured logging workflow.
- Keep one complex example for advanced configuration and context injection.
- Add or update smoke tests whenever an example changes.
- Prefer lightweight smoke coverage over infrastructure-heavy end-to-end tests.

## Design Guardrails

These are hard API-surface limits, not soft preferences — changing them requires an explicit design discussion in an issue first.

### `setup_logging` complexity ceiling

`setup_logging(...)` today exposes **8 keyword-only parameters** (`level`, `format`, `logger_name`, `functions_formatter`, `host_json_path`, `use_record_factory`, `extra_context_vars`, `activate_trace_context`).

- **No 9th keyword argument.** The next configuration increment must be a **profile/preset** (e.g. a named `profile="..."` bundling related settings), **not** another standalone flag.
- Adding a boolean/flag kwarg is a smell: it multiplies the valid-combination surface and pushes the function toward an untestable configuration matrix.
- If a new behavior seems to need a kwarg, first ask whether it belongs in a preset, in an existing parameter, or in a separate function.

Signature of record: `src/azure_functions_logging/_setup.py`.

### `with_context` parameter ceiling

`with_context(...)` today exposes **5 keyword-only parameters** (`param`, `activate_trace_context`, `strict`, `lifecycle`, `lifecycle_level`).

- **No 6th keyword argument.** Future lifecycle extensions (e.g. sampling, a slow-invocation threshold) must arrive via a **config object / preset** — for example a single `lifecycle=LifecycleConfig(...)` object bundling related settings — **not** as new standalone `lifecycle_*` flags.
- The same reasoning as `setup_logging` applies: each added flag multiplies the valid-combination surface and pushes the decorator toward an untestable configuration matrix.
- If a new behavior seems to need a kwarg, first ask whether it belongs in a preset, in an existing parameter, or in a separate decorator.

Signature of record: `src/azure_functions_logging/_decorator.py`.

## Issue Scope

Follow the [repository-scope rules in AGENTS.md](AGENTS.md#repository-scope)
when opening or editing an issue, including the checks before and after saving.
Explain this repository's problem, evidence, user impact, and completion criteria,
and state why any external project or source is relevant.

## Title Convention

This section is the single source of truth for issue, pull request, and commit titles in this repository. `AGENTS.md`, the pull request template, the issue forms, and the documentation site point here instead of restating the rules.

Issues, pull requests, and the final squash commit on the default branch all use:

```text
type: description
type(scope): description
```

- Write titles in English.
- `type` and `scope` are lowercase. Put exactly one space after the colon.
- `scope` is optional. Add it only when it narrows the area; do not add one just for uniformity.
- `description` states what changes and why, concisely. Start with a lowercase word, but keep the spelling of API names, acronyms, error codes, and proper nouns.
- No trailing period.
- No priority, size, status, or owner markers, and no bracket prefixes such as `[Bug]`, `[Feature]`, or `[WIP]`. Use labels and Draft pull requests instead.
- An issue title may describe the problem; the pull request title describes the change that resolves it. Keep them aligned when they cover the same work, without forcing identical wording when the scope differs.
- Do not put issue numbers in pull request titles. Link issues in the pull request body with `Closes #123` or `Refs #123`.

| type | use for |
|---|---|
| `feat` | a user-facing feature or capability |
| `fix` | a bug fix in product behavior |
| `docs` | documentation only |
| `test` | adding or changing tests |
| `perf` | a performance improvement |
| `refactor` | internal restructuring that keeps external behavior |
| `ci` | CI and automation workflows |
| `build` | build, packaging, and dependency changes |
| `chore` | maintenance that fits none of the above |
| `style` | formatting only, no behavior change |
| `revert` | reverting an earlier change |

A breaking change adds `!` before the colon: `type!: description` or `type(scope)!: description`. Whether a change is breaking, and how it is released, is decided by the Release Process in [AGENTS.md](AGENTS.md), not by the title alone. Release Please reads these titles from the squash commits on `main`: `fix` and `feat` drive the version bump, and the other types only shape the changelog.

Examples:

```text
fix: preserve structured log fields
feat(logging): add an optional context field
docs(readme): clarify the local setup steps
refactor!: rename the public configuration keys
```

Not accepted: `[Bug] crash on save` (bracket prefix, no type), `Fix: crash on save` (uppercase type), `feature: add export` (type not in the table), `fix: crash on save.` (trailing period), `fix: preserve structured log fields (#503)` (the pull request number belongs in the body).

Pull requests are squash-merged and the pull request title becomes the final commit title. GitHub appends the pull request number by itself, so `fix: preserve structured log fields` lands on `main` as `fix: preserve structured log fields (#503)`. Do not write that number into the title yourself — the check rejects a title ending in `(#123)`, because it would be doubled. Link the issue from the pull request body instead, for example `Closes #503`. The **PR title** check validates the format whenever a pull request is opened, edited, reopened, or updated. Individual commits on a branch are not checked.

Issue titles are not enforced. Anyone can open an issue without knowing this convention; maintainers adjust the title during triage.

### Breaking-change classification

Use `!` in a Conventional Commit/PR title, or a `BREAKING CHANGE:` footer in the **final squash commit**, only when a change makes an existing supported consumer usage incompatible or changes a supported observable contract incompatibly. Base the decision on verified behavior before and after the change, not on size, risk, security motivation, or which tool authored it. Public APIs, required configuration, authentication defaults, supported runtimes, published output formats, and generated application behavior may all be contracts. A security fix can be breaking if it changes a supported calling pattern; a refactor, dependency bump, CI scan, test change, or performance fix is not automatically breaking. When unsure, verify the affected contract before applying the marker. The existing PR-title check validates **syntax**, not compatibility. A squash commit marker influences Release Please; a Markdown `## BREAKING CHANGE` heading in a PR body alone does **not** guarantee that the final commit is marked breaking.

#### Logging examples

- Removing a documented `setup_logging()` configuration parameter or changing a
  guaranteed JSON field incompatibly would be breaking for existing callers or
  parsers (hypothetical examples, not changes proposed here).
- Repairing invocation correlation without changing the supported setup API or
  guaranteed log shape is non-breaking. Compatible redaction hardening and
  internal refactors are not automatically breaking.
- For changed generated examples or output, assess applications that regenerate
  or consume that output; verify uncertain contracts before choosing a marker.

## Releases

Merging to `main` does not publish a release.

Release Please keeps an open **Release PR** showing what the next version would
be; merging that PR is what cuts the release, and it is what creates the `v*`
tag that starts the publish workflow. Publishing happens only after the release
verification requirements have been satisfied. Contributors never need to bump a
version or tag anything in an ordinary pull request.


For this primarily solo-maintained package, routine user-facing changes
are normally bundled into **at most one planned release per week**, with
no obligation to release during a quiet week. Urgent security, production
regression and failed-candidate corrections can be shipped sooner after
the maintainer records the reason in the Release PR.

See [release cadence and emergency exceptions](docs/release_process.md#release-cadence)
and `AGENTS.md` for the maintainer-only procedure.

## Code of Conduct

Be respectful and inclusive. See our [Code of Conduct](CODE_OF_CONDUCT.md) for details.
