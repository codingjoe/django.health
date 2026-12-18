# Serve the site locally on http://localhost:8000
serve:
    python3 -m http.server 8000 --directory site

# Refresh dashboard data from the GitHub API
refresh:
    @test -n "${GITHUB_TOKEN:-${GH_TOKEN:-}}" || { echo "Set GITHUB_TOKEN or GH_TOKEN" >&2; exit 1; }
    GITHUB_TOKEN="${GITHUB_TOKEN:-${GH_TOKEN:-}}" uv run scripts/update_data.py

# Download the latest dashboard data from the update workflow artifact
fetch:
    @rm -rf site/data
    gh run download --repo codingjoe/django.health --name dashboard-data --dir site/data
