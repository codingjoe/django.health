# AGENTS.md

## Project

Static dashboard for Django community health. `site/` holds the static HTML, CSS, and JavaScript. `scripts/update_data.py` fetches data from GitHub, Django Trac, and other sources and writes JSON files to `site/data/`. Git ignores `site/data/`. A cron workflow regenerates the data and deploys `site/` to GitHub Pages.

## Data sources

`scripts/update_data.py` reads these sources:

- GitHub REST API (`https://api.github.com`): issues and pull requests for all public `django` organization repositories, public organization members, and `django/deps` stage directories. Authenticate with `Authorization: Bearer $GITHUB_TOKEN`.
- GitHub GraphQL API (`https://api.github.com/graphql`): `django/django` release tags, merged pull request metrics, and pull request reviews. Authenticate with `GITHUB_TOKEN`.
- Django Trac CSV export (`https://code.djangoproject.com/query`): open and closed tickets. Pass `format=csv` and `status=!closed` or `status=closed`. No authentication.
- Django New Features project board (`https://github.com/orgs/django/projects/24/views/1`): parses the embedded `memex-paginated-items-data` JSON from the public HTML page. No authentication.

Set `GITHUB_TOKEN` before refreshing data. `just refresh` also accepts `GH_TOKEN`. The script writes JSON files to `site/data/`, which Git ignores. Run `just serve` to preview the data or `just fetch` to download the latest workflow artifact.

## Development

- Use `uv` for Python commands. `pyproject.toml` defines the Python requirement and project metadata.
- Run `just` to list available commands.
- Preview the site locally: `just serve`. It serves `site/` at http://localhost:8000.
- Refresh dashboard data: `just refresh`. It needs a GitHub token and reuses the shared local cache.
- Fetch the latest workflow data: `just fetch`.

There is no test suite.

## Data caching

Follow these principles when adding or changing data sources:

- Measure before caching. Fetch a source fully when the full work is a few requests or seconds.
- Do not cache a source only because it is mutable or incrementally possible. Require a large timing cost and a reliable change signal.
- Cache raw source data needed for merging, not aggregate outputs. Recompute aggregates every run.
- For append-only history, validate ancestry and immutable refs. Rebuild when a rare semantic boundary changes. Prefer full replay at rare boundaries over complex checkpoint rewind logic.
- For mutable APIs, use change cursors with overlap, merge by stable identity, and schedule full reconciliation.
- Treat cache as an optional accelerator. Missing, corrupt, or incompatible cache data triggers a full rebuild for that source.
- Version the cache schema. Write cache files atomically after a successful update.
- Use the shared user cache outside worktrees for local development. Use GitHub Actions cache in CI. Serialize cache access with a file lock.
- Never commit generated cache state.
- Compare incremental output with a clean full rebuild before shipping.

## Linting

Use `prek run --files <files>` for linting and nothing else. Do not run linters directly.

## Naming

You MUST ALWAYS follow the [naming-things](https://raw.githubusercontent.com/codingjoe/naming-things/refs/heads/main/README.md) guidelines.

Bots and agents MUST fetch the guidelines before working:

```sh
curl -sSL https://raw.githubusercontent.com/codingjoe/naming-things/refs/heads/main/README.md | head -n 1000
```
