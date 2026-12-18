# Serve the site locally on http://localhost:8000
serve:
    python3 -m http.server 8000 --directory site

# Refresh dashboard data from the GitHub API
refresh:
    #!/usr/bin/env sh
    set -eu
    token="${GITHUB_TOKEN:-${GH_TOKEN:-$(gh auth token 2>/dev/null || true)}}"
    if [ -z "$token" ]; then
        echo "Set GITHUB_TOKEN or GH_TOKEN, or run gh auth login" >&2
        exit 1
    fi
    GITHUB_TOKEN="$token" uv run scripts/update_data.py

# Download the latest dashboard data from the update workflow artifact
fetch:
    @rm -rf site/data
    gh run download --repo codingjoe/django.health --name dashboard-data --dir site/data
