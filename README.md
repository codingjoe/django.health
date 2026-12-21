# django.health

An hourly dashboard for Django community health. GitHub Pages serves the static site. A cron workflow updates the data every hour.

## What it shows

- Trac ticket intake and closures. The charts separate fixed tickets from other closures and closures with no resolution.
- Trac triage queues and patch state.
- Django CVE advisories published each month from OSV.dev and Trac tickets tagged not-security, with combined monthly security work, opened, closed, and fixed ticket counts.
- Ticket age and lines of code for fixed Trac tickets that match merged main-branch django/django pull requests. Each ticket appears once. The match needs an explicit Fixed or Fixes reference in the pull request title.
- Code half-life matrix by feature release and main for Python lines added under django/ in django/django.
- Contributor tenure matrix by feature release and main for commit authors in django/django.
- django/django pull request flow with merged and closed-without-merge outcomes.
- Active contributors in selectable time ranges.
- Monthly pull request reviews on django/django by Django Fellows, Django organization members, and other reviewers.
- Django Fellowship workload for the last 5 years: pull requests reviewed, Trac tickets triaged, and security work.
- Monthly active reviewers and code submitters on django/django.
- Self-reported AI-assisted pull requests from the Django pull request disclosure flag.
- New Features board stages, labels, backlog change, and the age of open ideas.
- DEP stages and open proposals.
- Issue and pull request flow across all public django repositories.
- DSF fundraising progress, Form 990 history, 2024 budget breakdown, board-minute balances, GitHub Sponsors progress, and public sponsor counts for top critical community projects.
- Project contributors from git authors and co-authors, with bots excluded, linked to GitHub profiles.

## Data sources

- GitHub REST API for repositories, issues, and pull requests.
- GitHub GraphQL API for django/django version tags, release dates, pull request reviews, and sponsor data for django and critical project maintainers. Non-GitHub funding platforms do not count toward sponsor totals.
- The dashboard uses django/django git history and final feature release tags. It tracks code shipments and line survival in Python files under django/. Release snapshots use the final release tag tree. It uses the same history for contributor activity across all files. Main shows changes on main after the latest final feature release. The code half-life chart excludes formatting-only revisions in `.git-blame-ignore-revs` from line survival.
- Django Trac CSV export at https://code.djangoproject.com/query. The keyword parser splits on commas and whitespace. Keyword counts ignore case.
- OSV.dev API for Django advisories in the PyPI django package.
- Public Django New Features project board at https://github.com/orgs/django/projects/24.
- DEP stage directories in django/deps.
- Django Software Foundation fundraising page at https://www.djangoproject.com/fundraising/.
- The update script stores fixed fellowship terms for current and former Django Fellows from https://www.djangoproject.com/fundraising/#who-are-the-django-fellows. The Fellowship section counts each django/django pull request with a Fellow review. If a Trac ticket is closed or past Unreviewed, the section counts it in its creation month. Security work includes CVE advisories and Trac tickets tagged not-security.
- DSF 2024 Annual Impact Report at https://www.djangoproject.com/foundation/reports/2024/.
- ProPublica Nonprofit Explorer API for DSF Form 990 filings, EIN 26-2708549.
- DSF board minutes archive at https://github.com/django/dsf-minutes for balances and prior-year fundraising results.
- `.github/FUNDING.yml` files in critical project repositories and account `.github` repositories for sponsor account discovery.
- PyPI BigQuery public dataset (`bigquery-public-data.pypi.distribution_metadata`) for classifiers, repository URLs, and GitHub Sponsors links of critical project packages.
- top-pypi-packages 30-day download totals at https://hugovk.github.io/top-pypi-packages/.
- PyPI JSON API for metadata of critical packages that are not in BigQuery.
- GitHub commit history for critical project repositories for 90-day active contributor counts.
- Git history of the django.health repository for project authors and co-authors.

The update script writes chart data to JSON files in `site/data/`, which Git ignores. The deployment workflow generates these files before upload. The markup, styles, and scripts in `site/` stay static.

## Assets

The Fellowship section background uses [The Fellowship of the Ring silhouette](https://tolkiengateway.net/wiki/File:The_Fellowship_of_the_Ring_silhouette.svg) from Tolkien Gateway. The file is licensed under the GNU Free Documentation License 1.2 or later.

## Local development

Run `just` to list available commands. Open http://localhost:8000 for the local preview.

`just fetch` downloads the latest workflow artifact into `site/data/` for a fast preview without a GitHub token. `just refresh` runs the update script locally and incrementally rebuilds the dashboard. It needs a Google Cloud service account with BigQuery access, supplied through `GOOGLE_APPLICATION_CREDENTIALS_JSON` or `GOOGLE_APPLICATION_CREDENTIALS`. It reuses the shared user cache in `~/.cache/django-health` across worktrees. Set `DJANGO_HEALTH_CACHE_DIR` to use another cache directory.

The cache stores only expensive sources: Django git history, GitHub issues and pull requests, Django pull request reviews, and PyPI package metadata from BigQuery. The cache fully reconciles mutable sources once a week. When cache data is missing, corrupt, or incompatible, the script fetches the full source. Delete the cache directory to force a clean rebuild. Cache loss only causes a slower rebuild.

Run tests with `uv run --group test pytest`.

## Hourly workflow

`.github/workflows/update-data.yml` runs at minute 0 of every hour. It regenerates the JSON files and deploys `site/` to GitHub Pages. It also runs on manual runs. Before deployment, the workflow replaces the asset version placeholder in `site/index.html` with the short commit hash for cache busting. This forces browsers to load the new assets.

The workflow restores and saves the dashboard cache with GitHub Actions cache and sets `DJANGO_HEALTH_CACHE_DIR` to `.cache/django-health`. The Actions cache is CI-only. Local worktrees share the user cache instead.

Set the `GOOGLE_APPLICATION_CREDENTIALS_JSON` repository secret to a Google Cloud service account key with BigQuery access.

In repository settings, set the Pages source to GitHub Actions.

The workflow token cannot read private organization membership, so the dashboard uses public Django organization members.
