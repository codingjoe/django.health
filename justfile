set default-list

[group('site')]
[doc('Serve the site locally')]
serve port='8000':
    uv run python -m http.server --bind 127.0.0.1 --directory site {{port}}

[group('data')]
[doc('Refresh dashboard data from the GitHub API')]
refresh:
    #!/usr/bin/env sh
    set -eu
    token="${GITHUB_TOKEN:-${GH_TOKEN:-$(gh auth token 2>/dev/null || true)}}"
    if [ -z "$token" ]; then
        echo "Set GITHUB_TOKEN or GH_TOKEN, or run gh auth login" >&2
        exit 1
    fi
    GITHUB_TOKEN="$token" uv run scripts/update_data.py

[group('data')]
[doc('Download the latest dashboard data from the update workflow artifact')]
fetch:
    @rm -rf site/data
    gh run download --repo codingjoe/django.health --name dashboard-data --dir site/data
