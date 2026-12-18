# django.health

A daily dashboard for Django community health. GitHub Pages serves the static site. A cron workflow updates the data every day.

## What it shows

- Trac ticket intake and closures. The charts separate fixed tickets from other closures and missing resolutions.
- Trac triage queues and patch state.
- Resolution time and lines of code for fixed Trac tickets that match merged django/django pull requests.
- django/django pull request flow with merged and closed-without-merge outcomes.
- Active contributors in selectable time ranges.
- Monthly pull request reviews on django/django, split by Django organization membership.
- Self-reported AI-assisted pull requests from the Django pull request disclosure flag.
- New Features board stages, labels, backlog change, and the age of open ideas.
- DEP stages and open proposals.
- Issue and pull request flow across all public django repositories.

## Data sources

- GitHub REST API for repositories, issues, and pull requests.
- GitHub GraphQL API for django/django version tags, release dates, and pull request reviews.
- Django Trac CSV export at https://code.djangoproject.com/query.
- Public Django New Features project board at https://github.com/orgs/django/projects/24.
- DEP stage directories in django/deps.

The update script writes chart data to JSON files in `site/data/`, which Git ignores. The deployment workflow generates these files before upload. The markup, styles, and scripts in `site/` stay static.

## Local preview

Run `just serve` to serve the `site` directory locally.

```sh
just serve
```

Open http://localhost:8000. The local preview loads live data from `https://django.health/data`. To use local JSON files instead, open http://localhost:8000/?data=./data. The `data` query parameter accepts any base URL.

## Update data locally

Download the latest data from the update workflow artifact.

```sh
just fetch
```

Refresh the data from the GitHub API. The recipe uses `GITHUB_TOKEN`, `GH_TOKEN`, or `gh auth token`.

```sh
just refresh
```

The script uses only the Python standard library.

## Daily workflow

`.github/workflows/update-data.yml` runs at 00:00 UTC every day. It regenerates the JSON files and deploys `site/` to GitHub Pages. It also runs on manual runs.

In repository settings, set the Pages source to GitHub Actions.

The workflow token cannot read private organization membership, so the dashboard uses public Django organization members.

## Owner and sponsor

Owner: [codingjoe.dev](https://codingjoe.dev)

Sponsor: [relays.to](https://relays.to)

## License

[CC BY-ND 4.0](https://creativecommons.org/licenses/by-nd/4.0/). See `LICENSE`.
