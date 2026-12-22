# The Blue Alliance Agent Guide

The Blue Alliance (TBA) is a FIRST Robotics Competition (FRC) data archive and scouting tool, running on Google App Engine (Python 3, Flask, Jinja2, Cloud Datastore via NDB, Redis, Cloud Tasks). Upstream data comes from the FRC Events API.

## Architecture
- The web and api services serve requests by reading Datastore. The tasks services (cron jobs and deferred tasks) fetch upstream data, compute statistics, and write to Datastore. All services share one Datastore.
- Caching happens at several levels, so a write can stay invisible until caches clear; see docs/Architecture/Architecture-Caching.md.

## Key Conventions
- Write every Datastore change through a manipulator in `common/manipulators/`. Manipulators clear the caches and fire the hooks that depend on the change, which a direct `put()` skips. Read through `common/queries/`, which handles caching.
- Type every Python change well enough to pass `make typecheck` (pyrefly). Fix new errors rather than adding them to `pyrefly_baseline.json`, which only holds old ones.
- Every code change ships with tests.
- Tests raise `NeedIndexError` when a query needs a composite index that `src/index.yaml` doesn't define, as production does. Rewrite the query, or add the index and say so in the PR: it has to finish building in production before the query works.
- Run async work through `defer()` to a task queue (see docs/common/Queues-and-defer.md).
- Local dev configuration lives in `tba_dev_config.json`.
- Code was migrated from Python 2; docs/Developing/Py2ToPy3.md covers the differences.

## Pull Requests
- A PR that changes what a user sees (PWA routes and components, Jinja templates, CSS, email templates, or a bug fix whose effect shows on a page) should have a `## Screenshots` table in its description with Before, After, and Diff columns, one row per affected state. The `pr-screenshots` skill has the steps. If a change has no visible effect, say so in the description instead.
- Check every layout or CSS change at the standard widths with worst-case data before opening the PR; the skill lists the widths and data.
- Reviewers should ask for the table when a UI PR lacks it.
- Screenshots show reviewers what changed, never that nothing broke. Every change still needs tests that would fail if it broke production: unit tests beside the code, Playwright route specs for PWA routes, and the Ops Fullstack Test (`ops/test_ops.sh`), which boots the whole stack in CI.

## Development Setup
**Recommended**: Use docker compose for the local dev server, and `uv` for Python tooling (tests, linting).

See docs/Setup/Setup-Guide.md for setup instructions.

```bash
# Start dev environment with docker compose (always use --build)
docker compose up --build

# Access shell in container
docker compose exec tba bash

# View logs
docker compose logs -f tba
docker compose logs -f webpack
```

## Running Python Commands
Use the `make` targets below for standard tasks; they wrap `uv run` with the right dependency groups. For anything else, use `uv run --group <group> ...` (for example `uv run --group dev python3 script.py`). If `.venv` doesn't exist yet, run `make sync`.

`.venv` belongs to the host. The `tba` and `webpack` containers keep their own venv at `/venv` (set by `UV_PROJECT_ENVIRONMENT` in `docker-compose.yml`), so inside a container use `uv run`/`make`, or `source /venv/bin/activate`.

```bash
make test               # Run all tests
make lint               # Run Python linters
make typecheck          # Run pyrefly type checker
make sync               # Sync/install all dev dependencies
make freeze             # Generate src/requirements.txt for GAE deploy
```

## Testing & Linting
Tests and linting use `uv` for dependency management. Dependencies are synced automatically on first `make` invocation.

**Run commands inside Docker when the container is running, otherwise run locally.** Check with `docker compose ps tba` — if the `tba` service is up, prefix commands with `docker compose exec tba`. Example:

```bash
# Container running
docker compose exec tba make test ARGS='src/backend/...'

# Container not running
make test ARGS='src/backend/...'
```

```bash
# pytest arguments go in ARGS (a file, file::Class::method, or -k "pattern")
make test ARGS='src/backend/common/helpers/tests/tbans_helper_test.py::TestTBANSHelper'

# Lint Python (black --check + flake8); ARGS='--fix' runs black first
make lint ARGS='--fix'
```

## File Organization
- `*.yaml` files in `src/` define GAE services (api.yaml, web.yaml, tasks_*.yaml, cron.yaml, queue.yaml, etc.)
- Each service has a `main.py` entrypoint
- Shared code lives in `src/backend/common/`
- Legacy Python 2 code in `old_py2/` (deprecated, do not modify)

## Key Documentation
- [Architecture Overview](docs/Architecture/Architecture-Overview.md)
- [Data Model](docs/Architecture/Architecture-Data-Model.md)
- [Development Runbook](docs/Developing/Development-Runbook.md)
- [Contributing Guidelines](docs/Setup/Contributing.md)
- [Sitevars](docs/common/Sitevars.md)
- [Queues and Tasks](docs/common/Queues-and-defer.md)

## Common Workflows
- **Add new model**: Create in `common/models/`, add manipulator, add queries
- **Add API endpoint**: Create handler in `api/handlers/`, add route in `api/main.py`, update OpenAPI spec
- **Add web page**: Create handler in `web/handlers/`, template in `web/templates/`, route in `web/main.py`
- **Add async task**: Use `defer()` to enqueue, create handler in `tasks_io/` or `tasks_cpu/`
- **Add configuration**: Use Sitevar (see docs/common/Sitevars.md)
- **Update API/models**: Reflect changes in `src/backend/web/static/swagger/*.json` OpenAPI specs (api_v3.json, api_trusted_v1.json, client_v9.json), bump spec version number, add a changelog to the `x-changes` property if it exists, then regenerate PWA client by running `make pwa-generate-api` (runs `pwa/generate-api.sh` in Docker; use `cd pwa && ./generate-api.sh` if node/pnpm are installed locally)

## Tournament Structures

### FIRST Championship
At the FIRST Championship, teams are split into 8 divisions. Each division runs a full tournament to crown division Champions. Those 8 division Champions then compete in the **Championship Playoffs** on the **Einstein fields** (event type `CMP_FINALS`) to determine the overall Championship Winners.

### District Championships
Some district championships have grown large enough to split into multiple divisions (either 2 or 4, depending on the district). These divisions feed into a finals field that mirrors the Einstein structure, though it is not officially called Einstein. Not all district championships use this format — smaller ones run as a single standard tournament.

### Standard Tournament Format (pre-2023 vs. 2023+)
See [Data Idiosyncrasies](#data-idiosyncrasies) for notes on the elimination bracket format change (single-elimination BO3 before 2023, Double Elimination from 2023 onward).

### Game Manual
The 2026 FIRST Game Manual (authoritative source for tournament rules and structure) is available at:
https://firstfrc.blob.core.windows.net/frc2026/Manual/2026GameManual.pdf

If unsure about tournament structure details, consult this manual.

## Data Idiosyncrasies
FRC data has several quirks that are important to understand when working with historical records:

- **Award renames**: The Chairman's Award was renamed to the Impact Award in fall of 2022 — they are the same award. The Dean's List Award was renamed to the FIRST Leadership Award in fall of 2025 — they are the same award.
- **Award types**: FIRST has added and removed many award types over the years. Most `AwardType` values are not in active use today, but they still appear in historical records.
- **Score breakdowns**: Match score breakdowns only became available in 2015. Finer details such as foul points are unavailable for prior years.
- **Data completeness varies by era**: Event data may be fully populated, partially populated, or entirely missing. The further back in history, the less reliable the data. Rankings, alliances, match results, award data, and team lists may be partially or entirely absent on older events.
- **Reliability by year**: Data becomes more reliable around 2010. Prior to 2006, data is uncommon.
- **Elimination format**: FIRST implemented Double Elimination brackets starting in the 2023 season. Prior seasons used a single-elimination best-of-three bracket.

## Notes
- The PWA (Progressive Web App) is a separate project in `pwa/` with its own AGENTS.md
- GAE deployment via `ops/deploy/` scripts (maintainers only)
- Production data can be seeded locally (see docs/Developing/Development-Runbook.md)
- [tba-cli](https://github.com/the-blue-alliance/tba-cli) is a CLI tool for accessing TBA data via the API, useful when agents need to look at data from TBA

