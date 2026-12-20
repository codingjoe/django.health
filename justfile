set default-list
export GH_REPO := "codingjoe/django.health"

[group('site')]
[doc('Serve the site locally')]
serve port='8000':
    uv run python -m http.server --bind 127.0.0.1 --directory site {{port}}

[group('data')]
[doc('Refresh dashboard data from the GitHub API')]
refresh:
    GITHUB_TOKEN="${GITHUB_TOKEN:-${GH_TOKEN:-$(gh auth token)}}" uv run scripts/update_data.py

[group('data')]
[doc('Download the latest dashboard data from the update workflow artifact')]
fetch:
    @rm -rf site/data
    gh run download --repo {{GH_REPO}} --name dashboard-data --dir site/data
