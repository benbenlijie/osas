# Repository Guidelines

## Repository Status

This is the OSAS (`3.2.0-alpha.8.17`) Git repository: a local-first, single-user
agent console built with Python 3.10+ and Node.js, with Linux and macOS
deployment support. It contains application code, regression tests, browser
tests, and documentation. Do not treat it as an empty or unconfigured repository.

## Architecture & Delivery

Use right-sized, evolutionary architecture with KISS, YAGNI, and separation of
concerns. Deliver the current minimum closed loop as a thin vertical slice.
Preserve OSAS's core boundaries: Owner-controlled approvals and budgets,
Supervisor/Main role separation, isolated worktrees/tests, and explicit evidence
before claiming completion. Prefer simple, reversible changes; add abstractions
or infrastructure only for a present need.

## Project Structure & Module Organization

- Top-level `*.py` modules implement the controller, runtime, roles, and tests.
- Top-level `*.js`, `start.html`, `console.html`, and `style.css` implement the
  policy and local console UI.
- `docs/` contains `MCP.md`, `OPERATIONS.md`, and `PROTOCOL.md`.
- Tests live beside the code as `test_*.py` plus `test.js`/`test.py`.

Keep generated files, caches, logs, `.osas/`, `.local/`, and virtual
environments out of version control. Follow the existing top-level layout rather
than introducing `src/` without a concrete need.

## Build, Test, and Development Commands

Set `umask 077` and disable third-party pytest plugins for local runs:

```bash
umask 077
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
python3 -B -m pytest -q -p no:cacheprovider \
  test_agent815.py test_mcp814.py test_watch85.py test_scope86.py
python3 -B -m pytest -q -p no:cacheprovider test_taskplan.py test_patchtask.py test_patchchange.py test_patch_p3.py test_owner_forms.py
node test.js
python3 -B test.py
```

The full Python suite is `python3 -B -m pytest -q -rs -p no:cacheprovider`.
It requires `quickjs==1.19.4`; do not claim a full pass when QuickJS is missing.
On macOS use the project virtualenv (for example
`"$HOME/.venvs/osas-mac/bin/python" -B -m pytest ...`); browser regression
tests additionally require Chromium. Isolated tests use bubblewrap on Linux and
`sandbox-exec` on macOS; the dynamic command sandbox is Linux-only.
No `pyproject.toml` or `requirements.txt` exists yet; record verified
dependencies in `README.md` and update this file if a build manifest is added.

## Coding Style & Naming Conventions

Follow file-local style and existing interfaces; do not mass-format or refactor
unrelated code. Use descriptive names and keep changes minimal. Python tests use
`pytest`; JavaScript/UI tests run offline without real model calls.

## Testing Guidelines

Add deterministic, network-independent tests for behavior-bearing changes and
name them after the behavior they verify. Preserve security, approval, budget,
and evidence checks; never weaken tests to make a change pass. Report exact
commands and results, including any dependency-related gaps.

## Commit & Pull Request Guidelines

Use concise imperative commit subjects and focused commits. Pull requests should
summarize behavior changes, list verification commands and results, and state
known risks or unverified areas. Never commit credentials, private session data,
or environment-specific state.

## Maintenance

This file is injected into every session in the repository. When the layout,
toolchain, or verified commands change, update it in the same change so it
cannot drift back into stale assumptions.
