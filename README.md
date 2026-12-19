# django.health

An hourly dashboard for Django community health. GitHub Pages serves the static site. A cron workflow updates the data every hour.

## What it shows

- Trac ticket intake and closures. The charts separate fixed tickets from other closures and missing resolutions.
- Trac triage queues and patch state.
- Resolution time and lines of code for fixed Trac tickets that match merged django/django pull requests.
- Code half-life matrix by feature release for newly added Python lines under django/ in django/django.
- django/django pull request flow with merged and closed-without-merge outcomes.
- Active contributors in selectable time ranges.
- Monthly pull request reviews on django/django, split by Django organization membership.
- Monthly active reviewers and code submitters on django/django.
- Self-reported AI-assisted pull requests from the Django pull request disclosure flag.
- New Features board stages, labels, backlog change, and the age of open ideas.
- DEP stages and open proposals.
- Issue and pull request flow across all public django repositories.

## Data sources

- GitHub REST API for repositories, issues, and pull requests.
- GitHub GraphQL API for django/django version tags, release dates, and pull request reviews.
- django/django git history and feature release tags for code shipments and line survival. Formatting-only revisions in `.git-blame-ignore-revs` are excluded.
- Django Trac CSV export at https://code.djangoproject.com/query.
- Public Django New Features project board at https://github.com/orgs/django/projects/24.
- DEP stage directories in django/deps.

The update script writes chart data to JSON files in `site/data/`, which Git ignores. The deployment workflow generates these files before upload. The markup, styles, and scripts in `site/` stay static.

## Local development

Run `just` to list available commands. Open http://localhost:8000 for the local preview.

`just fetch` downloads the latest workflow artifact into `site/data/` for a fast preview without a GitHub token. `just refresh` runs the update script locally and incrementally rebuilds the dashboard. It reuses the shared user cache in `~/.cache/django-health` across worktrees. Set `DJANGO_HEALTH_CACHE_DIR` to use another cache directory.

The cache stores only expensive sources: Django git history, GitHub issues and pull requests, and Django pull request reviews. Mutable caches reconcile fully once a week. Missing, corrupt, or incompatible cache data triggers a full fetch for that source. Delete the cache directory to force a clean rebuild. Cache loss only causes a slower rebuild.

## Hourly workflow

`.github/workflows/update-data.yml` runs at minute 0 of every hour. It regenerates the JSON files and deploys `site/` to GitHub Pages. It also runs on manual runs.

The workflow restores and saves the dashboard cache with GitHub Actions cache and sets `DJANGO_HEALTH_CACHE_DIR` to `.cache/django-health`. The Actions cache is CI-only. Local worktrees share the user cache instead.

In repository settings, set the Pages source to GitHub Actions.

The workflow token cannot read private organization membership, so the dashboard uses public Django organization members.
