# AGENTS.md

## Project

Static dashboard for Django community health. `site/` holds the static HTML, CSS, and JavaScript. `scripts/update_data.py` fetches data from GitHub, Django Trac, and other sources and writes JSON files to `site/data/`. Git ignores `site/data/`. A cron workflow regenerates the data and deploys `site/` to GitHub Pages.

## Data sources

`scripts/update_data.py` reads these sources:

- GitHub REST API (`https://api.github.com`): issues and pull requests for all public `django` organization repositories, public organization members, and `django/deps` stage directories. Authenticate with `Authorization: Bearer $GITHUB_TOKEN`.
- GitHub GraphQL API (`https://api.github.com/graphql`): `django/django` release tags, merged pull request metrics, pull request reviews, and GitHub Sponsors data. It covers sponsorship counts, breakdowns, and goals for django and critical project maintainers. Authenticate with `GITHUB_TOKEN`. Sponsor totals include only GitHub Sponsors.
- Django Trac CSV export (`https://code.djangoproject.com/query`): open and closed tickets, including keywords. Pass `format=csv` and `status=!closed` or `status=closed`. No authentication. The keyword parser splits on commas and whitespace. Keyword counts ignore case and use the most common spelling.
- OSV.dev API (`https://api.osv.dev/v1/query`): Django advisories for the PyPI `django` package. The update script removes duplicate CVEs. If NVD has a publication date, the script uses that date. If NVD has no date, the script uses the PyPI advisory date. No authentication.
- Django New Features project board (`https://github.com/orgs/django/projects/24/views/1`): parses the embedded `memex-paginated-items-data` JSON from the public HTML page. No authentication.
- Django Software Foundation fundraising page (`https://www.djangoproject.com/fundraising/`): current annual goal progress. No authentication.
- Django Fellows (`https://www.djangoproject.com/fundraising/#who-are-the-django-fellows`): the update script stores fixed fellowship terms for current and former Fellows. No authentication is necessary at runtime.
- DSF 2024 Annual Impact Report (`https://www.djangoproject.com/foundation/reports/2024/`): 2024 revenue and spending breakdown. No authentication.
- ProPublica Nonprofit Explorer API (`https://projects.propublica.org/nonprofits/api/v2/organizations/262708549.json`): DSF Form 990 summaries. No authentication.
- DSF board minutes archive (`https://github.com/django/dsf-minutes`): treasurer-reported balances and prior-year fundraising results. No authentication.
- GitHub commit history for critical project repositories: 90-day active contributor counts. Authenticate with `GITHUB_TOKEN`.
- PyPI BigQuery public dataset (`bigquery-public-data.pypi.distribution_metadata`): classifiers, repository URLs, and GitHub Sponsors links for critical packages. Authenticate with a Google Cloud service account through `GOOGLE_APPLICATION_CREDENTIALS_JSON` or `GOOGLE_APPLICATION_CREDENTIALS`.
- top-pypi-packages 30-day download totals (`https://hugovk.github.io/top-pypi-packages/top-pypi-packages-30-days.min.json`): monthly download counts for critical packages. No authentication.
- PyPI JSON API (`https://pypi.org/pypi/{package}/json`): fallback metadata for critical packages missing from BigQuery. No authentication.
- `.github/FUNDING.yml` files in critical project repositories and account `.github` repositories: listed sponsor accounts. No authentication.

Set `GITHUB_TOKEN` and Google Cloud credentials before refreshing data. `just refresh` also accepts `GH_TOKEN`. The script writes JSON files to `site/data/`, which Git ignores. Use `just serve` to preview the data. Use `just fetch` to download the latest workflow artifact.

## Development

- Use `uv` for Python commands. `pyproject.toml` defines the Python requirement and project metadata.
- Run `just` to list available commands.
- Preview the site locally: `just serve`. It serves `site/` at http://localhost:8000.
- Refresh dashboard data: `just refresh`. It needs a GitHub token and reuses the shared local cache.
- Fetch the latest workflow data: `just fetch`.
- Run tests: `uv run --group test pytest`.

Tests live in `tests/` and use pytest fixtures. GitHub Actions runs pytest with coverage on Ubuntu and uploads coverage to Codecov.

## Data caching

Follow these principles when adding or changing data sources:

- Measure before caching. Fetch a source fully when the full work takes only a small number of requests or seconds.
- Do not cache a source only because it is mutable or incrementally possible. Require a large timing cost and a reliable change signal.
- Cache raw source data needed for merging, not aggregate outputs. Recompute aggregates every run.
- For append-only history, make sure that ancestry and immutable refs are accurate. Rebuild when a rare semantic boundary changes. Use full replay at rare boundaries instead of complex checkpoint rewind logic.
- For mutable APIs, use change cursors with overlap. Merge by stable identity. Schedule full reconciliation.
- Treat cache as an optional accelerator. When cache data is missing, corrupt, or incompatible, rebuild the full source.
- Version the cache schema. Write cache files atomically after a successful update.
- Use the shared user cache outside worktrees for local development. Use GitHub Actions cache in CI. Serialize cache access with a file lock.
- Never commit generated cache state.
- Compare incremental output with a fresh full rebuild before shipping.

## UI conventions

- Do not use middle dots (`·`) as separators in UI copy, tiles, tooltips, or footer text. Stack related values on separate lines or lay them out as separate elements with spacing.
- Write chart descriptions for the visible chart. Put data collection, filtering, and calculation details in the data source notes.

## Linting

Use `prek run --files <files>` for linting and nothing else. Do not run linters directly.

## Naming

You MUST ALWAYS follow the [naming-things](https://raw.githubusercontent.com/codingjoe/naming-things/refs/heads/main/README.md) guidelines.

Bots and agents MUST fetch the guidelines before working:

```sh
curl -sSL https://raw.githubusercontent.com/codingjoe/naming-things/refs/heads/main/README.md | head -n 1000
```
