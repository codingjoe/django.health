# django.health

A daily overview of Django's community health. The static dashboard is served with GitHub Pages and refreshed by a cron workflow.

## What it shows

- Trac ticket ingress and egress, open backlog, resolutions, and patch state.
- django/django pull request flow, merged PRs, and release timeline events.
- Active contributors within selectable time frames.
- AI-assisted pull requests from the Django PR disclosure flag.
- Trac tickets closed with and without a patch.
- Open states for django/deps and django/new-features.
- Activity and open queues across every public repository in the django organization.

## Data sources

- GitHub REST API for repositories, issues, and pull requests.
- GitHub GraphQL API for django/django version tags and release dates.
- Django Trac CSV export at https://code.djangoproject.com/query.

Generated chart data lives in `site/data/` as JSON files. The page markup, styles, and scripts in `site/` stay static.

## Local preview

Serve the site directory with any static file server.

```sh
python3 -m http.server 8000 --directory site
```

Open http://localhost:8000.

## Updating data locally

Set a GitHub token and run the update script.

```sh
GITHUB_TOKEN=... python3 scripts/update_data.py --output site/data
```

The script uses only the Python standard library.

## Daily workflow

`.github/workflows/update-data.yml` runs at 00:00 UTC every day. It runs the data tests, regenerates the JSON files, and deploys `site/` to GitHub Pages. It also runs on pushes to `main` and on manual dispatch.

In repository settings, set Pages source to GitHub Actions.

## Tests

```sh
python3 -m unittest discover -s tests
```
