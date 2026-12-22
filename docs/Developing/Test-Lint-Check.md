Tests and linting run via `make` commands, which use [`uv`](https://docs.astral.sh/uv/) to manage a local virtualenv. Dependencies are synced automatically on first run — just run `make test` or `make lint` and everything bootstraps itself.

If you want to sync all dev dependencies explicitly (test + lint + typecheck + pre-commit):

```bash
$ make sync
```

# Python

## Tests

```bash
# Run all tests
$ make test

# Run a specific test file
$ make test ARGS='src/backend/common/helpers/tests/tbans_helper_test.py'

# Run a specific test class
$ make test ARGS='src/backend/common/helpers/tests/tbans_helper_test.py::TestTBANSHelper'

# Run a specific test method
$ make test ARGS='src/backend/common/helpers/tests/tbans_helper_test.py::TestTBANSHelper::test_ping_webhook'

# Run tests matching a name pattern
$ make test ARGS='src/ -k "test_ping"'
```

## Lint

```bash
# Run linter (black --check + flake8)
$ make lint

# Auto-fix formatting with black, then run flake8
$ make lint ARGS='--fix'
```

## Type Checker

The Blue Alliance's Python codebase enforces the use of [type hints](https://www.python.org/dev/peps/pep-0484/) using [pyrefly](https://pyrefly.org/).

```bash
$ make typecheck
```

Pre-existing errors are recorded in `pyrefly_baseline.json`, so only new errors fail the check. After fixing baselined errors, regenerate the file to drop them:

```bash
$ make typecheck ARGS='--update-baseline'
```

#### Type Stubs for Third-Party Libraries

Pyrefly reads types from the project virtualenv, so a library that ships `py.typed` needs nothing extra. For one that doesn't, add its `types-*` package from [typeshed](https://github.com/python/typeshed) to the `typecheck` group in `pyproject.toml`.

The `stubs/` folder holds hand-written [stubs](https://www.python.org/dev/peps/pep-0484/#stub-files) for libraries with neither, currently only `google.appengine.ext.ndb` from `appengine-python-standard`. Edit them directly when they are missing something.

# Node

## Tests

Node tests are run using [Jest](https://jestjs.io/).

```bash
> ./ops/test_node.sh
```

## Lint

Node linting runs using [ESLint](https://eslint.org/). Run using the `ops/lint_node.sh` script. Using the `--fix` flag will automatically reformat code that doesn't meet the style guide requirements.

```bash
# Check for linter errors
> ./ops/lint_node.sh
# Fixing linter errors automatically
> ./ops/lint_node.sh --fix
```

# Bash

## Lint

Bash linting runs [shellcheck](https://www.shellcheck.net/) for static analysis and [shfmt](https://github.com/mvdan/sh) for formatting.

```bash
# Run bash linter (shellcheck + shfmt)
$ make lint-bash

# Auto-fix formatting with shfmt
$ make lint-bash ARGS='--fix'
```

# Python Version Consistency

The project maintains consistent Python versions across all configuration files (`pyproject.toml`, GAE service yamls, GitHub Actions workflows, the dev container Dockerfile, and `dev_appserver.sh`). Use the provided script to check or update versions:

```bash
# Check Python version consistency
$ ./ops/check_python_version.sh

# Update all files to match .python-version
$ ./ops/check_python_version.sh --update
```

The source of truth for the Python version is the `.python-version` file in the repository root.
