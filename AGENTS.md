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
- Refresh dashboard data: `just refresh`. It needs a GitHub token.
- Fetch the latest workflow data: `just fetch`.

There is no test suite.

## Linting

Use `prek run --files <files>` for linting and nothing else. Do not run linters directly.

## Naming

You MUST ALWAYS follow the [naming-things](https://raw.githubusercontent.com/codingjoe/naming-things/refs/heads/main/README.md) guidelines.

Bots and agents MUST fetch the guidelines before working:

```sh
curl -sSL https://raw.githubusercontent.com/codingjoe/naming-things/refs/heads/main/README.md | head -n 1000
```
