# django.health

A daily overview of Django's community health. The static dashboard is served with GitHub Pages and refreshed by a cron workflow.

## What it shows

- Trac ticket ingress and egress, separating fixed tickets from other closures and missing resolutions.
- Trac triage workflow queues and patch state.
- django/django pull request flow with merged and closed unmerged outcomes.
- Active contributors within selectable time frames.
- Self-reported AI-assisted pull requests from the Django PR disclosure flag.
- New Features board pipeline stages, labels, and aging ideas.
- DEP stages and open proposals.
- Activity and open item counts across every public repository in the django organization.

## Data sources

- GitHub REST API for repositories, issues, and pull requests.
- GitHub GraphQL API for django/django version tags and release dates.
- Django Trac CSV export at https://code.djangoproject.com/query.
- Public Django New Features project board at https://github.com/orgs/django/projects/24.
- DEP stage directories in django/deps.

Generated chart data lives in `site/data/` as JSON files. These files are marked as generated in `.gitattributes`. The page markup, styles, and scripts in `site/` stay static.

## Local preview

Serve the site directory with any static file server.

```sh
python3 -m http.server 8000 --directory site
```

Open http://localhost:8000.

## Updating data locally

Set a GitHub token and run the update script.

```sh
GITHUB_TOKEN=... python3 scripts/update_data.py
```

The script uses only the Python standard library.

## Daily workflow

`.github/workflows/update-data.yml` runs at 00:00 UTC every day. It regenerates the JSON files and deploys `site/` to GitHub Pages. It also runs on pushes to `main` and on manual dispatch.

In repository settings, set Pages source to GitHub Actions.

## Owner and sponsor

Owner: [codingjoe.dev](https://codingjoe.dev)

Sponsor: [relays.to](https://relays.to)

## License

[CC BY-ND 4.0](https://creativecommons.org/licenses/by-nd/4.0/). See `LICENSE`.
