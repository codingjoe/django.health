#!/usr/bin/env python3
"""Fetch Django community data and write static dashboard JSON files."""

import bisect
import collections
import csv
import datetime as dt
import fcntl
import gzip
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
import typing
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from google.cloud import bigquery
from google.oauth2 import service_account

DJANGO_ORGANIZATION = "django"


class DjangoFellowship:
    """
    Django Fellows and their paid fellowship terms.

    Each term includes its start date and end date. Ongoing terms end at
    dt.date.max. The Django Software Foundation publishes the Fellow list.
    """

    # When the Fellow list changes, update the terms manually.
    TERMS: dict[str, tuple[tuple[dt.date, dt.date], ...]] = {
        "berkerpeksag": ((dt.date(2014, 10, 27), dt.date(2015, 1, 18)),),
        "carltongibson": ((dt.date(2018, 1, 1), dt.date(2023, 3, 31)),),
        "felixxm": ((dt.date(2019, 4, 1), dt.date(2024, 3, 31)),),
        "jacobtylerwalls": ((dt.date(2025, 8, 25), dt.date.max),),
        "nessita": ((dt.date(2023, 4, 1), dt.date.max),),
        "sarahboyce": ((dt.date(2024, 4, 1), dt.date.max),),
        "timgraham": ((dt.date(2014, 10, 27), dt.date(2019, 3, 31)),),
    }

    NAMES: dict[str, str] = {
        "berkerpeksag": "Berker Peksag",
        "carltongibson": "Carlton Gibson",
        "felixxm": "Mariusz Felisiak",
        "jacobtylerwalls": "Jacob Walls",
        "nessita": "Natalia Bidart",
        "sarahboyce": "Sarah Boyce",
        "timgraham": "Tim Graham",
    }

    @classmethod
    def is_paid_fellow(cls, login: str, reviewed_at: dt.date) -> bool:
        return any(
            started_at <= reviewed_at <= ended_at
            for started_at, ended_at in cls.TERMS.get(login, ())
        )


GITHUB_API = "https://api.github.com"
GITHUB_GRAPHQL = "https://api.github.com/graphql"
CODE_HALF_LIFE_REPOSITORY = "https://github.com/django/django.git"
CODE_HALF_LIFE_PATHSPEC = ":(glob)django/**/*.py"
CODE_HALF_LIFE_IGNORE_FILE = ".git-blame-ignore-revs"
MAIN_BRANCH_LABEL = "main"
PENDING_RELEASE_LABEL = "pending"
CACHE_SCHEMA_VERSION = 1
CODE_HISTORY_SCHEMA_VERSION = 6
CACHE_DIRECTORY_ENVIRONMENT_VARIABLE = "DJANGO_HEALTH_CACHE_DIR"
CACHE_DIRECTORY_NAME = "django-health"
CACHE_LOCK_FILENAME = ".lock"
CACHE_STATE_FILENAME = "cache-state.json"
GITHUB_ITEMS_CACHE_FILENAME = "github-items.json.gz"
GITHUB_REVIEWS_CACHE_FILENAME = "github-reviews.json.gz"
CODE_HISTORY_STATE_FILENAME = "code-history-state.json.gz"
CODE_HISTORY_REPOSITORY_DIRECTORY = "django.git"
CACHE_FULL_RECONCILE_INTERVAL = dt.timedelta(days=7)
GITHUB_CHANGE_OVERLAP = dt.timedelta(minutes=5)
GITHUB_ITEMS_SOURCE = "github_items"
GITHUB_REVIEWS_SOURCE = "github_reviews"
TRAC_BASE_URL = "https://code.djangoproject.com"
USER_AGENT = "django.health-dashboard/1.0 (+https://github.com/codingjoe/django.health)"
RELEASE_URL = "https://github.com/django/django/tree/{version}"
NEW_FEATURES_BOARD_URL = "https://github.com/orgs/django/projects/24/views/1"
NEW_FEATURES_BOARD_CANONICAL_URL = "https://github.com/orgs/django/projects/24"
DSF_FUNDRAISING_URL = "https://www.djangoproject.com/fundraising/"
DSF_ANNUAL_REPORT_2024_URL = "https://www.djangoproject.com/foundation/reports/2024/"
DSF_FILINGS_URL = (
    "https://projects.propublica.org/nonprofits/api/v2/organizations/262708549.json"
)
DSF_MINUTES_ARCHIVE_URL = (
    "https://github.com/django/dsf-minutes/archive/refs/heads/main.tar.gz"
)
GITHUB_BASE_URL = "https://github.com"
GITHUB_RAW_BASE_URL = "https://raw.githubusercontent.com"
GITHUB_SPONSORS_BASE_URL = "https://github.com/sponsors/"
PYPI_PROJECT_URL_TEMPLATE = "https://pypi.org/pypi/{name}/json"
TOP_PYPI_PACKAGES_URL = (
    "https://hugovk.github.io/top-pypi-packages/top-pypi-packages-30-days.min.json"
)
BIGQUERY_CREDENTIALS_ENVIRONMENT_VARIABLE = "GOOGLE_APPLICATION_CREDENTIALS_JSON"
GITHUB_REPOSITORY_PATTERN = re.compile(r"^https?://github\.com/([^/\s]+)/([^/\s#?]+)")
GITHUB_SPONSORS_PROFILE_PATTERN = re.compile(
    r"^https?://github\.com/sponsors/([^/\s?#]+)/?(?:[?#].*)?$"
)
GITHUB_NON_REPOSITORY_OWNERS = frozenset(
    {"marketplace", "orgs", "settings", "sponsors", "topics"}
)
CRITICAL_PROJECT_ACTIVE_CONTRIBUTOR_DAYS = 90
CRITICAL_PROJECT_MINIMUM_DOWNLOADS = 2_500_000
CRITICAL_PROJECT_EXCLUDED_NAMES = frozenset({"django", "markdownify"})
CRITICAL_PYPI_CACHE_FILENAME = "critical-pypi-metadata.json.gz"
CRITICAL_PYPI_CACHE_VERSION = 1
CRITICAL_PYPI_FALLBACK_LIMIT = 50
CRITICAL_PROJECT_OVERRIDES = {
    "celery": {"label": "Celery"},
    "django-allauth": {"repository": "pennersr/django-allauth"},
    "django-debug-toolbar": {"label": "Django Debug Toolbar"},
    "django-ninja": {"label": "Django Ninja"},
    "django-prometheus": {"repository": "django-commons/django-prometheus"},
    "django-stubs": {"github_sponsor_handle": "typeddjango"},
    "django-stubs-ext": {"github_sponsor_handle": "typeddjango"},
    "djangorestframework": {
        "label": "Django REST Framework",
        "github_sponsor_handle": "encode",
    },
    "pytest-django": {"github_sponsor_handle": "pytest-dev"},
    "whitenoise": {"label": "WhiteNoise"},
}
DSF_FUNDRAISING_PATTERN = re.compile(
    r"(\d+)% funded \$([\d,]+\.\d{2}) donated of a \$([\d,]+\.\d{2}) USD goal for (\d{4})"
)
DSF_ANNUAL_REPORT_PATTERN = re.compile(
    r"For our 2024 budget of USD \$([\d,]+); \$([\d,]+) of our revenue comes from Corporate Donors, and \$([\d,]+) comes from individual donors\. Expenses comprise \$([\d,]+) of wages, \$([\d,]+) of grants, \$([\d,]+) of professional fees including hosting\. We also generated a surplus of \$([\d,]+)\."
)
DSF_MINUTES_FILE_PATTERN = re.compile(r"/(\d{4})/(\d{4}-\d{2}-\d{2})\.md$")
DSF_MINUTES_BALANCE_PATTERN = re.compile(r"### Balance\s+USD \$([\d,]+(?:\.\d+)?)")
DSF_MINUTES_FUNDRAISING_RESULT_PATTERN = re.compile(
    r"(\d{4}) Results:.*?raised \$([\d,]+(?:\.\d+)?)k"
)
FUNDING_CONFIG_GITHUB_LINE_PATTERN = re.compile(r"^github:\s*(.*)$")
BOARD_JSON_PATTERN = re.compile(
    r'<script type="application/json" id="memex-paginated-items-data">(.*?)</script>',
    re.DOTALL,
)
DEP_STAGES = ("final", "accepted", "draft", "rejected", "superseded", "withdrawn")

AI_USED_PATTERN = re.compile(
    r"^[ \t]*[-*]\s*\[[xX]\]\s*(?:\*\*)?(?:if\s+)?ai(?:\s+tools?)?\s+(?:were|was)\s+used\b",
    re.MULTILINE | re.IGNORECASE,
)
AI_NOT_USED_PATTERN = re.compile(
    r"^[ \t]*[-*]\s*\[[xX]\]\s*(?:\*\*)?no\s+ai(?:\s+tools?)?\s+(?:were|was)\s+used\b",
    re.MULTILINE | re.IGNORECASE,
)
AI_LABEL_PATTERN = re.compile(
    r"^(ai|ai[-_ ]assisted|ai[-_ ]generated|ai[-_ ]authored|copilot|llm)$",
    re.IGNORECASE,
)
VERSION_PATTERN = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?((?:a|b|rc)\d+)?$")
GIT_HUNK_PATTERN = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
GIT_BLAME_PATTERN = re.compile(r"^([0-9a-f]{40}) \d+ \d+")

TRAC_COMMON_COLUMNS = [
    "id",
    "time",
    "changetime",
    "status",
    "resolution",
    "type",
    "has_patch",
    "needs_better_patch",
    "needs_tests",
    "needs_docs",
    "easy",
    "owner",
    "reporter",
    "component",
]
TRAC_OPEN_EXTRA_COLUMNS = [
    "severity",
    "keywords",
    "stage",
    "version",
    "summary",
]
TRAC_CLOSED_COLUMNS = TRAC_COMMON_COLUMNS + ["keywords"]
TRAC_OPEN_COLUMNS = TRAC_COMMON_COLUMNS + TRAC_OPEN_EXTRA_COLUMNS

TAG_QUERY = """
query($owner: String!, $repo: String!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    refs(refPrefix: "refs/tags/", first: 100, after: $cursor, orderBy: {field: TAG_COMMIT_DATE, direction: ASC}) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        name
        target {
          __typename
          ... on Commit {
            committedDate
          }
          ... on Tag {
            target {
              ... on Commit {
                committedDate
              }
            }
          }
        }
      }
    }
  }
}
"""

PULL_REQUEST_METRICS_QUERY = """
query($cursor: String) {
  repository(owner: "django", name: "django") {
    pullRequests(first: 100, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        number
        title
        baseRefName
        additions
        deletions
        changedFiles
        mergedAt
        createdAt
        updatedAt
        author {
          login
        }
      }
    }
  }
}
"""

REVIEWS_QUERY = """
query($cursor: String) {
  repository(owner: "django", name: "django") {
    pullRequests(first: 100, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        number
        updatedAt
        author {
          login
        }
        reviews(first: 100) {
          pageInfo {
            hasNextPage
            endCursor
          }
          nodes {
            author {
              login
            }
            state
            submittedAt
          }
        }
      }
    }
  }
}
"""

REVIEWS_MORE_QUERY = """
query($number: Int!, $cursor: String) {
  repository(owner: "django", name: "django") {
    pullRequest(number: $number) {
      reviews(first: 100, after: $cursor) {
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          author {
            login
          }
          state
          submittedAt
        }
      }
    }
  }
}
"""

SPONSOR_ACCOUNT_QUERY = """
fragment SponsorAccount on Sponsorable {
  sponsorsListing {
    activeGoal {
      kind
      percentComplete
      targetValue
    }
  }
  active: sponsorshipsAsMaintainer(first: 100, activeOnly: true, includePrivate: true) {
    totalCount
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      privacyLevel
      sponsorEntity {
        __typename
      }
    }
  }
  all: sponsorshipsAsMaintainer(first: 0, activeOnly: false, includePrivate: true) {
    totalCount
  }
}

query($login: String!) {
  user(login: $login) {
    ...SponsorAccount
  }
  organization(login: $login) {
    ...SponsorAccount
  }
}
"""

SPONSOR_ACCOUNT_MORE_QUERY = """
fragment SponsorAccountPage on Sponsorable {
  active: sponsorshipsAsMaintainer(first: 100, after: $cursor, activeOnly: true, includePrivate: true) {
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      privacyLevel
      sponsorEntity {
        __typename
      }
    }
  }
}

query($login: String!, $cursor: String!) {
  user(login: $login) {
    ...SponsorAccountPage
  }
  organization(login: $login) {
    ...SponsorAccountPage
  }
}
"""

TRAC_TYPE_NAMES = {
    "bug": "Bug",
    "defect": "Bug",
    "défaut": "Bug",
    "bug / defect": "Bug",
    "new feature": "New feature",
    "enhancement": "New feature",
    "cleanup/optimization": "Cleanup/optimization",
    "task": "Cleanup/optimization",
    "uncategorized": "Uncategorized",
    "": "Uncategorized",
}

PLACEHOLDER_PEOPLE = {"", "nobody", "anonymous", "none", "(none)"}


class GraphQLRequestError(RuntimeError):
    pass


class CodeHistoryError(RuntimeError):
    pass


class FundingDataError(RuntimeError):
    pass


class OsvAdvisoryError(RuntimeError):
    pass


def send_http_request(
    url: str,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
) -> tuple[bytes, typing.Any]:
    request_headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    if headers:
        request_headers.update(headers)
    request = urllib.request.Request(url, data=data, headers=request_headers)  # noqa: S310
    with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
        raw = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return raw, response.headers


def parse_link_header(value: str | None) -> dict[str, str]:
    if not value:
        return {}
    return {
        relation: url
        for url, relation in re.findall(r'<([^>]+)>;\s*rel="([^"]+)"', value)
    }


def remove_page_parameter(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parts.query)
        if key != "page"
    ]
    return urllib.parse.urlunsplit(
        (
            parts.scheme,
            parts.netloc,
            parts.path,
            urllib.parse.urlencode(query),
            parts.fragment,
        )
    )


class GitHubClient:
    def __init__(self, token: str):
        self.token = token
        self.headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "gzip",
        }

    def request(
        self, url: str, payload: dict[str, typing.Any] | None = None
    ) -> tuple[typing.Any, typing.Any]:
        headers = dict(self.headers)
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")
        raw, response_headers = send_http_request(url, headers=headers, data=body)
        return json.loads(raw.decode("utf-8")), response_headers

    def graphql(
        self, query: str, variables: dict[str, typing.Any]
    ) -> dict[str, typing.Any]:
        for attempt in range(4):
            try:
                data, _ = self.request(
                    GITHUB_GRAPHQL, {"query": query, "variables": variables}
                )
                return data["data"]
            except urllib.error.HTTPError as exc:
                if exc.code not in {429, 502, 503, 504} or attempt == 3:
                    raise
                time.sleep(2**attempt)
        raise GraphQLRequestError


def log(message: str) -> None:
    sys.stderr.write(f"{message}\n")


class CacheLock:
    def __init__(self, directory: Path):
        self.directory = directory
        self.handle: typing.TextIO | None = None

    def __enter__(self) -> typing.Self:
        self.directory.mkdir(parents=True, exist_ok=True)
        self.handle = (self.directory / CACHE_LOCK_FILENAME).open("w", encoding="utf-8")
        fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX)
        return self

    def __exit__(self, *args: object) -> None:
        if self.handle is None:
            return
        fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        self.handle.close()
        self.handle = None


def get_cache_directory() -> Path:
    override = os.environ.get(CACHE_DIRECTORY_ENVIRONMENT_VARIABLE)
    if override:
        return Path(override).expanduser().resolve()
    xdg_cache_home = os.environ.get("XDG_CACHE_HOME")
    root = (
        Path(xdg_cache_home).expanduser() if xdg_cache_home else Path.home() / ".cache"
    )
    return (root / CACHE_DIRECTORY_NAME).resolve()


def format_timestamp(value: dt.datetime) -> str:
    return value.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_timestamp(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(dt.UTC)


def write_json_atomic(path: Path, payload: typing.Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def write_gzip_json(path: Path, payload: typing.Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with gzip.open(temporary_path, "wt", encoding="utf-8") as handle:
            json.dump(
                payload,
                handle,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
            )
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def read_gzip_json(path: Path) -> typing.Any | None:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return None
    except (EOFError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        log(f"  Ignoring invalid cache {path}: {exc}")
        return None


def get_cache_state(cache_directory: Path) -> dict[str, typing.Any]:
    path = cache_directory / CACHE_STATE_FILENAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError, UnicodeError, json.JSONDecodeError:
        return {"version": CACHE_SCHEMA_VERSION, "sources": {}}
    if (
        not isinstance(payload, dict)
        or payload.get("version") != CACHE_SCHEMA_VERSION
        or not isinstance(payload.get("sources"), dict)
    ):
        return {"version": CACHE_SCHEMA_VERSION, "sources": {}}
    return payload


def write_cache_state(
    cache_directory: Path, cache_state: dict[str, typing.Any]
) -> None:
    write_json_atomic(
        cache_directory / CACHE_STATE_FILENAME,
        {
            "version": CACHE_SCHEMA_VERSION,
            "sources": cache_state.get("sources", {}),
        },
    )


def requires_full_reconcile(
    source_state: dict[str, typing.Any] | None, now: dt.datetime
) -> bool:
    if not source_state:
        return True
    synchronized_at = parse_timestamp(source_state.get("synchronized_at"))
    full_synchronized_at = parse_timestamp(source_state.get("full_synchronized_at"))
    if synchronized_at is None or full_synchronized_at is None:
        return True
    return now - full_synchronized_at >= CACHE_FULL_RECONCILE_INTERVAL


def format_date(value: dt.date) -> str:
    return value.isoformat()


def format_month_key(value: dt.date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def create_month_keys(start: dt.date, end: dt.date) -> list[str]:
    keys: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year += 1
            month = 1
    return keys


def create_day_keys(end: dt.date, days: int = 365) -> list[str]:
    start = end - dt.timedelta(days=days - 1)
    return [(start + dt.timedelta(days=offset)).isoformat() for offset in range(days)]


def calculate_window_start(today: dt.date, days: int) -> dt.date:
    return today - dt.timedelta(days=days - 1)


def calculate_previous_window(today: dt.date, days: int) -> tuple[dt.date, dt.date]:
    return calculate_window_start(today, days * 2), calculate_window_start(
        today, days
    ) - dt.timedelta(days=1)


def is_bot(login: str | None) -> bool:
    if not login:
        return True
    normalized_login = login.strip().lower().replace(" ", "-")
    if normalized_login.endswith("[bot]"):
        return True
    return normalized_login in {
        "actions",
        "copilot",
        "copilot-pull-request-reviewer",
        "dependabot",
        "django-bot",
        "github-actions",
        "noreply",
        "renovate",
        "web-flow",
    }


def clean_contributor_email(email: str) -> str:
    normalized_email = email.strip().lower()
    local_part, separator, domain = normalized_email.partition("@")
    if separator and domain == "users.noreply.github.com":
        local_part = local_part.rsplit("+", 1)[-1]
        return f"{local_part}@{domain}"
    return normalized_email


BOT_IDENTITY_PATTERN = re.compile(r"(?:^|[^a-z])bot(?:[^a-z]|$)|\[bot\]")
CO_AUTHOR_TRAILER_PATTERN = re.compile(
    r"^Co-authored-by:\s*(?P<name>[^<\n]+?)\s*<(?P<email>[^>\n]+)>\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def is_bot_identity(name: str, email: str) -> bool:
    normalized_name = name.strip().lower()
    local_part = clean_contributor_email(email).partition("@")[0]
    return (
        is_bot(local_part)
        or (bool(normalized_name) and is_bot(normalized_name))
        or bool(BOT_IDENTITY_PATTERN.search(normalized_name))
        or bool(BOT_IDENTITY_PATTERN.search(local_part))
    )


def classify_ai(body: str | None, labels: Iterable[str] = ()) -> str:
    for label in labels:
        if AI_LABEL_PATTERN.match(label.strip()):
            return "used"
    text = body or ""
    if AI_USED_PATTERN.search(text):
        return "used"
    if AI_NOT_USED_PATTERN.search(text):
        return "not_used"
    return "undisclosed"


def clean_trac_type(value: str | None) -> str:
    raw = (value or "").strip()
    return TRAC_TYPE_NAMES.get(raw.lower(), raw or "Uncategorized")


def parse_trac_keywords(value: str | None) -> list[str]:
    return (value or "").replace(",", " ").split()


def count_trac_keywords(
    items: Iterable[dict[str, typing.Any]],
) -> list[dict[str, typing.Any]]:
    keyword_counts: collections.Counter[str] = collections.Counter()
    keyword_spellings: dict[str, collections.Counter[str]] = collections.defaultdict(
        collections.Counter
    )
    for item in items:
        for keyword in parse_trac_keywords(item.get("keywords", "")):
            normalized_keyword = keyword.casefold()
            keyword_counts[normalized_keyword] += 1
            keyword_spellings[normalized_keyword][keyword] += 1
    return [
        {
            "keyword": keyword_spellings[normalized_keyword].most_common(1)[0][0],
            "count": count,
        }
        for normalized_keyword, count in keyword_counts.most_common(12)
    ]


class TracKeyword:
    NOT_SECURITY = "not-security"

    @classmethod
    def parse(cls, value: str | None) -> list[str]:
        return parse_trac_keywords(value)

    @classmethod
    def count(
        cls, items: Iterable[dict[str, typing.Any]]
    ) -> list[dict[str, typing.Any]]:
        return count_trac_keywords(items)

    @classmethod
    def is_used_by(cls, item: dict[str, typing.Any], keyword: str) -> bool:
        normalized_keyword = keyword.strip().casefold()
        return any(
            parsed_keyword.casefold() == normalized_keyword
            for parsed_keyword in parse_trac_keywords(item.get("keywords", ""))
        )


def clean_person(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if cleaned.lower() in PLACEHOLDER_PEOPLE:
        return None
    return cleaned


def parse_trac_datetime(value: str) -> dt.datetime:
    return dt.datetime.strptime(value.strip(), "%b %d, %Y, %I:%M:%S %p")


def parse_trac_date(value: str) -> dt.date:
    return parse_trac_datetime(value).date()


def parse_bool_flag(value: typing.Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip() == "1"


def parse_github_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    return dt.date.fromisoformat(value[:10])


def parse_github_timestamp(value: str | None) -> dt.datetime | None:
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.UTC)
    return parsed.astimezone(dt.UTC)


def create_github_item(
    repository: str, item: dict[str, typing.Any]
) -> dict[str, typing.Any]:
    is_pull_request = "pull_request" in item
    labels = [label["name"] for label in item["labels"]]
    return {
        "repository": repository,
        "number": item["number"],
        "is_pull_request": is_pull_request,
        "state": item["state"],
        "state_reason": item["state_reason"],
        "created": parse_github_date(item["created_at"]),
        "closed": parse_github_date(item["closed_at"]),
        "updated": parse_github_date(item["updated_at"]),
        "merged": parse_github_date(item["pull_request"]["merged_at"])
        if is_pull_request
        else None,
        "author": item["user"]["login"],
        "closed_by": item["closed_by"]["login"] if item["closed_by"] else None,
        "labels": labels,
        "ai": classify_ai(item["body"], labels) if is_pull_request else None,
        "title": item["title"],
        "comments": item["comments"],
    }


def serialize_github_item(item: dict[str, typing.Any]) -> dict[str, typing.Any]:
    serialized = dict(item)
    for key in ("created", "closed", "updated", "merged"):
        value = item.get(key)
        serialized[key] = format_date(value) if value else None
    return serialized


def deserialize_github_item(item: dict[str, typing.Any]) -> dict[str, typing.Any]:
    deserialized = dict(item)
    for key in ("created", "closed", "updated", "merged"):
        value = item.get(key)
        deserialized[key] = dt.date.fromisoformat(value) if value else None
    return deserialized


def create_github_items_cache_payload(
    repositories: set[str],
    items: dict[tuple[str, int], dict[str, typing.Any]],
) -> dict[str, typing.Any]:
    ordered_items = [
        serialize_github_item(item)
        for _, item in sorted(items.items(), key=lambda entry: entry[0])
    ]
    return {
        "version": CACHE_SCHEMA_VERSION,
        "repositories": sorted(repositories),
        "items": ordered_items,
    }


def get_github_items_cache(
    cache_directory: Path,
) -> tuple[set[str], dict[tuple[str, int], dict[str, typing.Any]]] | None:
    payload = read_gzip_json(cache_directory / GITHUB_ITEMS_CACHE_FILENAME)
    if (
        not isinstance(payload, dict)
        or payload.get("version") != CACHE_SCHEMA_VERSION
        or not isinstance(payload.get("repositories"), list)
        or not isinstance(payload.get("items"), list)
    ):
        return None
    try:
        items = {}
        for raw_item in payload["items"]:
            item = deserialize_github_item(raw_item)
            items[(item["repository"], item["number"])] = item
        repositories = {str(name) for name in payload["repositories"]}
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        log(f"  Ignoring invalid GitHub item cache: {exc}")
        return None
    return repositories, items


def create_github_events(
    items: Iterable[dict[str, typing.Any]],
) -> list[tuple[dt.date, str]]:
    events: list[tuple[dt.date, str]] = []
    for item in items:
        author = item.get("author")
        if author and not is_bot(author):
            events.append((item["created"], author))
        closed = item.get("closed")
        closer = item.get("closed_by")
        if closed and closer and not is_bot(closer):
            events.append((closed, closer))
    return events


def calculate_active_counts(
    events: Iterable[tuple[dt.date, str]], today: dt.date
) -> dict[str, int]:
    event_list = list(events)
    result: dict[str, int] = {}
    for label, days in (("30d", 30), ("90d", 90), ("365d", 365)):
        cutoff = calculate_window_start(today, days)
        result[label] = len(
            {login for day, login in event_list if cutoff <= day <= today}
        )
    previous_start, previous_end = calculate_previous_window(today, 90)
    result["previous_90d"] = len(
        {login for day, login in event_list if previous_start <= day <= previous_end}
    )
    result["all"] = len({login for _, login in event_list})
    return result


def count_in_last_days(
    items: Iterable[dict[str, typing.Any]], key: str, today: dt.date, days: int
) -> int:
    return count_in_date_range(items, key, calculate_window_start(today, days), today)


def count_in_date_range(
    items: Iterable[dict[str, typing.Any]],
    key: str,
    start: dt.date,
    end: dt.date,
) -> int:
    total = 0
    for item in items:
        value = item.get(key)
        if value and start <= value <= end:
            total += 1
    return total


def count_pull_request_submitters(
    items: Iterable[dict[str, typing.Any]], start: dt.date, end: dt.date
) -> int:
    return len(
        {
            item["author"]
            for item in items
            if item["is_pull_request"]
            and item["author"]
            and not is_bot(item["author"])
            and start <= item["created"] <= end
        }
    )


def is_resolved(item: dict[str, typing.Any]) -> bool:
    if item["is_pull_request"]:
        return item["merged"] is not None
    return item["state_reason"] == "completed"


def aggregate_github_items(  # noqa: C901
    items: list[dict[str, typing.Any]], today: dt.date
) -> dict[str, typing.Any]:
    earliest = min(item["created"] for item in items)
    months = create_month_keys(earliest, today)
    month_index = {key: index for index, key in enumerate(months)}
    size = len(months)

    opened = [0] * size
    closed = [0] * size
    merged = [0] * size
    resolved = [0] * size
    closed_other = [0] * size
    closed_without_merge = [0] * size
    opened_issues = [0] * size
    opened_pull_requests = [0] * size
    closed_issues = [0] * size
    closed_pull_requests = [0] * size
    contributor_sets = [set() for _ in range(size)]
    pull_request_submitter_sets = [set() for _ in range(size)]

    days = create_day_keys(today, 365)
    day_index = {key: index for index, key in enumerate(days)}
    daily_opened = [0] * len(days)
    daily_closed = [0] * len(days)
    daily_resolved = [0] * len(days)
    daily_closed_other = [0] * len(days)
    daily_closed_without_merge = [0] * len(days)
    daily_opened_issues = [0] * len(days)
    daily_opened_pull_requests = [0] * len(days)
    daily_closed_issues = [0] * len(days)
    daily_closed_pull_requests = [0] * len(days)

    events: list[tuple[dt.date, str]] = []
    for item in items:
        created = item["created"]
        created_key = format_month_key(created)
        if created_key in month_index:
            index = month_index[created_key]
            opened[index] += 1
            if item["is_pull_request"]:
                opened_pull_requests[index] += 1
            else:
                opened_issues[index] += 1
        created_day = created.isoformat()
        if created_day in day_index:
            index = day_index[created_day]
            daily_opened[index] += 1
            if item["is_pull_request"]:
                daily_opened_pull_requests[index] += 1
            else:
                daily_opened_issues[index] += 1

        author = item.get("author")
        if author and not is_bot(author):
            if created_key in month_index:
                contributor_sets[month_index[created_key]].add(author)
                if item["is_pull_request"]:
                    pull_request_submitter_sets[month_index[created_key]].add(author)
            events.append((created, author))

        closed_date = item.get("closed")
        if closed_date:
            closed_key = format_month_key(closed_date)
            resolved_item = is_resolved(item)
            closed_without_merge_request = (
                item["is_pull_request"] and not item["merged"]
            )
            if closed_key in month_index:
                index = month_index[closed_key]
                closed[index] += 1
                if resolved_item:
                    resolved[index] += 1
                else:
                    closed_other[index] += 1
                if closed_without_merge_request:
                    closed_without_merge[index] += 1
                if item["is_pull_request"]:
                    closed_pull_requests[index] += 1
                else:
                    closed_issues[index] += 1
            closed_day = closed_date.isoformat()
            if closed_day in day_index:
                index = day_index[closed_day]
                daily_closed[index] += 1
                if resolved_item:
                    daily_resolved[index] += 1
                else:
                    daily_closed_other[index] += 1
                if closed_without_merge_request:
                    daily_closed_without_merge[index] += 1
                if item["is_pull_request"]:
                    daily_closed_pull_requests[index] += 1
                else:
                    daily_closed_issues[index] += 1
            closer = item.get("closed_by")
            if closer and not is_bot(closer):
                if closed_key in month_index:
                    contributor_sets[month_index[closed_key]].add(closer)
                events.append((closed_date, closer))

        merged_date = item.get("merged")
        if merged_date:
            merged_key = format_month_key(merged_date)
            if merged_key in month_index:
                merged[month_index[merged_key]] += 1

    open_total: list[int] = []
    running = 0
    for index in range(size):
        running += opened[index] - closed[index]
        open_total.append(running)

    open_items = [item for item in items if item.get("state") == "open"]
    closed_items = [item for item in items if item.get("state") == "closed"]
    pull_requests = [item for item in items if item["is_pull_request"]]
    issues = [item for item in items if not item["is_pull_request"]]

    def calculate_egress_counts(days: int) -> dict[str, int]:
        cutoff = calculate_window_start(today, days)
        window = [
            item
            for item in items
            if item.get("closed") and cutoff <= item["closed"] <= today
        ]
        return {
            "resolved": sum(1 for item in window if is_resolved(item)),
            "closed_other": sum(1 for item in window if not is_resolved(item)),
            "closed_without_merge": sum(
                1 for item in window if item["is_pull_request"] and not item["merged"]
            ),
        }

    egress_30 = calculate_egress_counts(30)
    egress_90 = calculate_egress_counts(90)
    summary = {
        "total": len(items),
        "issues": len(issues),
        "pull_requests": len(pull_requests),
        "open": len(open_items),
        "closed": len(closed_items),
        "open_issues": sum(1 for item in open_items if not item["is_pull_request"]),
        "open_pull_requests": sum(1 for item in open_items if item["is_pull_request"]),
        "opened_30d": count_in_last_days(items, "created", today, 30),
        "closed_30d": count_in_last_days(items, "closed", today, 30),
        "resolved_30d": egress_30["resolved"],
        "closed_other_30d": egress_30["closed_other"],
        "closed_without_merge_30d": egress_30["closed_without_merge"],
        "merged_30d": count_in_last_days(items, "merged", today, 30),
        "opened_90d": count_in_last_days(items, "created", today, 90),
        "closed_90d": count_in_last_days(items, "closed", today, 90),
        "resolved_90d": egress_90["resolved"],
        "closed_other_90d": egress_90["closed_other"],
        "closed_without_merge_90d": egress_90["closed_without_merge"],
        "merged_90d": count_in_last_days(items, "merged", today, 90),
        "active_contributors": calculate_active_counts(events, today),
        "pull_request_submitters_90d": count_pull_request_submitters(
            items, calculate_window_start(today, 90), today
        ),
        "pull_request_submitters_previous_90d": count_pull_request_submitters(
            items, *calculate_previous_window(today, 90)
        ),
    }

    return {
        "summary": summary,
        "monthly": {
            "dates": months,
            "opened": opened,
            "closed": closed,
            "merged": merged,
            "resolved": resolved,
            "closed_other": closed_other,
            "closed_without_merge": closed_without_merge,
            "opened_issues": opened_issues,
            "opened_pull_requests": opened_pull_requests,
            "closed_issues": closed_issues,
            "closed_pull_requests": closed_pull_requests,
            "open_total": open_total,
            "contributors": [len(group) for group in contributor_sets],
            "pull_request_submitters": [
                len(group) for group in pull_request_submitter_sets
            ],
        },
        "daily": {
            "dates": days,
            "opened": daily_opened,
            "closed": daily_closed,
            "resolved": daily_resolved,
            "closed_other": daily_closed_other,
            "closed_without_merge": daily_closed_without_merge,
            "opened_issues": daily_opened_issues,
            "opened_pull_requests": daily_opened_pull_requests,
            "closed_issues": daily_closed_issues,
            "closed_pull_requests": daily_closed_pull_requests,
        },
    }


def create_ai_stats(
    items: list[dict[str, typing.Any]], today: dt.date
) -> dict[str, typing.Any]:
    pull_requests = [item for item in items if item["is_pull_request"]]
    by_month: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"used": 0, "not_used": 0, "undisclosed": 0, "opened": 0}
    )
    for item in pull_requests:
        bucket = by_month[format_month_key(item["created"])]
        bucket["opened"] += 1
        bucket[item["ai"]] += 1

    dates = create_month_keys(dt.date(2026, 1, 1), today)

    used: list[int] = []
    not_used: list[int] = []
    undisclosed: list[int] = []
    for key in dates:
        bucket = by_month[key]
        used.append(bucket["used"])
        not_used.append(bucket["not_used"])
        undisclosed.append(bucket["opened"] - bucket["used"] - bucket["not_used"])

    def summarize(subset: list[dict[str, typing.Any]]) -> dict[str, typing.Any]:
        counts = collections.Counter(item["ai"] for item in subset)
        disclosed = counts["used"] + counts["not_used"]
        return {
            "used": counts["used"],
            "not_used": counts["not_used"],
            "undisclosed": counts["undisclosed"],
            "disclosed": disclosed,
            "used_share": round(counts["used"] / disclosed, 4),
        }

    cutoff = calculate_window_start(today, 90)
    recent = [item for item in pull_requests if cutoff <= item["created"] <= today]
    previous_start, previous_end = calculate_previous_window(today, 90)
    previous = [
        item
        for item in pull_requests
        if previous_start <= item["created"] <= previous_end
    ]
    return {
        "summary": summarize(pull_requests),
        "recent_90d": summarize(recent),
        "previous_90d": summarize(previous),
        "monthly": {
            "dates": dates,
            "used": used,
            "not_used": not_used,
            "undisclosed": undisclosed,
        },
    }


def fetch_organization_repositories(
    client: GitHubClient,
) -> list[dict[str, typing.Any]]:
    url = f"{GITHUB_API}/orgs/{DJANGO_ORGANIZATION}/repos?per_page=100&type=public"
    repositories: list[dict[str, typing.Any]] = []
    while url:
        data, headers = client.request(url)
        repositories.extend(data)
        next_url = parse_link_header(headers.get("Link")).get("next")
        url = remove_page_parameter(next_url) if next_url else ""
    return sorted(repositories, key=lambda repository: repository["full_name"])


def fetch_repository_items(
    client: GitHubClient, full_name: str, since: str | None = None
) -> list[dict[str, typing.Any]]:
    parameters = {"state": "all", "per_page": "100"}
    if since is None:
        parameters.update({"sort": "created", "direction": "asc"})
    else:
        parameters.update({"since": since, "sort": "updated", "direction": "asc"})
    url = f"{GITHUB_API}/repos/{full_name}/issues?{urllib.parse.urlencode(parameters)}"
    items: list[dict[str, typing.Any]] = []
    pages = 0
    while url:
        data, headers = client.request(url)
        pages += 1
        items.extend(create_github_item(full_name, item) for item in data)
        if pages % 50 == 0:
            log(f"    {full_name}: {len(items)} items")
        next_url = parse_link_header(headers.get("Link")).get("next")
        url = remove_page_parameter(next_url) if next_url else ""
    return items


def synchronize_github_items(
    client: GitHubClient,
    repositories: list[dict[str, typing.Any]],
    cache_directory: Path,
    source_state: dict[str, typing.Any] | None,
    now: dt.datetime,
) -> tuple[
    dict[str, list[dict[str, typing.Any]]],
    dict[str, str],
    dict[str, typing.Any],
]:
    repository_names = {repository["full_name"] for repository in repositories}
    cached = (
        None
        if requires_full_reconcile(source_state, now)
        else get_github_items_cache(cache_directory)
    )
    synchronized_at = (
        parse_timestamp(source_state.get("synchronized_at")) if source_state else None
    )
    full_synchronized_at = (
        parse_timestamp(source_state.get("full_synchronized_at"))
        if source_state
        else None
    )
    items: dict[tuple[str, int], dict[str, typing.Any]]
    if cached is None or synchronized_at is None or full_synchronized_at is None:
        log(
            f"Fetching full issues and pull requests for {len(repository_names)} repos..."
        )
        items = {}
        requests = [(name, None) for name in sorted(repository_names)]
        full_synchronized_at = now
    else:
        cached_repositories, items = cached
        items = {key: item for key, item in items.items() if key[0] in repository_names}
        since = format_timestamp(synchronized_at - GITHUB_CHANGE_OVERLAP)
        new_repositories = repository_names - cached_repositories
        requests = [
            (name, since) for name in sorted(repository_names & cached_repositories)
        ]
        requests.extend((name, None) for name in sorted(new_repositories))
        if new_repositories:
            log(f"  Fetching full items for {len(new_repositories)} new repositories")
        log(f"Fetching changed issues and pull requests since {since}...")

    fetched_by_repository: dict[str, list[dict[str, typing.Any]]] = {}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(fetch_repository_items, client, name, since): name
            for name, since in requests
        }
        for future in as_completed(futures):
            full_name = futures[future]
            fetched = future.result()
            fetched_by_repository[full_name] = fetched
            log(f"  {full_name}: {len(fetched)} items")

    for full_name, fetched in fetched_by_repository.items():
        for item in fetched:
            items[(full_name, item["number"])] = item

    items_by_repository = {name: [] for name in sorted(repository_names)}
    for (full_name, _), item in sorted(items.items()):
        items_by_repository[full_name].append(item)
    next_source_state = {
        "synchronized_at": format_timestamp(now),
        "full_synchronized_at": format_timestamp(full_synchronized_at),
    }
    cache_payload = create_github_items_cache_payload(repository_names, items)
    return items_by_repository, next_source_state, cache_payload


def extract_tag_date(node: dict[str, typing.Any]) -> dt.date:
    target = node["target"]
    committed = (
        target["committedDate"]
        if target["__typename"] == "Commit"
        else target["target"]["committedDate"]
    )
    return parse_github_date(committed)


def fetch_django_releases(client: GitHubClient) -> list[dict[str, typing.Any]]:
    releases: dict[str, dict[str, typing.Any]] = {}
    cursor: str | None = None
    while True:
        data = client.graphql(
            TAG_QUERY, {"owner": "django", "repo": "django", "cursor": cursor}
        )
        refs = data["repository"]["refs"]
        for node in refs["nodes"]:
            name = node["name"].strip()
            match = VERSION_PATTERN.match(name)
            if not match:
                continue
            released = extract_tag_date(node)
            major = int(match.group(1))
            minor = int(match.group(2))
            patch = int(match.group(3)) if match.group(3) is not None else None
            suffix = match.group(4)
            if suffix:
                release_type = "prerelease"
            elif patch is None:
                release_type = "feature"
            else:
                release_type = "patch"
            releases[name] = {
                "date": format_date(released),
                "version": name,
                "type": release_type,
                "major": major,
                "minor": minor,
                "patch": patch,
                "prerelease": bool(suffix),
                "url": RELEASE_URL.format(version=name),
            }
        if not refs["pageInfo"]["hasNextPage"]:
            break
        cursor = refs["pageInfo"]["endCursor"]
    return sorted(releases.values(), key=lambda item: (item["date"], item["version"]))


def fetch_pull_request_metrics(
    client: GitHubClient, cutoff: dt.date
) -> dict[int, dict[str, typing.Any]]:
    metrics: dict[int, dict[str, typing.Any]] = {}
    cursor: str | None = None
    pages = 0
    while True:
        data = client.graphql(PULL_REQUEST_METRICS_QUERY, {"cursor": cursor})
        connection = data["repository"]["pullRequests"]
        pages += 1
        oldest_updated: dt.date | None = None
        for node in connection["nodes"]:
            updated = parse_github_date(node["updatedAt"])
            if updated is not None and (
                oldest_updated is None or updated < oldest_updated
            ):
                oldest_updated = updated
            if not node["mergedAt"]:
                continue
            merged = parse_github_date(node["mergedAt"])
            if merged is None or merged < cutoff:
                continue
            metrics[node["number"]] = {
                "pull_request_number": node["number"],
                "title": node["title"],
                "base_branch": node.get("baseRefName") or MAIN_BRANCH_LABEL,
                "additions": node["additions"],
                "deletions": node["deletions"],
                "changed_files": node["changedFiles"],
                "merged": merged,
                "created": parse_github_date(node["createdAt"]),
                "author": node["author"]["login"] if node["author"] else None,
            }
        if pages % 50 == 0:
            log(f"    django/django PR metrics: {pages} pages")
        if not connection["pageInfo"]["hasNextPage"] or (
            oldest_updated and oldest_updated < cutoff
        ):
            break
        cursor = connection["pageInfo"]["endCursor"]
    return metrics


def fetch_django_organization_members(client: GitHubClient) -> set[str]:
    url = f"{GITHUB_API}/orgs/{DJANGO_ORGANIZATION}/public_members?per_page=100"
    members: set[str] = set()
    while url:
        data, headers = client.request(url)
        members.update(user["login"].lower() for user in data)
        url = parse_link_header(headers.get("Link")).get("next", "")
    return members


def create_github_reviews_cache_payload(
    reviews_by_pull_request: dict[int, list[dict[str, typing.Any]]],
) -> dict[str, typing.Any]:
    return {
        "version": CACHE_SCHEMA_VERSION,
        "pull_requests": {
            str(number): [
                [format_date(review["date"]), review["reviewer"]]
                for review in sorted(
                    reviews,
                    key=lambda review: (review["date"], review["reviewer"]),
                )
            ]
            for number, reviews in sorted(reviews_by_pull_request.items())
        },
    }


def get_github_reviews_cache(
    cache_directory: Path,
) -> dict[int, list[dict[str, typing.Any]]] | None:
    payload = read_gzip_json(cache_directory / GITHUB_REVIEWS_CACHE_FILENAME)
    if (
        not isinstance(payload, dict)
        or payload.get("version") != CACHE_SCHEMA_VERSION
        or not isinstance(payload.get("pull_requests"), dict)
    ):
        return None
    try:
        reviews_by_pull_request: dict[int, list[dict[str, typing.Any]]] = {}
        for raw_number, raw_reviews in payload["pull_requests"].items():
            reviews = [
                {"date": dt.date.fromisoformat(raw_date), "reviewer": str(reviewer)}
                for raw_date, reviewer in raw_reviews
            ]
            reviews_by_pull_request[int(raw_number)] = reviews
    except (TypeError, ValueError) as exc:
        log(f"  Ignoring invalid GitHub review cache: {exc}")
        return None
    return reviews_by_pull_request


def collect_pull_request_reviews(
    client: GitHubClient,
    node: dict[str, typing.Any],
    cutoff: dt.date,
    today: dt.date,
) -> list[dict[str, typing.Any]]:
    author_login = node["author"]["login"] if node["author"] else ""
    review_connection = node["reviews"]
    review_nodes = list(review_connection["nodes"])
    while review_connection["pageInfo"]["hasNextPage"]:
        more = client.graphql(
            REVIEWS_MORE_QUERY,
            {
                "number": node["number"],
                "cursor": review_connection["pageInfo"]["endCursor"],
            },
        )
        review_connection = more["repository"]["pullRequest"]["reviews"]
        review_nodes.extend(review_connection["nodes"])
    reviews: list[dict[str, typing.Any]] = []
    for review in review_nodes:
        if review["state"] == "PENDING" or not review["submittedAt"]:
            continue
        reviewer = review["author"]["login"] if review["author"] else None
        if not reviewer or is_bot(reviewer):
            continue
        if reviewer.lower() == author_login.lower():
            continue
        reviewed = parse_github_date(review["submittedAt"])
        if reviewed < cutoff or reviewed > today:
            continue
        reviews.append({"date": reviewed, "reviewer": reviewer})
    return reviews


def fetch_django_reviews(
    client: GitHubClient,
    cutoff: dt.date,
    today: dt.date,
    since: dt.datetime | None = None,
) -> dict[int, list[dict[str, typing.Any]]]:
    reviews_by_pull_request: dict[int, list[dict[str, typing.Any]]] = {}
    cursor: str | None = None
    pages = 0
    reached_limit = False
    while True:
        data = client.graphql(REVIEWS_QUERY, {"cursor": cursor})
        connection = data["repository"]["pullRequests"]
        pages += 1
        for node in connection["nodes"]:
            updated_at = parse_github_timestamp(node["updatedAt"])
            if since is not None:
                if updated_at is None or updated_at < since:
                    reached_limit = True
                    break
            elif updated_at is None or updated_at.date() < cutoff:
                reached_limit = True
                break
            reviews = collect_pull_request_reviews(client, node, cutoff, today)
            if reviews or since is not None:
                reviews_by_pull_request[node["number"]] = reviews
        if pages % 10 == 0:
            log(
                "    django/django reviews: "
                f"{pages} pages, {len(reviews_by_pull_request)} pull requests"
            )
        if reached_limit or not connection["pageInfo"]["hasNextPage"]:
            break
        cursor = connection["pageInfo"]["endCursor"]
    return reviews_by_pull_request


def create_reviews_data(  # noqa: C901
    reviews_by_pull_request: dict[int, list[dict[str, typing.Any]]],
    org_members: set[str],
    cutoff: dt.date,
    today: dt.date,
) -> dict[str, typing.Any]:
    reviews = [
        review
        for pull_request_reviews in reviews_by_pull_request.values()
        for review in pull_request_reviews
        if cutoff <= review["date"] <= today
    ]
    months = create_month_keys(cutoff, today)
    month_index = {key: index for index, key in enumerate(months)}
    groups = {
        "fellows": [0] * len(months),
        "org_members": [0] * len(months),
        "non_members": [0] * len(months),
    }
    reviewer_sets = [set() for _ in months]
    recent_90_cutoff = calculate_window_start(today, 90)
    previous_start, previous_end = calculate_previous_window(today, 90)
    groups_90d = dict.fromkeys(groups, 0)
    groups_previous_90d = dict.fromkeys(groups, 0)
    for review in reviews:
        index = month_index.get(format_month_key(review["date"]))
        if index is None:
            continue
        login = review["reviewer"].lower()
        if DjangoFellowship.is_paid_fellow(login, review["date"]):
            group = "fellows"
        elif login in org_members:
            group = "org_members"
        else:
            group = "non_members"
        groups[group][index] += 1
        reviewer_sets[index].add(login)
        if review["date"] >= recent_90_cutoff:
            groups_90d[group] += 1
        if previous_start <= review["date"] <= previous_end:
            groups_previous_90d[group] += 1
    pull_requests_reviewed_by_fellows_by_month = [set() for _ in months]
    pull_requests_with_reviews_by_month = [set() for _ in months]
    pull_requests_reviewed_by_fellows_90d: set[int] = set()
    pull_requests_reviewed_by_fellows_previous_90d: set[int] = set()
    pull_requests_with_reviews_90d: set[int] = set()
    pull_requests_with_reviews_previous_90d: set[int] = set()
    for number, pull_request_reviews in reviews_by_pull_request.items():
        for review in pull_request_reviews:
            review_date = review["date"]
            if not cutoff <= review_date <= today:
                continue
            index = month_index.get(format_month_key(review_date))
            if index is None:
                continue
            pull_requests_with_reviews_by_month[index].add(number)
            if review_date >= recent_90_cutoff:
                pull_requests_with_reviews_90d.add(number)
            if previous_start <= review_date <= previous_end:
                pull_requests_with_reviews_previous_90d.add(number)
            login = review["reviewer"].lower()
            if DjangoFellowship.is_paid_fellow(login, review_date):
                pull_requests_reviewed_by_fellows_by_month[index].add(number)
                if review_date >= recent_90_cutoff:
                    pull_requests_reviewed_by_fellows_90d.add(number)
                if previous_start <= review_date <= previous_end:
                    pull_requests_reviewed_by_fellows_previous_90d.add(number)
    recent_cutoff = calculate_window_start(today, 365)
    recent = [review for review in reviews if review["date"] >= recent_cutoff]
    recent_90 = [review for review in reviews if review["date"] >= recent_90_cutoff]
    previous_90 = [
        review for review in reviews if previous_start <= review["date"] <= previous_end
    ]
    return {
        "summary": {
            "total": len(reviews),
            "last_365d": len(recent),
            "last_90d": len(recent_90),
            "reviewers_90d": len({review["reviewer"] for review in recent_90}),
            "reviewers_previous_90d": len(
                {review["reviewer"] for review in previous_90}
            ),
            "by_group": {name: sum(values) for name, values in groups.items()},
            "by_group_90d": groups_90d,
            "by_group_previous_90d": groups_previous_90d,
            "pull_requests_with_reviews_90d": len(pull_requests_with_reviews_90d),
            "pull_requests_with_reviews_previous_90d": len(
                pull_requests_with_reviews_previous_90d
            ),
            "pull_requests_reviewed_by_fellows_90d": len(
                pull_requests_reviewed_by_fellows_90d
            ),
            "pull_requests_reviewed_by_fellows_previous_90d": len(
                pull_requests_reviewed_by_fellows_previous_90d
            ),
        },
        "monthly": {
            "dates": months,
            "fellows": groups["fellows"],
            "org_members": groups["org_members"],
            "non_members": groups["non_members"],
            "reviewers": [len(group) for group in reviewer_sets],
            "pull_requests_with_reviews": [
                len(group) for group in pull_requests_with_reviews_by_month
            ],
            "pull_requests_reviewed_by_fellows": [
                len(group) for group in pull_requests_reviewed_by_fellows_by_month
            ],
        },
    }


def create_fellowship_data(  # noqa: C901
    open_trac_rows: list[dict[str, str]],
    closed_trac_rows: list[dict[str, str]],
    reviews: dict[str, typing.Any],
    security: dict[str, typing.Any],
    cutoff: dt.date,
    today: dt.date,
) -> dict[str, typing.Any]:
    months = list(reviews["monthly"]["dates"])
    month_index = {key: index for index, key in enumerate(months)}
    size = len(months)
    fellow_logins = sorted(
        DjangoFellowship.TERMS,
        key=lambda login: (DjangoFellowship.TERMS[login][0][0], login),
    )
    last_90d_start = calculate_window_start(today, 90)
    previous_90_start, previous_90_end = calculate_previous_window(today, 90)
    closed_tickets = [parse_trac_ticket(row) for row in closed_trac_rows]
    open_tickets = [parse_trac_ticket(row) for row in open_trac_rows]
    triaged_ticket_created_dates = [ticket["created"] for ticket in closed_tickets]
    updated_trac_ticket_dates = [ticket["modified"] for ticket in closed_tickets]
    for ticket in open_tickets:
        stage = (ticket.get("stage") or "").strip().casefold()
        if stage and stage != "unreviewed":
            triaged_ticket_created_dates.append(ticket["created"])
            updated_trac_ticket_dates.append(ticket["modified"])

    def create_monthly_counts(dates: list[dt.date]) -> tuple[list[int], int, int]:
        monthly = [0] * size
        last_90d = 0
        previous_90d = 0
        for value in dates:
            if not cutoff <= value <= today:
                continue
            index = month_index.get(format_month_key(value))
            if index is None:
                continue
            monthly[index] += 1
            if value >= last_90d_start:
                last_90d += 1
            if previous_90_start <= value <= previous_90_end:
                previous_90d += 1
        return monthly, last_90d, previous_90d

    (
        trac_tickets_triaged,
        trac_tickets_triaged_last_90d,
        trac_tickets_triaged_previous_90d,
    ) = create_monthly_counts(triaged_ticket_created_dates)
    (
        trac_tickets_updated,
        trac_tickets_updated_last_90d,
        trac_tickets_updated_previous_90d,
    ) = create_monthly_counts(updated_trac_ticket_dates)

    def align_monthly_values(source: dict[str, typing.Any], key: str) -> list[int]:
        values_by_month = dict(zip(source["dates"], source[key], strict=True))
        return [values_by_month.get(month, 0) for month in months]

    cve_advisories = align_monthly_values(security["cves"]["monthly"], "published")
    not_security_tickets = align_monthly_values(
        security["trac_not_security"]["monthly"], "opened"
    )
    security_work = [
        cve_advisory + not_security_ticket
        for cve_advisory, not_security_ticket in zip(
            cve_advisories, not_security_tickets, strict=True
        )
    ]
    cve_summary = security["cves"]["summary"]
    not_security_summary = security["trac_not_security"]["summary"]
    cve_advisories_last_90d = cve_summary["published_90d"]
    cve_advisories_previous_90d = cve_summary["published_previous_90d"]
    not_security_tickets_last_90d = not_security_summary["opened_90d"]
    not_security_tickets_previous_90d = not_security_summary["opened_previous_90d"]
    security_work_last_90d = cve_advisories_last_90d + not_security_tickets_last_90d
    security_work_previous_90d = (
        cve_advisories_previous_90d + not_security_tickets_previous_90d
    )
    current_fellow_logins = {
        login
        for login in fellow_logins
        if DjangoFellowship.is_paid_fellow(login, today)
    }
    terms = [
        {
            "login": login,
            "name": DjangoFellowship.NAMES.get(login, login),
            "is_current": login in current_fellow_logins,
            "terms": [
                {
                    "started_at": format_date(started_at),
                    "ended_at": None
                    if ended_at == dt.date.max
                    else format_date(ended_at),
                }
                for started_at, ended_at in DjangoFellowship.TERMS[login]
            ],
        }
        for login in fellow_logins
    ]

    def calculate_share(part: int, total: int) -> float:
        return round(part / total, 4) if total else 0.0

    reviews_summary = reviews["summary"]
    pull_requests_reviewed = list(
        reviews["monthly"]["pull_requests_reviewed_by_fellows"]
    )
    review_submissions = list(reviews["monthly"]["fellows"])
    review_submissions_last_90d = reviews_summary["by_group_90d"]["fellows"]
    review_submissions_previous_90d = reviews_summary["by_group_previous_90d"][
        "fellows"
    ]
    pull_requests_reviewed_last_90d = reviews_summary[
        "pull_requests_reviewed_by_fellows_90d"
    ]
    pull_requests_reviewed_previous_90d = reviews_summary[
        "pull_requests_reviewed_by_fellows_previous_90d"
    ]
    pull_requests_with_reviews_last_90d = reviews_summary[
        "pull_requests_with_reviews_90d"
    ]
    total_pull_requests_reviewed = sum(pull_requests_reviewed)
    total_review_submissions = sum(review_submissions)
    total_trac_tickets_triaged = sum(trac_tickets_triaged)
    total_trac_tickets_updated = sum(trac_tickets_updated)
    total_cve_advisories = sum(cve_advisories)
    total_not_security_tickets = sum(not_security_tickets)
    total_security_work = total_cve_advisories + total_not_security_tickets
    return {
        "terms": terms,
        "summary": {
            "current_fellows": len(current_fellow_logins),
            "former_fellows": len(fellow_logins) - len(current_fellow_logins),
            "last_90d": {
                "work_items": pull_requests_reviewed_last_90d
                + trac_tickets_triaged_last_90d
                + security_work_last_90d,
                "work_items_previous_90d": pull_requests_reviewed_previous_90d
                + trac_tickets_triaged_previous_90d
                + security_work_previous_90d,
                "pull_requests_reviewed": pull_requests_reviewed_last_90d,
                "pull_requests_reviewed_share": calculate_share(
                    pull_requests_reviewed_last_90d,
                    pull_requests_with_reviews_last_90d,
                ),
                "pull_requests_reviewed_previous_90d": (
                    pull_requests_reviewed_previous_90d
                ),
                "review_submissions": review_submissions_last_90d,
                "review_submissions_previous_90d": review_submissions_previous_90d,
                "trac_tickets_triaged": trac_tickets_triaged_last_90d,
                "trac_tickets_triaged_previous_90d": trac_tickets_triaged_previous_90d,
                "trac_tickets_updated": trac_tickets_updated_last_90d,
                "trac_tickets_updated_previous_90d": trac_tickets_updated_previous_90d,
                "cve_advisories": cve_advisories_last_90d,
                "cve_advisories_previous_90d": cve_advisories_previous_90d,
                "not_security_tickets": not_security_tickets_last_90d,
                "not_security_tickets_previous_90d": not_security_tickets_previous_90d,
                "security_work": security_work_last_90d,
                "security_work_previous_90d": security_work_previous_90d,
            },
            "totals": {
                "pull_requests_reviewed": total_pull_requests_reviewed,
                "review_submissions": total_review_submissions,
                "trac_tickets_triaged": total_trac_tickets_triaged,
                "trac_tickets_updated": total_trac_tickets_updated,
                "cve_advisories": total_cve_advisories,
                "not_security_tickets": total_not_security_tickets,
                "security_work": total_security_work,
                "work_items": total_pull_requests_reviewed
                + total_trac_tickets_triaged
                + total_security_work,
            },
        },
        "monthly": {
            "dates": months,
            "pull_requests_reviewed": pull_requests_reviewed,
            "review_submissions": review_submissions,
            "trac_tickets_triaged": trac_tickets_triaged,
            "trac_tickets_updated": trac_tickets_updated,
            "cve_advisories": cve_advisories,
            "not_security_tickets": not_security_tickets,
            "security_work": security_work,
        },
    }


def synchronize_github_reviews(
    client: GitHubClient,
    cache_directory: Path,
    source_state: dict[str, typing.Any] | None,
    cutoff: dt.date,
    today: dt.date,
    now: dt.datetime,
) -> tuple[dict[str, typing.Any], dict[str, str], dict[str, typing.Any]]:
    cached = (
        None
        if requires_full_reconcile(source_state, now)
        else get_github_reviews_cache(cache_directory)
    )
    synchronized_at = (
        parse_timestamp(source_state.get("synchronized_at")) if source_state else None
    )
    full_synchronized_at = (
        parse_timestamp(source_state.get("full_synchronized_at"))
        if source_state
        else None
    )
    if cached is None or synchronized_at is None or full_synchronized_at is None:
        log("Fetching full django/django pull request reviews...")
        reviews_by_pull_request = fetch_django_reviews(client, cutoff, today)
        full_synchronized_at = now
    else:
        since = synchronized_at - GITHUB_CHANGE_OVERLAP
        log(
            "Fetching changed django/django pull request reviews since "
            f"{format_timestamp(since)}..."
        )
        changes = fetch_django_reviews(client, cutoff, today, since)
        reviews_by_pull_request = cached
        for number, reviews in changes.items():
            if reviews:
                reviews_by_pull_request[number] = reviews
            else:
                reviews_by_pull_request.pop(number, None)
        reviews_by_pull_request = {
            number: in_window
            for number, reviews in reviews_by_pull_request.items()
            if (
                in_window := [
                    review for review in reviews if cutoff <= review["date"] <= today
                ]
            )
        }
    org_members = fetch_django_organization_members(client)
    data = create_reviews_data(reviews_by_pull_request, org_members, cutoff, today)
    next_source_state = {
        "synchronized_at": format_timestamp(now),
        "full_synchronized_at": format_timestamp(full_synchronized_at),
    }
    cache_payload = create_github_reviews_cache_payload(reviews_by_pull_request)
    return data, next_source_state, cache_payload


def require_git_executable() -> str:
    executable = shutil.which("git")
    if not executable:
        raise CodeHistoryError
    return executable


def create_git_command(repository: Path, *args: str) -> list[str]:
    return [require_git_executable(), "-C", str(repository), *args]


def run_git(repository: Path, *args: str) -> str:
    result = subprocess.run(  # noqa: S603
        create_git_command(repository, *args),
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def clone_django_repository(destination: Path) -> None:
    subprocess.run(  # noqa: S603
        [
            require_git_executable(),
            "clone",
            "--quiet",
            "--no-checkout",
            "--single-branch",
            "--branch",
            "main",
            "--no-tags",
            CODE_HALF_LIFE_REPOSITORY,
            str(destination),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    run_git(destination, "fetch", "--quiet", "--tags", "--force", "origin")


def prepare_django_repository(destination: Path) -> bool:
    if destination.exists() and (destination / "HEAD").is_file():
        shutil.rmtree(destination)
    if not destination.is_dir():
        if destination.exists():
            shutil.rmtree(destination)
        clone_django_repository(destination)
        return False
    try:
        run_git(
            destination,
            "fetch",
            "--quiet",
            "--tags",
            "--force",
            "origin",
        )
        origin_main = run_git(
            destination, "rev-parse", "refs/remotes/origin/main"
        ).strip()
        run_git(destination, "update-ref", "refs/heads/main", origin_main)
    except subprocess.CalledProcessError:
        log("  Django repository fetch failed, rebuilding repository...")
        shutil.rmtree(destination)
        clone_django_repository(destination)
        return False
    return True


def parse_git_path(raw: str) -> str | None:
    value = raw.rstrip("\n")
    if "\t" in value:
        value = value.split("\t", 1)[0]
    if value == "/dev/null":
        return None
    if value.startswith('"') and value.endswith('"'):
        value = value[1:-1].encode("utf-8").decode("unicode_escape")
    if value.startswith(("a/", "b/")):
        value = value[2:]
    return value


def is_django_python_path(path: str | None) -> bool:
    return bool(path and path.startswith("django/") and path.endswith(".py"))


def collect_feature_releases(
    repository: Path,
) -> tuple[list[str], list[str], list[str]]:
    first_parent_commits = run_git(
        repository, "rev-list", "--first-parent", "--reverse", "HEAD"
    ).splitlines()
    commit_positions = {
        commit_sha: index for index, commit_sha in enumerate(first_parent_commits)
    }
    ordered_releases: list[tuple[int, tuple[int, int], str, str, str]] = []
    for raw_tag in run_git(repository, "tag", "--list").splitlines():
        tag = raw_tag.strip()
        match = VERSION_PATTERN.match(tag)
        if not match or match.group(3) is not None or match.group(4) is not None:
            continue
        tag_commit_sha = run_git(repository, "rev-list", "-n", "1", tag).strip()
        base_commit_sha = run_git(repository, "merge-base", "HEAD", tag).strip()
        base_position = commit_positions.get(base_commit_sha)
        if base_position is None:
            continue
        version_key = (int(match.group(1)), int(match.group(2)))
        ordered_releases.append(
            (
                base_position,
                version_key,
                tag,
                tag_commit_sha,
                base_commit_sha,
            )
        )
    ordered_releases.sort()
    versions = [tag for _, _, tag, _, _ in ordered_releases]
    snapshot_commit_shas = [commit_sha for _, _, _, commit_sha, _ in ordered_releases]
    release_base_commit_shas = [
        base_commit_sha for _, _, _, _, base_commit_sha in ordered_releases
    ]
    return versions, snapshot_commit_shas, release_base_commit_shas


def get_first_parent_history(repository: Path) -> list[tuple[str, int]]:
    output = run_git(
        repository, "rev-list", "--first-parent", "--reverse", "--timestamp", "HEAD"
    )
    history: list[tuple[str, int]] = []
    for line in output.splitlines():
        raw_timestamp, _, commit_sha = line.partition(" ")
        if commit_sha:
            history.append((commit_sha, int(raw_timestamp)))
    return history


def get_main_release_boundary_commit(
    repository: Path,
    history: list[tuple[str, int]],
    latest_tag_commit_sha: str,
) -> str | None:
    first_parent_positions = {
        commit_sha: index for index, (commit_sha, _) in enumerate(history)
    }
    if latest_tag_commit_sha in first_parent_positions:
        return latest_tag_commit_sha
    tag_timestamp = int(
        run_git(repository, "show", "-s", "--format=%ct", latest_tag_commit_sha).strip()
    )
    position = (
        bisect.bisect_right([timestamp for _, timestamp in history], tag_timestamp) - 1
    )
    if position < 0:
        return None
    return history[position][0]


def list_django_python_paths(repository: Path, ref: str) -> list[str]:
    output = run_git(
        repository, "ls-tree", "-r", "--name-only", "-z", ref, "--", "django"
    )
    return sorted(
        path for path in output.split("\0") if path and is_django_python_path(path)
    )


def count_text_lines(text: str) -> int:
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def initialize_file_origins(
    repository: Path,
    versions: list[str],
    snapshot_commit_shas: list[str],
    file_origins: dict[str, list[str | None]],
    alive_line_counts: collections.Counter[str],
) -> None:
    first_version = versions[0]
    for path in list_django_python_paths(repository, snapshot_commit_shas[0]):
        text = run_git(repository, "show", f"{snapshot_commit_shas[0]}:{path}")
        origins = [first_version] * count_text_lines(text)
        file_origins[path] = origins
        alive_line_counts[first_version] += len(origins)


def parse_diff_patches(  # noqa: C901
    diff_text: str,
) -> list[tuple[str | None, str | None, list[tuple[int, int, int, int]]]]:
    patches: list[tuple[str | None, str | None, list[tuple[int, int, int, int]]]] = []
    in_patch = False
    old_path: str | None = None
    new_path: str | None = None
    rename_from: str | None = None
    rename_to: str | None = None
    hunks: list[tuple[int, int, int, int]] = []

    def finish_patch() -> None:
        resolved_old = old_path if old_path is not None else rename_from
        resolved_new = new_path if new_path is not None else rename_to
        if not is_django_python_path(resolved_old):
            resolved_old = None
        if not is_django_python_path(resolved_new):
            resolved_new = None
        if resolved_old is not None or resolved_new is not None:
            patches.append((resolved_old, resolved_new, list(hunks)))

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            if in_patch:
                finish_patch()
            in_patch = True
            old_path = new_path = rename_from = rename_to = None
            hunks = []
            continue
        if not in_patch:
            continue
        if line.startswith("rename from "):
            rename_from = parse_git_path(line[len("rename from ") :])
        elif line.startswith("rename to "):
            rename_to = parse_git_path(line[len("rename to ") :])
        elif line.startswith("--- "):
            old_path = parse_git_path(line[4:])
        elif line.startswith("+++ "):
            new_path = parse_git_path(line[4:])
        elif line.startswith("@@"):
            match = GIT_HUNK_PATTERN.match(line)
            if not match:
                raise CodeHistoryError
            old_start, old_count, new_start, new_count = match.groups()
            hunks.append(
                (
                    int(old_start),
                    int(old_count) if old_count is not None else 1,
                    int(new_start),
                    int(new_count) if new_count is not None else 1,
                )
            )
    if in_patch:
        finish_patch()
    return patches


def apply_diff_patches(  # noqa: C901
    patches: list[tuple[str | None, str | None, list[tuple[int, int, int, int]]]],
    file_origins: dict[str, list[str | None]],
    alive_line_counts: collections.Counter[str],
    new_cohort: str | None,
) -> None:
    for resolved_old, resolved_new, hunks in patches:
        old_list = (
            file_origins.pop(resolved_old, []) if resolved_old is not None else []
        )
        if hunks:
            new_list: list[str | None] = []
            cursor = 0
            for old_start, old_count, _new_start, new_count in hunks:
                position = old_start if old_count == 0 else old_start - 1
                if position > cursor:
                    new_list.extend(old_list[cursor:position])
                if old_count:
                    for origin in old_list[position : position + old_count]:
                        if origin is not None:
                            alive_line_counts[origin] -= 1
                if new_count:
                    new_list.extend([new_cohort] * new_count)
                    if new_cohort is not None:
                        alive_line_counts[new_cohort] += new_count
                cursor = position + old_count
            if cursor < len(old_list):
                new_list.extend(old_list[cursor:])
        else:
            new_list = old_list
        if resolved_new is not None:
            file_origins[resolved_new] = new_list
        elif not hunks:
            for origin in old_list:
                if origin is not None:
                    alive_line_counts[origin] -= 1


def apply_tree_diff(
    repository: Path,
    previous_ref: str,
    current_ref: str,
    file_origins: dict[str, list[str | None]],
    alive_line_counts: collections.Counter[str],
    new_cohort: str | None,
) -> None:
    if previous_ref == current_ref:
        return
    diff_text = run_git(
        repository,
        "diff",
        "--unified=0",
        "-M",
        "--no-color",
        previous_ref,
        current_ref,
        "--",
        CODE_HALF_LIFE_PATHSPEC,
    )
    apply_diff_patches(
        parse_diff_patches(diff_text),
        file_origins,
        alive_line_counts,
        new_cohort,
    )


def blame_commit_shas(
    repository: Path, ignore_path: Path, commit_sha: str, path: str
) -> list[str]:
    output = run_git(
        repository,
        "blame",
        "--line-porcelain",
        f"--ignore-revs-file={ignore_path}",
        commit_sha,
        "--",
        path,
    )
    return [
        match.group(1)
        for line in output.splitlines()
        if (match := GIT_BLAME_PATTERN.match(line))
    ]


def blame_paths(
    repository: Path, ignore_path: Path, commit_sha: str, paths: list[str]
) -> dict[str, list[str]]:
    if not paths:
        return {}
    workers = min(8, os.cpu_count() or 2)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(
            executor.map(
                lambda path: blame_commit_shas(
                    repository, ignore_path, commit_sha, path
                ),
                paths,
            )
        )
    return dict(zip(paths, results, strict=True))


def apply_ignored_commit(
    repository: Path,
    parent_ref: str,
    commit_ref: str,
    file_origins: dict[str, list[str | None]],
    alive_line_counts: collections.Counter[str],
    ignore_path: Path,
    resolve_cohort: typing.Callable[[str], str],
) -> None:
    diff_text = run_git(
        repository,
        "diff",
        "--unified=0",
        "-M",
        "--no-color",
        parent_ref,
        commit_ref,
        "--",
        CODE_HALF_LIFE_PATHSPEC,
    )
    patches = parse_diff_patches(diff_text)
    new_paths: list[str] = []
    for resolved_old, resolved_new, _hunks in patches:
        if resolved_old is not None and resolved_old in file_origins:
            old_origins = file_origins.pop(resolved_old)
            for origin in old_origins:
                if origin is not None:
                    alive_line_counts[origin] -= 1
        if resolved_new is not None and resolved_new not in new_paths:
            new_paths.append(resolved_new)
    blame_by_path = blame_paths(repository, ignore_path, commit_ref, new_paths)
    for path in new_paths:
        origins = [resolve_cohort(commit_sha) for commit_sha in blame_by_path[path]]
        file_origins[path] = origins
        for origin in origins:
            if origin is not None:
                alive_line_counts[origin] += 1


def apply_tree_transition(
    repository: Path,
    previous_ref: str,
    current_ref: str,
    file_origins: dict[str, list[str | None]],
    alive_line_counts: collections.Counter[str],
    new_cohort: str | None,
    ignored_commits: set[str],
    ignore_path: Path,
    resolve_cohort: typing.Callable[[str], str],
) -> None:
    ignored_in_range: list[str] = []
    if ignored_commits and previous_ref != current_ref:
        range_commits = run_git(
            repository,
            "rev-list",
            "--reverse",
            "--topo-order",
            current_ref,
            f"^{previous_ref}",
        ).splitlines()
        ignored_in_range = [
            commit_sha for commit_sha in range_commits if commit_sha in ignored_commits
        ]
    current_start_ref = previous_ref
    for commit_sha in ignored_in_range:
        parent_ref = f"{commit_sha}^1"
        apply_tree_diff(
            repository,
            current_start_ref,
            parent_ref,
            file_origins,
            alive_line_counts,
            new_cohort,
        )
        apply_ignored_commit(
            repository,
            parent_ref,
            commit_sha,
            file_origins,
            alive_line_counts,
            ignore_path,
            resolve_cohort,
        )
        current_start_ref = commit_sha
    apply_tree_diff(
        repository,
        current_start_ref,
        current_ref,
        file_origins,
        alive_line_counts,
        new_cohort,
    )


class CohortResolver:
    def __init__(
        self,
        repository: Path,
        versions: list[str],
        snapshot_commit_shas: list[str],
        main_release_boundary_sha: str | None,
    ) -> None:
        self.repository = repository
        self.versions = versions
        self.snapshot_commit_shas = snapshot_commit_shas
        self.main_release_boundary_sha = main_release_boundary_sha
        self.release_cohorts: dict[str, str] | None = None
        self.pre_release_commits: set[str] = set()

    def __call__(self, commit_sha: str) -> str:
        if self.release_cohorts is None:
            self.release_cohorts = {}
            previous_tag_sha: str | None = None
            for version, tag_sha in zip(
                self.versions, self.snapshot_commit_shas, strict=True
            ):
                revision_range = (
                    [tag_sha]
                    if previous_tag_sha is None
                    else [f"{previous_tag_sha}..{tag_sha}"]
                )
                for release_commit_sha in run_git(
                    self.repository, "rev-list", *revision_range
                ).splitlines():
                    self.release_cohorts.setdefault(release_commit_sha, version)
                previous_tag_sha = tag_sha
            if self.main_release_boundary_sha is not None:
                self.pre_release_commits = set(
                    run_git(
                        self.repository, "rev-list", self.main_release_boundary_sha
                    ).splitlines()
                )
        cohort = self.release_cohorts.get(commit_sha)
        if cohort is not None:
            return cohort
        if commit_sha in self.pre_release_commits:
            return PENDING_RELEASE_LABEL
        return MAIN_BRANCH_LABEL


def deserialize_replay_state(payload: dict[str, typing.Any]) -> dict[str, typing.Any]:
    return {
        "file_origins": {
            str(path): [None if origin is None else str(origin) for origin in origins]
            for path, origins in payload["file_origins"].items()
        },
        "alive_line_counts": collections.Counter(
            {
                str(key): int(value)
                for key, value in payload["alive_line_counts"].items()
            }
        ),
        "survival_line_counts": [
            [int(value) for value in row] for row in payload["survival_line_counts"]
        ],
    }


def serialize_replay_state(state: dict[str, typing.Any]) -> dict[str, typing.Any]:
    return {
        "file_origins": {
            path: list(origins) for path, origins in state["file_origins"].items()
        },
        "alive_line_counts": {
            str(cohort): int(count)
            for cohort, count in state["alive_line_counts"].items()
        },
        "survival_line_counts": [list(row) for row in state["survival_line_counts"]],
    }


def get_code_history_state(cache_directory: Path) -> dict[str, typing.Any] | None:
    payload = read_gzip_json(cache_directory / CODE_HISTORY_STATE_FILENAME)
    if (
        not isinstance(payload, dict)
        or payload.get("version") != CODE_HISTORY_SCHEMA_VERSION
    ):
        return None
    return payload


def create_code_history_state(
    processed_head_sha: str,
    ignore_digest: str,
    versions: list[str],
    snapshot_commit_shas: list[str],
    release_base_commit_shas: list[str],
    replay_state: dict[str, typing.Any],
    main_release_boundary_sha: str | None = None,
) -> dict[str, typing.Any]:
    return {
        "version": CODE_HISTORY_SCHEMA_VERSION,
        "processed_head_sha": processed_head_sha,
        "ignore_digest": ignore_digest,
        "versions": list(versions),
        "snapshot_commit_shas": list(snapshot_commit_shas),
        "release_base_commit_shas": list(release_base_commit_shas),
        "main_release_boundary_sha": main_release_boundary_sha,
        "replay": serialize_replay_state(replay_state),
    }


def resume_code_history(  # noqa: C901
    cached_state: dict[str, typing.Any],
    versions: list[str],
    snapshot_commit_shas: list[str],
    release_base_commit_shas: list[str],
    ignore_digest: str,
    first_parent_commits: list[str],
    main_release_boundary_sha: str | None = None,
) -> tuple[dict[str, typing.Any], str] | None:
    try:
        if cached_state["ignore_digest"] != ignore_digest:
            return None
        old_versions = list(cached_state["versions"])
        if versions != old_versions:
            return None
        if snapshot_commit_shas != cached_state["snapshot_commit_shas"]:
            return None
        if release_base_commit_shas != cached_state["release_base_commit_shas"]:
            return None
        if cached_state.get("main_release_boundary_sha") != main_release_boundary_sha:
            return None
        commit_positions = {
            commit_sha: index for index, commit_sha in enumerate(first_parent_commits)
        }
        processed_head_sha = cached_state["processed_head_sha"]
        if processed_head_sha not in commit_positions:
            return None
        replay_state = deserialize_replay_state(cached_state["replay"])
        if len(replay_state["survival_line_counts"]) != len(old_versions):
            return None
        for release_index, row in enumerate(replay_state["survival_line_counts"]):
            if len(row) != len(old_versions) - release_index:
                return None
    except (KeyError, TypeError, ValueError) as exc:
        log(f"  Ignoring incompatible code history state: {exc}")
        return None
    return replay_state, processed_head_sha


def calculate_half_life_releases(
    cohort_totals: list[int | float],
    survival_rows: list[list[int | float | None]],
) -> float | None:
    def pooled_survival(age: int) -> float | None:
        cohorts = [
            index
            for index, total in enumerate(cohort_totals)
            if total > 0 and index + age < len(cohort_totals)
        ]
        if not cohorts:
            return None
        surviving = sum(survival_rows[index][index + age] or 0 for index in cohorts)
        return surviving / sum(cohort_totals[index] for index in cohorts)

    previous_ratio = pooled_survival(0)
    if previous_ratio is None:
        return None
    if previous_ratio <= 0.5:
        return 0.0
    for age in range(1, len(cohort_totals)):
        ratio = pooled_survival(age)
        if ratio is None:
            break
        if ratio <= 0.5:
            fraction = (
                (previous_ratio - 0.5) / (previous_ratio - ratio)
                if previous_ratio > ratio
                else 0.0
            )
            return round(age - 1 + fraction, 1)
        previous_ratio = ratio
    return None


def calculate_mean_tenure_releases(
    versions: list[str],
    contributors_by_release: dict[str, set[str]],
) -> float:
    first_release_by_contributor: dict[str, int] = {}
    last_release_by_contributor: dict[str, int] = {}
    for release_index, version in enumerate(versions):
        for contributor in contributors_by_release[version]:
            first_release_by_contributor.setdefault(contributor, release_index)
            last_release_by_contributor[contributor] = release_index
    if not first_release_by_contributor:
        raise CodeHistoryError
    total_tenure_releases = sum(
        last_release_by_contributor[contributor] - first_release_index + 1
        for contributor, first_release_index in first_release_by_contributor.items()
    )
    return round(total_tenure_releases / len(first_release_by_contributor), 1)


def add_contributor_email(
    contributors: set[str], raw_email: str, name: str = ""
) -> None:
    email = clean_contributor_email(raw_email)
    if email and not is_bot_identity(name, email):
        contributors.add(email)


def collect_commit_contributors(repository: Path, *revision_range: str) -> set[str]:
    output = run_git(
        repository,
        "log",
        "--format=%aN%x1f%aE",
        *revision_range,
    )
    contributors: set[str] = set()
    for line in output.splitlines():
        name, separator, raw_email = line.partition("\x1f")
        if not separator:
            continue
        add_contributor_email(contributors, raw_email, name)
    return contributors


def collect_release_contributors(
    repository: Path,
    versions: list[str],
    snapshot_commit_shas: list[str],
) -> dict[str, set[str]]:
    contributors_by_release: dict[str, set[str]] = {}
    previous_tag_sha: str | None = None
    for version, tag_sha in zip(versions, snapshot_commit_shas, strict=True):
        revision_range = (
            [tag_sha]
            if previous_tag_sha is None
            else [f"{previous_tag_sha}..{tag_sha}"]
        )
        contributors_by_release[version] = collect_commit_contributors(
            repository, *revision_range
        )
        previous_tag_sha = tag_sha
    return contributors_by_release


def collect_main_contributors(
    repository: Path, start_after_sha: str | None
) -> set[str]:
    commit_range = [] if start_after_sha is None else [f"{start_after_sha}..HEAD"]
    return collect_commit_contributors(repository, *commit_range)


def read_ignore_revisions(repository: Path) -> tuple[str, Path, set[str]]:
    try:
        ignore_text = run_git(repository, "show", f"HEAD:{CODE_HALF_LIFE_IGNORE_FILE}")
    except subprocess.CalledProcessError:
        ignore_text = ""
    ignore_path = repository / CODE_HALF_LIFE_IGNORE_FILE
    if ignore_text:
        ignore_path.write_text(ignore_text, encoding="utf-8")
    ignored_commits = {
        line.strip()
        for line in ignore_text.splitlines()
        if line.strip() and not line.startswith("#")
    }
    return ignore_text, ignore_path, ignored_commits


def create_code_history_data(  # noqa: C901
    repository: Path,
    generated_at: str,
    cached_state: dict[str, typing.Any] | None = None,
) -> tuple[
    dict[str, typing.Any],
    dict[str, typing.Any],
    dict[str, typing.Any],
]:
    versions, snapshot_commit_shas, release_base_commit_shas = collect_feature_releases(
        repository
    )
    if not versions:
        raise CodeHistoryError
    labels = [*versions, MAIN_BRANCH_LABEL]
    history = get_first_parent_history(repository)
    if not history:
        raise CodeHistoryError
    first_parent_commits = [commit_sha for commit_sha, _ in history]
    first_parent_positions = {
        commit_sha: index for index, commit_sha in enumerate(first_parent_commits)
    }
    head_sha = first_parent_commits[-1]
    main_release_boundary_sha = get_main_release_boundary_commit(
        repository, history, snapshot_commit_shas[-1]
    )
    ignore_text, ignore_path, ignored_commits = read_ignore_revisions(repository)
    ignore_digest = hashlib.sha256(ignore_text.encode("utf-8")).hexdigest()
    resolve_cohort = CohortResolver(
        repository, versions, snapshot_commit_shas, main_release_boundary_sha
    )

    resume = None
    if cached_state is not None:
        resume = resume_code_history(
            cached_state,
            versions,
            snapshot_commit_shas,
            release_base_commit_shas,
            ignore_digest,
            first_parent_commits,
            main_release_boundary_sha,
        )
        if resume is None:
            log("  Code history cache is incompatible, rebuilding full history...")
        else:
            log(
                "  Updating django/django code history from "
                f"{resume[1][:12]} to {head_sha[:12]}..."
            )
    if resume is None:
        log("  Analyzing full django/django code history...")
        file_origins: dict[str, list[str | None]] = {}
        alive_line_counts: collections.Counter[str] = collections.Counter()
        initialize_file_origins(
            repository,
            versions,
            snapshot_commit_shas,
            file_origins,
            alive_line_counts,
        )
        survival_line_counts: list[list[int]] = [[] for _ in versions]

        def record_snapshot(release_index: int) -> None:
            for cohort_index in range(release_index + 1):
                if (
                    len(survival_line_counts[cohort_index])
                    != release_index - cohort_index
                ):
                    raise CodeHistoryError
                survival_line_counts[cohort_index].append(
                    alive_line_counts[versions[cohort_index]]
                )

        record_snapshot(0)
        for release_index in range(1, len(versions)):
            apply_tree_transition(
                repository,
                snapshot_commit_shas[release_index - 1],
                snapshot_commit_shas[release_index],
                file_origins,
                alive_line_counts,
                versions[release_index],
                ignored_commits,
                ignore_path,
                resolve_cohort,
            )
            record_snapshot(release_index)
        latest_tag_sha = snapshot_commit_shas[-1]
        if (
            main_release_boundary_sha is not None
            and main_release_boundary_sha != latest_tag_sha
        ):
            apply_tree_transition(
                repository,
                latest_tag_sha,
                main_release_boundary_sha,
                file_origins,
                alive_line_counts,
                PENDING_RELEASE_LABEL,
                ignored_commits,
                ignore_path,
                resolve_cohort,
            )
        main_start_ref = main_release_boundary_sha or latest_tag_sha
        if main_start_ref != head_sha:
            apply_tree_transition(
                repository,
                main_start_ref,
                head_sha,
                file_origins,
                alive_line_counts,
                MAIN_BRANCH_LABEL,
                ignored_commits,
                ignore_path,
                resolve_cohort,
            )
    else:
        replay_state, start_after_sha = resume
        file_origins = replay_state["file_origins"]
        alive_line_counts = replay_state["alive_line_counts"]
        survival_line_counts = replay_state["survival_line_counts"]
        current_ref = start_after_sha
        boundary_position = first_parent_positions.get(main_release_boundary_sha, -1)
        if first_parent_positions[start_after_sha] < boundary_position:
            apply_tree_transition(
                repository,
                current_ref,
                main_release_boundary_sha,
                file_origins,
                alive_line_counts,
                PENDING_RELEASE_LABEL,
                ignored_commits,
                ignore_path,
                resolve_cohort,
            )
            current_ref = main_release_boundary_sha
        if current_ref != head_sha:
            apply_tree_transition(
                repository,
                current_ref,
                head_sha,
                file_origins,
                alive_line_counts,
                MAIN_BRANCH_LABEL,
                ignored_commits,
                ignore_path,
                resolve_cohort,
            )

    shipped_kloc: list[float] = []
    survival_kloc: list[list[float | None]] = []
    for release_index in range(len(versions)):
        row: list[float | None] = [None] * len(labels)
        for later_release_index in range(release_index, len(versions)):
            row[later_release_index] = round(
                survival_line_counts[release_index][later_release_index - release_index]
                / 1000,
                3,
            )
        row[-1] = round(alive_line_counts[versions[release_index]] / 1000, 3)
        survival_kloc.append(row)
        shipped_kloc.append(row[release_index] or 0.0)
    main_row: list[float | None] = [None] * len(labels)
    main_row[-1] = round(alive_line_counts[MAIN_BRANCH_LABEL] / 1000, 3)
    survival_kloc.append(main_row)
    shipped_kloc.append(main_row[-1] or 0.0)

    if not any(shipped_kloc):
        raise CodeHistoryError

    code_half_life_payload = {
        "generated_at": generated_at,
        "source": "https://github.com/django/django",
        "scope": "Python files under django/",
        "versions": versions,
        "labels": labels,
        "shipped_kloc": shipped_kloc,
        "survival_kloc": survival_kloc,
        "summary": {
            "half_life_releases": calculate_half_life_releases(
                shipped_kloc[: len(versions)],
                [row[: len(versions)] for row in survival_kloc[: len(versions)]],
            ),
            "current_kloc": round(
                sum(len(origins) for origins in file_origins.values()) / 1000, 1
            ),
        },
    }

    contributors_by_release = collect_release_contributors(
        repository, versions, snapshot_commit_shas
    )
    contributors_by_release[MAIN_BRANCH_LABEL] = collect_main_contributors(
        repository, main_release_boundary_sha
    )
    release_contributor_counts = [
        len(contributors_by_release[label]) for label in labels
    ]
    continuing_contributor_counts: list[list[int | None]] = []
    for release_index, release_label in enumerate(labels):
        row = [None] * len(labels)
        release_contributors = contributors_by_release[release_label]
        for later_release_index in range(release_index, len(labels)):
            row[later_release_index] = len(
                release_contributors
                & contributors_by_release[labels[later_release_index]]
            )
        continuing_contributor_counts.append(row)
    contributor_tenure_payload = {
        "generated_at": generated_at,
        "source": "https://github.com/django/django",
        "scope": "All files",
        "versions": versions,
        "labels": labels,
        "release_contributor_counts": release_contributor_counts,
        "continuing_contributor_counts": continuing_contributor_counts,
        "summary": {
            "mean_tenure_releases": calculate_mean_tenure_releases(
                versions, contributors_by_release
            ),
            "total_contributor_count": len(
                set().union(*contributors_by_release.values())
            ),
        },
    }

    cache_payload = create_code_history_state(
        processed_head_sha=head_sha,
        ignore_digest=ignore_digest,
        versions=versions,
        snapshot_commit_shas=snapshot_commit_shas,
        release_base_commit_shas=release_base_commit_shas,
        replay_state={
            "file_origins": file_origins,
            "alive_line_counts": alive_line_counts,
            "survival_line_counts": survival_line_counts,
        },
        main_release_boundary_sha=main_release_boundary_sha,
    )
    return code_half_life_payload, contributor_tenure_payload, cache_payload


def collect_contributor_identities(repository: Path) -> list[dict[str, str]]:
    try:
        git_log = run_git(
            repository,
            "log",
            "--format=%x1e%aN%x1f%aE%x1f%B",
            "HEAD",
        )
    except subprocess.CalledProcessError:
        log("  Could not read local git history for contributors.")
        return []
    identities: dict[str, dict[str, str]] = {}
    for commit_record in git_log.split("\x1e"):
        if not commit_record.strip():
            continue
        raw_name, _, remaining = commit_record.partition("\x1f")
        raw_email, _, message = remaining.partition("\x1f")
        commit_identities = [(raw_name, raw_email)]
        commit_identities.extend(
            (match.group("name"), match.group("email"))
            for match in CO_AUTHOR_TRAILER_PATTERN.finditer(message)
        )
        for name, email in commit_identities:
            contributor_name = name.strip()
            contributor_email = clean_contributor_email(email)
            if not contributor_name or not contributor_email:
                continue
            if is_bot_identity(contributor_name, contributor_email):
                continue
            identities.setdefault(
                contributor_email,
                {"name": contributor_name, "email": contributor_email},
            )
    return list(identities.values())


def search_github_profile(
    client: GitHubClient,
    email: str,
) -> dict[str, str] | None:
    local_part, _, domain = email.partition("@")
    if domain == "users.noreply.github.com" and local_part:
        if is_bot(local_part):
            return None
        return {
            "login": local_part,
            "avatar_url": f"{GITHUB_BASE_URL}/{local_part}.png?size=96",
            "profile_url": f"{GITHUB_BASE_URL}/{local_part}",
        }
    query = urllib.parse.urlencode({"q": f"{email} in:email", "per_page": 10})
    try:
        search_payload, _ = client.request(f"{GITHUB_API}/search/users?{query}")
    except urllib.error.URLError:
        return None
    for item in search_payload.get("items", []):
        login = item.get("login") or ""
        if not login or is_bot(login):
            continue
        return {
            "login": login,
            "avatar_url": item.get("avatar_url")
            or f"{GITHUB_BASE_URL}/{login}.png?size=96",
            "profile_url": item.get("html_url") or f"{GITHUB_BASE_URL}/{login}",
        }
    return None


def create_contributors_data(
    repository: Path,
    client: GitHubClient,
    generated_at: str,
) -> dict[str, typing.Any]:
    contributors: dict[str, dict[str, typing.Any]] = {}
    for identity in collect_contributor_identities(repository):
        profile = search_github_profile(client, identity["email"]) or {}
        login = profile.get("login")
        contributor_key = login.casefold() if login else identity["email"]
        if contributor_key in contributors:
            continue
        contributors[contributor_key] = {
            "name": identity["name"],
            "login": login,
            "avatar_url": profile.get("avatar_url"),
            "profile_url": profile.get("profile_url"),
        }
    return {
        "generated_at": generated_at,
        "source": "https://github.com/codingjoe/django.health",
        "contributors": sorted(
            contributors.values(),
            key=lambda contributor: contributor["name"].casefold(),
        ),
    }


def fetch_code_history(
    cache_directory: Path, generated_at: str
) -> tuple[
    dict[str, typing.Any],
    dict[str, typing.Any],
    dict[str, typing.Any],
]:
    repository = cache_directory / CODE_HISTORY_REPOSITORY_DIRECTORY
    reused_repository = prepare_django_repository(repository)
    cached_state = (
        get_code_history_state(cache_directory) if reused_repository else None
    )
    return create_code_history_data(repository, generated_at, cached_state)


class TicketAgeScatter:
    MINIMUM_TICKET_AGE = dt.timedelta(hours=1)
    FIXED_TICKET_REFERENCE = re.compile(
        r"\b(?:Fixed|Fixes)\s+(#\d+(?:\s*(?:,|\band\b)\s*#\d+)*)",
        re.IGNORECASE,
    )
    REVERT_TITLE = re.compile(r"^\s*Revert", re.IGNORECASE)
    BACKPORT_TITLE = re.compile(
        r"^\s*\[(?:stable/)?\d+\.\d+[^\]]*\]",
        re.IGNORECASE,
    )

    @classmethod
    def extract_fixed_ticket_ids(cls, title: str) -> list[int]:
        match = cls.FIXED_TICKET_REFERENCE.search(title)
        if match is None:
            return []
        return list(
            dict.fromkeys(int(value) for value in re.findall(r"#(\d+)", match.group(1)))
        )

    @classmethod
    def is_candidate(cls, metric: dict[str, typing.Any], cutoff: dt.date) -> bool:
        if metric["merged"] < cutoff:
            return False
        if (metric.get("base_branch") or MAIN_BRANCH_LABEL) != MAIN_BRANCH_LABEL:
            return False
        title = metric["title"]
        if cls.REVERT_TITLE.match(title) or cls.BACKPORT_TITLE.match(title):
            return False
        author = metric["author"]
        return bool(author) and not is_bot(author)


def create_ticket_age_scatter(
    closed_rows: list[dict[str, str]],
    pull_request_metrics: dict[int, dict[str, typing.Any]],
    cutoff: dt.date,
    today: dt.date,
) -> list[dict[str, typing.Any]]:
    tickets: dict[int, dict[str, typing.Any]] = {}
    for row in closed_rows:
        ticket = parse_trac_ticket(row)
        if ticket["resolution"] == "fixed":
            tickets[ticket["id"]] = ticket

    # One point per ticket. The latest merged main-branch fixing pull request wins.
    points_by_ticket: dict[int, dict[str, typing.Any]] = {}
    for metric in sorted(
        pull_request_metrics.values(),
        key=lambda item: (item["merged"], item["pull_request_number"]),
    ):
        if not TicketAgeScatter.is_candidate(metric, cutoff):
            continue
        lines_of_code = metric["additions"] + metric["deletions"]
        if lines_of_code <= 0:
            continue
        author = metric["author"]
        for ticket_id in TicketAgeScatter.extract_fixed_ticket_ids(metric["title"]):
            ticket = tickets.get(ticket_id)
            if not ticket:
                continue
            # Trac CSV has no closure event. Last modification is the best
            # available proxy, so edits after closure extend the ticket age.
            ticket_age = max(
                ticket["modified_dt"] - ticket["created_dt"],
                TicketAgeScatter.MINIMUM_TICKET_AGE,
            )
            points_by_ticket[ticket_id] = {
                "ticket_id": ticket_id,
                "pull_request": metric["pull_request_number"],
                "author": author,
                "merged_on": format_date(metric["merged"]),
                "ticket_age_days": round(ticket_age.total_seconds() / 86400, 4),
                "lines_of_code": lines_of_code,
                "changed_files": metric["changed_files"],
            }
    return sorted(
        points_by_ticket.values(),
        key=lambda item: (item["merged_on"], item["pull_request"]),
    )


class OsvAdvisory:
    QUERY_URL = "https://api.osv.dev/v1/query"
    PACKAGE_NAME = "django"
    ECOSYSTEM = "PyPI"
    URL_TEMPLATE = "https://osv.dev/vulnerability/{identifier}"
    CVE_PATTERN = re.compile(r"^CVE-\d{4}-\d+$")

    @classmethod
    def fetch(cls) -> list[dict[str, typing.Any]]:
        """Fetch Django vulnerability records from OSV."""
        vulnerabilities: list[dict[str, typing.Any]] = []
        page_token: str | None = None
        while True:
            payload: dict[str, typing.Any] = {
                "package": {
                    "name": cls.PACKAGE_NAME,
                    "ecosystem": cls.ECOSYSTEM,
                }
            }
            if page_token:
                payload["page_token"] = page_token
            raw, _ = send_http_request(
                cls.QUERY_URL,
                headers={
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                data=json.dumps(payload).encode("utf-8"),
            )
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise OsvAdvisoryError
            vulnerability_page = data.get("vulns", [])
            if not isinstance(vulnerability_page, list):
                raise OsvAdvisoryError
            vulnerabilities.extend(
                item for item in vulnerability_page if isinstance(item, dict)
            )
            page_token = data.get("next_page_token")
            if not isinstance(page_token, str) or not page_token:
                break
        return vulnerabilities

    @classmethod
    def merge(
        cls, vulnerabilities: Iterable[dict[str, typing.Any]]
    ) -> list[dict[str, typing.Any]]:
        """Merge duplicate OSV records by CVE and normalize their fields."""
        advisory_groups: dict[str, list[dict[str, typing.Any]]] = {}
        for vulnerability in vulnerabilities:
            if vulnerability.get("withdrawn"):
                continue
            osv_identifier = vulnerability.get("id")
            if not isinstance(osv_identifier, str) or not osv_identifier:
                continue
            aliases = vulnerability.get("aliases") or []
            cve = next(
                (
                    alias
                    for alias in aliases
                    if isinstance(alias, str) and cls.CVE_PATTERN.match(alias)
                ),
                None,
            )
            advisory_groups.setdefault(cve or osv_identifier, []).append(vulnerability)

        advisories = []
        for cve, vulnerability_group in advisory_groups.items():
            primary_vulnerability = next(
                (
                    vulnerability
                    for vulnerability in vulnerability_group
                    if str(vulnerability.get("id", "")).startswith("GHSA-")
                ),
                vulnerability_group[0],
            )
            summary = primary_vulnerability.get("summary")
            if not isinstance(summary, str) or not summary.strip():
                summary = next(
                    (
                        vulnerability["summary"]
                        for vulnerability in vulnerability_group
                        if isinstance(vulnerability.get("summary"), str)
                        and vulnerability["summary"].strip()
                    ),
                    "",
                )
            advisories.append(
                {
                    "cve": cve,
                    "osv_id": primary_vulnerability["id"],
                    "summary": summary.strip(),
                    "published": cls.get_published_date(vulnerability_group),
                    "fixed_versions": cls.get_fixed_versions(vulnerability_group),
                    "url": cls.URL_TEMPLATE.format(
                        identifier=primary_vulnerability["id"]
                    ),
                }
            )
        advisories.sort(key=lambda item: (item["published"], item["cve"]))
        return advisories

    @classmethod
    def get_fixed_versions(
        cls, vulnerabilities: Iterable[dict[str, typing.Any]]
    ) -> list[str]:
        fixed_versions: set[str] = set()
        for vulnerability in vulnerabilities:
            for affected in vulnerability.get("affected") or []:
                package = affected.get("package") or {}
                if (
                    package.get("ecosystem") != cls.ECOSYSTEM
                    or package.get("name") != cls.PACKAGE_NAME
                ):
                    continue
                for version_range in affected.get("ranges") or []:
                    if version_range.get("type") != "ECOSYSTEM":
                        continue
                    for event in version_range.get("events") or []:
                        fixed_version = event.get("fixed")
                        if isinstance(fixed_version, str) and fixed_version:
                            fixed_versions.add(fixed_version)
        return sorted(
            fixed_versions,
            key=lambda value: (
                tuple(int(part) for part in re.findall(r"\d+", value)),
                value,
            ),
        )

    @classmethod
    def get_published_date(
        cls, vulnerabilities: Iterable[dict[str, typing.Any]]
    ) -> dt.date:
        vulnerability_list = list(vulnerabilities)
        candidates: list[typing.Any] = []
        for vulnerability in vulnerability_list:
            if str(vulnerability.get("id", "")).startswith("GHSA-"):
                details = vulnerability.get("database_specific")
                if isinstance(details, dict):
                    candidates.append(details.get("nvd_published_at"))
        candidates.extend(
            vulnerability.get("published")
            for vulnerability in vulnerability_list
            if str(vulnerability.get("id", "")).startswith("PYSEC-")
        )
        candidates.extend(
            vulnerability.get("published") for vulnerability in vulnerability_list
        )
        for candidate in candidates:
            if isinstance(candidate, str):
                published = parse_github_date(candidate)
                if published:
                    return published
        raise OsvAdvisoryError

    @classmethod
    def summarize(
        cls, advisories: Iterable[dict[str, typing.Any]], today: dt.date
    ) -> dict[str, typing.Any]:
        """Aggregate advisories for the dashboard JSON."""
        advisory_list = sorted(
            advisories, key=lambda item: (item["published"], item["cve"])
        )
        months = (
            create_month_keys(advisory_list[0]["published"], today)
            if advisory_list
            else []
        )
        month_index = {month_key: index for index, month_key in enumerate(months)}
        published_counts = [0] * len(months)
        for advisory in advisory_list:
            month_key = format_month_key(advisory["published"])
            if month_key in month_index:
                published_counts[month_index[month_key]] += 1
        previous_start, previous_end = calculate_previous_window(today, 90)
        latest = advisory_list[-1] if advisory_list else None
        return {
            "summary": {
                "total": len(advisory_list),
                "fixed_total": sum(
                    1 for advisory in advisory_list if advisory["fixed_versions"]
                ),
                "published_90d": count_in_last_days(
                    advisory_list, "published", today, 90
                ),
                "published_previous_90d": count_in_date_range(
                    advisory_list, "published", previous_start, previous_end
                ),
                "latest_advisory_age_days": (today - latest["published"]).days
                if latest
                else None,
                "latest": (
                    {
                        "cve": latest["cve"],
                        "summary": latest["summary"],
                        "published_on": format_date(latest["published"]),
                        "fixed_versions": latest["fixed_versions"],
                        "url": latest["url"],
                    }
                    if latest
                    else None
                ),
            },
            "monthly": {"dates": months, "published": published_counts},
            "advisories": [
                {
                    "cve": advisory["cve"],
                    "osv_id": advisory["osv_id"],
                    "summary": advisory["summary"],
                    "published_on": format_date(advisory["published"]),
                    "fixed_versions": advisory["fixed_versions"],
                    "url": advisory["url"],
                }
                for advisory in advisory_list
            ],
        }


def create_trac_query_url(status: str, columns: list[str]) -> str:
    parameters: list[tuple[str, str]] = [
        ("status", status),
        ("max", "100000"),
        ("format", "csv"),
    ]
    parameters.extend(("col", column) for column in columns)
    return f"{TRAC_BASE_URL}/query?{urllib.parse.urlencode(parameters)}"


def fetch_trac_rows(status: str, columns: list[str]) -> list[dict[str, str]]:
    raw, _ = send_http_request(
        create_trac_query_url(status, columns), headers={"Accept": "text/csv"}
    )
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


def parse_trac_ticket(row: dict[str, str]) -> dict[str, typing.Any]:
    created_dt = parse_trac_datetime(row["Created"])
    modified_dt = parse_trac_datetime(row["Modified"])
    return {
        "id": int(row["id"]),
        "created": created_dt.date(),
        "modified": modified_dt.date(),
        "created_dt": created_dt,
        "modified_dt": modified_dt,
        "status": row["Status"].strip().lower(),
        "resolution": row["Resolution"].strip().lower(),
        "type": clean_trac_type(row["Type"]),
        "has_patch": parse_bool_flag(row["Has patch"]),
        "needs_better_patch": parse_bool_flag(row["Patch needs improvement"]),
        "needs_tests": parse_bool_flag(row["Needs tests"]),
        "needs_docs": parse_bool_flag(row["Needs documentation"]),
        "easy": parse_bool_flag(row["Easy pickings"]),
        "owner": clean_person(row["Owner"]),
        "reporter": clean_person(row["Reporter"]),
        "component": row["Component"].strip(),
        "severity": row.get("Severity", "").strip(),
        "keywords": row.get("Keywords", "").strip(),
        "stage": row.get("Triage Stage", "").strip(),
        "version": row.get("Version", "").strip(),
        "summary": row.get("Summary", "").strip(),
    }


def create_trac_events(
    items: Iterable[dict[str, typing.Any]],
) -> list[tuple[dt.date, str]]:
    events: list[tuple[dt.date, str]] = []
    for item in items:
        reporter = item.get("reporter")
        if reporter:
            events.append((item["created"], reporter))
        owner = item.get("owner")
        if owner and item.get("modified"):
            events.append((item["modified"], owner))
    return events


def create_trac_not_security_data(
    open_items: list[dict[str, typing.Any]],
    closed_items: list[dict[str, typing.Any]],
    months: list[str],
    today: dt.date,
) -> dict[str, typing.Any]:
    tagged_open = [
        item
        for item in open_items
        if TracKeyword.is_used_by(item, TracKeyword.NOT_SECURITY)
    ]
    tagged_closed = [
        item
        for item in closed_items
        if TracKeyword.is_used_by(item, TracKeyword.NOT_SECURITY)
    ]
    month_index = {key: index for index, key in enumerate(months)}
    size = len(months)
    opened = [0] * size
    closed = [0] * size
    fixed = [0] * size
    closed_other = [0] * size
    for item in tagged_open:
        key = format_month_key(item["created"])
        if key in month_index:
            opened[month_index[key]] += 1
    for item in tagged_closed:
        created_key = format_month_key(item["created"])
        if created_key in month_index:
            opened[month_index[created_key]] += 1
        closed_key = format_month_key(item["modified"])
        if closed_key in month_index:
            index = month_index[closed_key]
            closed[index] += 1
            if item["resolution"] == "fixed":
                fixed[index] += 1
            else:
                closed_other[index] += 1
    open_total: list[int] = []
    running = 0
    for index in range(size):
        running += opened[index] - closed[index]
        open_total.append(running)
    fixed_items = [item for item in tagged_closed if item["resolution"] == "fixed"]
    previous_start, previous_end = calculate_previous_window(today, 90)
    tagged_all = tagged_open + tagged_closed
    return {
        "summary": {
            "total": len(tagged_all),
            "open": len(tagged_open),
            "opened_90d": count_in_last_days(tagged_all, "created", today, 90),
            "opened_previous_90d": count_in_date_range(
                tagged_all, "created", previous_start, previous_end
            ),
            "closed_90d": count_in_last_days(tagged_closed, "modified", today, 90),
            "closed_previous_90d": count_in_date_range(
                tagged_closed, "modified", previous_start, previous_end
            ),
            "fixed_total": len(fixed_items),
            "fixed_90d": count_in_last_days(fixed_items, "modified", today, 90),
            "fixed_previous_90d": count_in_date_range(
                fixed_items, "modified", previous_start, previous_end
            ),
        },
        "monthly": {
            "dates": months,
            "opened": opened,
            "closed": closed,
            "fixed": fixed,
            "closed_other": closed_other,
            "open_total": open_total,
        },
    }


def create_trac_data(  # noqa: C901
    open_rows: list[dict[str, str]], closed_rows: list[dict[str, str]], today: dt.date
) -> dict[str, typing.Any]:
    open_items = [parse_trac_ticket(row) for row in open_rows]
    closed_items = [parse_trac_ticket(row) for row in closed_rows]
    all_items = open_items + closed_items
    months = create_month_keys(min(item["created"] for item in all_items), today)

    month_index = {key: index for index, key in enumerate(months)}
    size = len(months)

    opened = [0] * size
    closed = [0] * size
    fixed = [0] * size
    closed_not_fixed = [0] * size
    closed_no_resolution = [0] * size
    closed_with_patch = [0] * size
    closed_without_patch = [0] * size
    contributor_sets = [set() for _ in range(size)]
    nf_opened = [0] * size
    nf_closed = [0] * size
    resolution_monthly: dict[str, list[int]] = collections.defaultdict(
        lambda: [0] * size
    )

    days = create_day_keys(today, 365)
    day_index = {key: index for index, key in enumerate(days)}
    daily_opened = [0] * len(days)
    daily_closed = [0] * len(days)
    daily_fixed = [0] * len(days)
    daily_closed_not_fixed = [0] * len(days)
    daily_closed_no_resolution = [0] * len(days)
    daily_closed_with_patch = [0] * len(days)
    daily_closed_without_patch = [0] * len(days)

    for item in open_items:
        created_key = format_month_key(item["created"])
        if created_key in month_index:
            index = month_index[created_key]
            opened[index] += 1
            if item["type"] == "New feature":
                nf_opened[index] += 1
            reporter = item.get("reporter")
            if reporter:
                contributor_sets[index].add(reporter)
        created_day = item["created"].isoformat()
        if created_day in day_index:
            daily_opened[day_index[created_day]] += 1
        modified_key = format_month_key(item["modified"])
        owner = item.get("owner")
        if owner and modified_key in month_index:
            contributor_sets[month_index[modified_key]].add(owner)

    for item in closed_items:
        created_key = format_month_key(item["created"])
        closed_key = format_month_key(item["modified"])
        if created_key in month_index:
            index = month_index[created_key]
            opened[index] += 1
            if item["type"] == "New feature":
                nf_opened[index] += 1
            reporter = item.get("reporter")
            if reporter:
                contributor_sets[index].add(reporter)
        if closed_key in month_index:
            index = month_index[closed_key]
            closed[index] += 1
            resolution_monthly[item["resolution"] or "unset"][index] += 1
            if item["resolution"] == "fixed":
                fixed[index] += 1
            elif item["resolution"]:
                closed_not_fixed[index] += 1
            else:
                closed_no_resolution[index] += 1
            if item["has_patch"]:
                closed_with_patch[index] += 1
            else:
                closed_without_patch[index] += 1
            if item["type"] == "New feature":
                nf_closed[index] += 1
            owner = item.get("owner")
            if owner:
                contributor_sets[index].add(owner)
        created_day = item["created"].isoformat()
        if created_day in day_index:
            daily_opened[day_index[created_day]] += 1
        closed_day = item["modified"].isoformat()
        if closed_day in day_index:
            index = day_index[closed_day]
            daily_closed[index] += 1
            if item["resolution"] == "fixed":
                daily_fixed[index] += 1
            elif item["resolution"]:
                daily_closed_not_fixed[index] += 1
            else:
                daily_closed_no_resolution[index] += 1
            if item["has_patch"]:
                daily_closed_with_patch[index] += 1
            else:
                daily_closed_without_patch[index] += 1

    open_total: list[int] = []
    running = 0
    for index in range(size):
        running += opened[index] - closed[index]
        open_total.append(running)

    nf_open_total: list[int] = []
    running_nf = 0
    for index in range(size):
        running_nf += nf_opened[index] - nf_closed[index]
        nf_open_total.append(running_nf)

    events = create_trac_events(open_items + closed_items)

    closed_with_patch_total = sum(1 for item in closed_items if item["has_patch"])
    closed_without_patch_total = sum(
        1 for item in closed_items if not item["has_patch"]
    )
    closed_total = len(closed_items)

    has_patch_open = sum(1 for item in open_items if item["has_patch"])
    needs_better_patch = sum(1 for item in open_items if item["needs_better_patch"])
    needs_tests = sum(1 for item in open_items if item["needs_tests"])
    needs_docs = sum(1 for item in open_items if item["needs_docs"])
    easy_open = sum(1 for item in open_items if item["easy"])
    needs_attention = sum(
        1
        for item in open_items
        if item["has_patch"]
        and (item["needs_better_patch"] or item["needs_tests"] or item["needs_docs"])
    )

    fixed_items = [item for item in closed_items if item["resolution"] == "fixed"]
    open_components = [
        {"component": name, "count": count}
        for name, count in collections.Counter(
            item["component"] for item in open_items
        ).most_common(12)
    ]
    open_keywords = count_trac_keywords(open_items)

    queue_counts = {
        "unreviewed": 0,
        "needs_patch": 0,
        "needs_review": 0,
        "waiting_on_author": 0,
        "ready_for_checkin": 0,
        "someday_maybe": 0,
        "design_decision_needed": 0,
    }
    for item in open_items:
        stage = item["stage"].lower()
        if stage == "accepted":
            if not item["has_patch"]:
                queue_counts["needs_patch"] += 1
            elif (
                item["needs_better_patch"] or item["needs_tests"] or item["needs_docs"]
            ):
                queue_counts["waiting_on_author"] += 1
            else:
                queue_counts["needs_review"] += 1
        elif stage == "unreviewed":
            queue_counts["unreviewed"] += 1
        elif stage == "ready for checkin":
            queue_counts["ready_for_checkin"] += 1
        elif stage == "someday/maybe":
            queue_counts["someday_maybe"] += 1
        elif stage == "design decision needed":
            queue_counts["design_decision_needed"] += 1

    triage_queues = [
        {
            "key": "unreviewed",
            "queue": "Unreviewed",
            "count": queue_counts["unreviewed"],
            "description": "These tickets need a first review.",
        },
        {
            "key": "needs_patch",
            "queue": "Needs patch",
            "count": queue_counts["needs_patch"],
            "description": "These tickets are accepted and have no patch.",
        },
        {
            "key": "needs_review",
            "queue": "Needs PR review",
            "count": queue_counts["needs_review"],
            "description": "These tickets have a patch and no requested changes.",
        },
        {
            "key": "waiting_on_author",
            "queue": "Waiting on author",
            "count": queue_counts["waiting_on_author"],
            "description": "The patch needs tests, documentation, or other changes.",
        },
        {
            "key": "ready_for_checkin",
            "queue": "Ready for checkin",
            "count": queue_counts["ready_for_checkin"],
            "description": "The patch is reviewed and ready to merge.",
        },
        {
            "key": "design_decision_needed",
            "queue": "Design decision needed",
            "count": queue_counts["design_decision_needed"],
            "description": "This ticket waits for a design decision.",
        },
        {
            "key": "someday_maybe",
            "queue": "Someday/Maybe",
            "count": queue_counts["someday_maybe"],
            "description": "These long-term ideas have no concrete plan yet.",
        },
    ]

    def calculate_egress_between(start: dt.date, end: dt.date) -> dict[str, int]:
        window = [item for item in closed_items if start <= item["modified"] <= end]
        return {
            "closed": len(window),
            "fixed": sum(1 for item in window if item["resolution"] == "fixed"),
            "closed_not_fixed": sum(
                1
                for item in window
                if item["resolution"] and item["resolution"] != "fixed"
            ),
            "closed_no_resolution": sum(1 for item in window if not item["resolution"]),
            "closed_with_patch": sum(1 for item in window if item["has_patch"]),
            "closed_without_patch": sum(1 for item in window if not item["has_patch"]),
        }

    def calculate_egress_window(days: int) -> dict[str, int]:
        return calculate_egress_between(calculate_window_start(today, days), today)

    egress_30 = calculate_egress_window(30)
    egress_90 = calculate_egress_window(90)
    previous_90_start, previous_90_end = calculate_previous_window(today, 90)
    egress_previous_90 = calculate_egress_between(previous_90_start, previous_90_end)

    summary = {
        "total": len(all_items),
        "open": len(open_items),
        "closed": closed_total,
        "fixed": len(fixed_items),
        "closed_not_fixed": sum(
            1
            for item in closed_items
            if item["resolution"] and item["resolution"] != "fixed"
        ),
        "closed_no_resolution": sum(
            1 for item in closed_items if not item["resolution"]
        ),
        "opened_30d": count_in_last_days(all_items, "created", today, 30),
        "closed_30d": count_in_last_days(closed_items, "modified", today, 30),
        "fixed_30d": egress_30["fixed"],
        "closed_not_fixed_30d": egress_30["closed_not_fixed"],
        "closed_no_resolution_30d": egress_30["closed_no_resolution"],
        "opened_90d": count_in_last_days(all_items, "created", today, 90),
        "closed_90d": count_in_last_days(closed_items, "modified", today, 90),
        "fixed_90d": egress_90["fixed"],
        "closed_not_fixed_90d": egress_90["closed_not_fixed"],
        "closed_no_resolution_90d": egress_90["closed_no_resolution"],
        "triage_queues": triage_queues,
        "closed_with_patch": closed_with_patch_total,
        "closed_without_patch": closed_without_patch_total,
        "closed_without_patch_share": round(
            closed_without_patch_total / closed_total, 4
        ),
        "closed_with_patch_90d": egress_90["closed_with_patch"],
        "closed_without_patch_90d": egress_90["closed_without_patch"],
        "closed_without_patch_share_90d": round(
            egress_90["closed_without_patch"] / egress_90["closed"], 4
        ),
        "closed_without_patch_previous_90d": egress_previous_90["closed_without_patch"],
        "closed_without_patch_share_previous_90d": round(
            egress_previous_90["closed_without_patch"] / egress_previous_90["closed"], 4
        ),
        "fixed_with_patch": sum(1 for item in fixed_items if item["has_patch"]),
        "fixed_without_patch": sum(1 for item in fixed_items if not item["has_patch"]),
        "open_new_feature": sum(
            1 for item in open_items if item["type"] == "New feature"
        ),
        "open_flags": {
            "has_patch": has_patch_open,
            "no_patch": len(open_items) - has_patch_open,
            "needs_better_patch": needs_better_patch,
            "needs_tests": needs_tests,
            "needs_docs": needs_docs,
            "easy_pickings": easy_open,
            "needs_attention": needs_attention,
        },
        "open_by_status": dict(
            collections.Counter(item["status"] or "unknown" for item in open_items)
        ),
        "open_by_type": dict(collections.Counter(item["type"] for item in open_items)),
        "open_by_stage": dict(
            collections.Counter(item["stage"] or "Unset" for item in open_items)
        ),
        "open_top_components": open_components,
        "open_top_keywords": open_keywords,
        "active_contributors": calculate_active_counts(events, today),
    }

    resolution_order = sorted(
        resolution_monthly, key=lambda name: -sum(resolution_monthly[name])
    )
    monthly = {
        "dates": months,
        "opened": opened,
        "closed": closed,
        "fixed": fixed,
        "closed_not_fixed": closed_not_fixed,
        "closed_no_resolution": closed_no_resolution,
        "open_total": open_total,
        "closed_with_patch": closed_with_patch,
        "closed_without_patch": closed_without_patch,
        "contributors": [len(group) for group in contributor_sets],
        "new_feature_opened": nf_opened,
        "new_feature_closed": nf_closed,
        "new_feature_open_total": nf_open_total,
    }
    daily = {
        "dates": days,
        "opened": daily_opened,
        "closed": daily_closed,
        "fixed": daily_fixed,
        "closed_not_fixed": daily_closed_not_fixed,
        "closed_no_resolution": daily_closed_no_resolution,
        "closed_with_patch": daily_closed_with_patch,
        "closed_without_patch": daily_closed_without_patch,
    }
    return {
        "summary": summary,
        "monthly": monthly,
        "daily": daily,
        "not_security": create_trac_not_security_data(
            open_items, closed_items, months, today
        ),
        "resolution_monthly": [
            {"resolution": name, "data": resolution_monthly[name]}
            for name in resolution_order
        ],
    }


def serialize_open_items(
    items: list[dict[str, typing.Any]],
) -> list[dict[str, typing.Any]]:
    open_items = [item for item in items if item["state"] == "open"]
    open_items.sort(key=lambda item: item["updated"], reverse=True)
    serialized: list[dict[str, typing.Any]] = []
    for item in open_items[:50]:
        url_prefix = "pull" if item["is_pull_request"] else "issues"
        serialized.append(
            {
                "number": item["number"],
                "title": item["title"],
                "url": f"https://github.com/{item['repository']}/{url_prefix}/{item['number']}",
                "created": format_date(item["created"]),
                "updated": format_date(item["updated"]),
                "labels": item["labels"],
                "is_pull_request": item["is_pull_request"],
                "author": item["author"],
                "comments": item["comments"],
            }
        )
    return serialized


def create_deps_data(
    repository_metadata: dict[str, typing.Any],
    items: list[dict[str, typing.Any]],
    stages: list[dict[str, typing.Any]],
    today: dt.date,
) -> dict[str, typing.Any]:
    open_items = [item for item in items if item["state"] == "open"]
    closed_items = [item for item in items if item["state"] == "closed"]
    return {
        "full_name": repository_metadata["full_name"],
        "name": repository_metadata["name"],
        "description": repository_metadata["description"] or "",
        "html_url": repository_metadata["html_url"],
        "stages": stages,
        "summary": {
            "open_issues": sum(1 for item in open_items if not item["is_pull_request"]),
            "open_pull_requests": sum(
                1 for item in open_items if item["is_pull_request"]
            ),
            "open_total": len(open_items),
            "closed_issues": sum(
                1 for item in closed_items if not item["is_pull_request"]
            ),
            "closed_pull_requests": sum(
                1 for item in closed_items if item["is_pull_request"]
            ),
            "opened_90d": count_in_last_days(items, "created", today, 90),
            "closed_90d": count_in_last_days(items, "closed", today, 90),
        },
        "open_items": serialize_open_items(items),
    }


def create_new_features_data(
    repository_metadata: dict[str, typing.Any],
    items: list[dict[str, typing.Any]],
    board: dict[str, typing.Any],
    today: dt.date,
) -> dict[str, typing.Any]:
    open_issues = [
        item
        for item in items
        if item["state"] == "open" and not item["is_pull_request"]
    ]
    all_issues = [item for item in items if not item["is_pull_request"]]
    oldest = min(item["created"] for item in open_issues)
    labels = collections.Counter(*item["labels"] for item in open_issues)
    top_labels = [name for name, _ in labels.most_common(8)]
    months = create_month_keys(min(item["created"] for item in all_issues), today)
    month_index = {key: index for index, key in enumerate(months)}
    label_series = []
    for label in top_labels:
        values = [0] * len(months)
        for item in all_issues:
            if label not in item["labels"]:
                continue
            start = month_index[format_month_key(item["created"])]
            end = (
                len(months)
                if not item.get("closed")
                else month_index[format_month_key(item["closed"])]
            )
            for index in range(start, end):
                values[index] += 1
        label_series.append({"name": label, "data": values})
    statuses = board["statuses"]
    return {
        "full_name": repository_metadata["full_name"],
        "name": repository_metadata["name"],
        "description": repository_metadata["description"] or "",
        "html_url": repository_metadata["html_url"],
        "board": {
            "title": board["title"],
            "url": board["url"],
            "total": board["total"],
            "open": sum(
                status["count"] for status in statuses if status["name"] != "Done"
            ),
            "done": sum(
                status["count"] for status in statuses if status["name"] == "Done"
            ),
            "statuses": statuses,
        },
        "summary": {
            "open_issues": len(open_issues),
            "oldest_open": format_date(oldest),
            "oldest_open_days": (today - oldest).days,
            "opened_90d": count_in_last_days(all_issues, "created", today, 90),
            "closed_90d": count_in_last_days(all_issues, "closed", today, 90),
            "opened_previous_90d": count_in_date_range(
                all_issues, "created", *calculate_previous_window(today, 90)
            ),
            "closed_previous_90d": count_in_date_range(
                all_issues, "closed", *calculate_previous_window(today, 90)
            ),
        },
        "labels": [
            {"name": name, "count": count} for name, count in labels.most_common()
        ],
        "label_monthly": {"dates": months, "series": label_series},
        "open_items": serialize_open_items(open_issues),
    }


def fetch_new_features_board() -> dict[str, typing.Any]:
    raw, _ = send_http_request(NEW_FEATURES_BOARD_URL)
    match = BOARD_JSON_PATTERN.search(raw.decode("utf-8"))
    payload = json.loads(match.group(1))
    statuses = []
    for group in payload["groups"]["nodes"]:
        description = " ".join(
            (group["groupMetadata"].get("description") or "").replace("**", "").split()
        )
        statuses.append(
            {
                "name": group["groupValue"],
                "count": group["totalCount"]["value"],
                "description": description,
            }
        )
    return {
        "title": "New Features",
        "url": NEW_FEATURES_BOARD_CANONICAL_URL,
        "total": payload["totalCount"]["value"],
        "statuses": statuses,
    }


def fetch_deps_stages(client: GitHubClient) -> list[dict[str, typing.Any]]:
    stages: list[dict[str, typing.Any]] = []
    for stage in DEP_STAGES:
        data, _ = client.request(
            f"{GITHUB_API}/repos/django/deps/contents/{stage}?ref=main"
        )
        count = sum(
            1
            for entry in data
            if entry["type"] == "file"
            and not entry["name"].lower().startswith("readme")
        )
        stages.append({"stage": stage, "count": count})
    return stages


def html_to_text(raw: str) -> str:
    text = re.sub(
        r"<(script|style)[^>]*>.*?</\1>",
        " ",
        raw,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;])", r"\1", text)
    return text.strip()


def parse_currency_amount(value: str) -> float:
    return round(float(value.replace(",", "")), 2)


def fetch_dsf_fundraising_status(today: dt.date) -> dict[str, typing.Any]:
    raw, _ = send_http_request(DSF_FUNDRAISING_URL)
    match = DSF_FUNDRAISING_PATTERN.search(html_to_text(raw.decode("utf-8")))
    if not match:
        raise FundingDataError
    progress_percent = int(match.group(1))
    donated_amount = parse_currency_amount(match.group(2))
    goal_amount = parse_currency_amount(match.group(3))
    goal_year = int(match.group(4))
    return {
        "goal_year": goal_year,
        "goal_amount": goal_amount,
        "donated_amount": donated_amount,
        "progress_percent": progress_percent,
        "remaining_amount": round(max(0, goal_amount - donated_amount), 2),
        "days_remaining": max(0, (dt.date(goal_year, 12, 31) - today).days),
    }


def fetch_dsf_annual_report_2024() -> dict[str, typing.Any]:
    raw, _ = send_http_request(DSF_ANNUAL_REPORT_2024_URL)
    match = DSF_ANNUAL_REPORT_PATTERN.search(html_to_text(raw.decode("utf-8")))
    if not match:
        raise FundingDataError
    budget, corporate, individual, wages, grants, fees, surplus = (
        parse_currency_amount(value) for value in match.groups()
    )
    return {
        "year": 2024,
        "budget": budget,
        "corporate": corporate,
        "individual": individual,
        "other": round(budget - corporate - individual, 2),
        "wages": wages,
        "grants": grants,
        "fees": fees,
        "surplus": surplus,
    }


def fetch_dsf_filings() -> list[dict[str, typing.Any]]:
    raw, _ = send_http_request(
        DSF_FILINGS_URL,
        headers={"Accept": "application/json"},
    )
    payload = json.loads(raw.decode("utf-8"))
    filings = []
    for filing in payload.get("filings_with_data", []):
        year = filing.get("tax_prd_yr")
        if not isinstance(year, int):
            continue
        filings.append(
            {
                "year": year,
                "form_type": "990" if filing.get("formtype") == 0 else "990-EZ",
                "revenue": filing.get("totrevenue") or 0,
                "expenses": filing.get("totfuncexpns") or 0,
                "assets": filing.get("totassetsend") or 0,
                "contributions": filing.get("totcntrbgfts"),
                "investment_income": filing.get("invstmntinc"),
            }
        )
    if not filings:
        raise FundingDataError
    filings.sort(key=lambda filing: filing["year"])
    return filings


def calculate_previous_month_end(value: dt.date) -> dt.date:
    return value.replace(day=1) - dt.timedelta(days=1)


def create_month_end_balances(
    meeting_balances: dict[str, float],
) -> list[dict[str, typing.Any]]:
    """
    Date treasurer balances at the month end they report.

    Each board meeting reports the balance at the end of the previous month.
    January minutes match the prior year-end assets on Form 990. When two
    meetings report the same month end, the later meeting wins.
    """
    balances: dict[str, dict[str, typing.Any]] = {}
    for meeting_date, balance in sorted(meeting_balances.items()):
        month_end = calculate_previous_month_end(dt.date.fromisoformat(meeting_date))
        balances[format_date(month_end)] = {
            "date": format_date(month_end),
            "meeting_date": meeting_date,
            "balance": balance,
        }
    return [balances[date] for date in sorted(balances)]


def fetch_dsf_board_minutes() -> dict[str, typing.Any]:
    raw, _ = send_http_request(DSF_MINUTES_ARCHIVE_URL)
    balances: dict[str, float] = {}
    fundraising: dict[int, float] = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:*") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            extracted = archive.extractfile(member)
            if extracted is None:
                continue
            text = extracted.read().decode("utf-8", "replace")
            for match in DSF_MINUTES_FUNDRAISING_RESULT_PATTERN.finditer(text):
                fundraising[int(match.group(1))] = round(
                    float(match.group(2).replace(",", "")) * 1000, 2
                )
            file_match = DSF_MINUTES_FILE_PATTERN.search(member.name)
            if not file_match:
                continue
            balance_match = DSF_MINUTES_BALANCE_PATTERN.search(text)
            if not balance_match:
                continue
            balances[file_match.group(2)] = parse_currency_amount(
                balance_match.group(1)
            )
    if not balances:
        raise FundingDataError
    return {
        "balances": create_month_end_balances(balances),
        "fundraising_history": [
            {"year": year, "raised": amount}
            for year, amount in sorted(fundraising.items())
        ],
    }


def count_github_sponsors(
    nodes: list[dict[str, typing.Any] | None],
) -> tuple[int, int, int]:
    individual_sponsors = 0
    organization_sponsors = 0
    anonymous_sponsors = 0
    for node in nodes:
        if node is None:
            anonymous_sponsors += 1
            continue
        match node.get("privacyLevel"):
            case "PRIVATE":
                anonymous_sponsors += 1
            case "PUBLIC":
                match (node.get("sponsorEntity") or {}).get("__typename"):
                    case "User":
                        individual_sponsors += 1
                    case "Organization":
                        organization_sponsors += 1
                    case _:
                        raise FundingDataError
            case _:
                raise FundingDataError
    return individual_sponsors, organization_sponsors, anonymous_sponsors


def fetch_github_sponsor_breakdown(
    client: GitHubClient,
    handle: str,
    connection: dict[str, typing.Any],
) -> tuple[int, int, int]:
    individual_sponsors = 0
    organization_sponsors = 0
    anonymous_sponsors = 0
    seen_cursors: set[str] = set()
    while True:
        (
            page_individual_sponsors,
            page_organization_sponsors,
            page_anonymous_sponsors,
        ) = count_github_sponsors(connection["nodes"])
        individual_sponsors += page_individual_sponsors
        organization_sponsors += page_organization_sponsors
        anonymous_sponsors += page_anonymous_sponsors
        page_info = connection["pageInfo"]
        if not page_info["hasNextPage"]:
            break
        cursor = page_info["endCursor"]
        if not cursor or cursor in seen_cursors:
            raise FundingDataError
        seen_cursors.add(cursor)
        data = client.graphql(
            SPONSOR_ACCOUNT_MORE_QUERY, {"login": handle, "cursor": cursor}
        )
        account = data.get("user") or data.get("organization")
        if not account:
            raise FundingDataError
        connection = account["active"]
    return individual_sponsors, organization_sponsors, anonymous_sponsors


def fetch_github_sponsor_account(
    client: GitHubClient, handle: str
) -> dict[str, typing.Any] | None:
    data = client.graphql(SPONSOR_ACCOUNT_QUERY, {"login": handle})
    account = data.get("user") or data.get("organization")
    if not account:
        return None
    active = account["active"]
    current_sponsors = active["totalCount"]
    individual_sponsors, organization_sponsors, anonymous_sponsors = (
        fetch_github_sponsor_breakdown(client, handle, active)
    )
    if current_sponsors != (
        individual_sponsors + organization_sponsors + anonymous_sponsors
    ):
        raise FundingDataError
    past_sponsors = account["all"]["totalCount"] - current_sponsors
    if past_sponsors < 0:
        raise FundingDataError
    listing = account.get("sponsorsListing") or {}
    goal = listing.get("activeGoal") or {}
    goal_percent = None
    monthly_goal = None
    if goal.get("kind") == "MONTHLY_SPONSORSHIP_AMOUNT":
        goal_percent = int(goal["percentComplete"])
        monthly_goal = float(goal["targetValue"])
    return {
        "handle": handle,
        "url": f"{GITHUB_SPONSORS_BASE_URL}{handle}",
        "current_sponsors": current_sponsors,
        "past_sponsors": past_sponsors,
        "individual_sponsors": individual_sponsors,
        "organization_sponsors": organization_sponsors,
        "anonymous_sponsors": anonymous_sponsors,
        "goal_percent": goal_percent,
        "monthly_goal": monthly_goal,
    }


def parse_funding_config_github_handles(text: str) -> list[str]:
    handles: list[str] = []
    in_github = False
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        match = FUNDING_CONFIG_GITHUB_LINE_PATTERN.match(stripped)
        if match:
            value = match.group(1).strip()
            in_github = not value
            if value.startswith("[") and value.endswith("]"):
                items = value[1:-1].split(",")
            else:
                items = [value]
            for item in items:
                handle = item.strip().strip("\"'")
                if handle and handle not in handles:
                    handles.append(handle)
            continue
        if in_github:
            if stripped.startswith("-"):
                handle = stripped[1:].strip().strip("\"'")
                if handle and handle not in handles:
                    handles.append(handle)
            else:
                in_github = False
    return handles


def fetch_funding_config_github_handles(repository: str) -> list[str]:
    owner = repository.split("/", 1)[0]
    funding_repositories = [repository]
    account_repository = f"{owner}/.github"
    if account_repository != repository:
        funding_repositories.append(account_repository)
    for funding_repository in funding_repositories:
        url = f"{GITHUB_RAW_BASE_URL}/{funding_repository}/HEAD/.github/FUNDING.yml"
        try:
            raw, _ = send_http_request(url)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise
        return parse_funding_config_github_handles(raw.decode("utf-8", "replace"))
    return []


def fetch_active_contributors(
    client: GitHubClient,
    repository: str,
    since: str,
) -> int:
    contributors: set[tuple[str, str]] = set()
    page = 1
    while True:
        data, _ = client.request(
            f"{GITHUB_API}/repos/{repository}/commits?since={urllib.parse.quote(since)}&per_page=100&page={page}"
        )
        if not isinstance(data, list) or not data:
            break
        for commit in data:
            author = commit.get("author")
            if author:
                login = author.get("login") or ""
                if author.get("type") == "Bot" or login.endswith("[bot]"):
                    continue
                contributors.add(("github", login))
                continue
            info = (commit.get("commit") or {}).get("author") or {}
            name = info.get("name") or ""
            email = (info.get("email") or "").lower()
            if "bot" in name.lower() or "bot@" in email:
                continue
            contributors.add(("email", email or name))
        if len(data) < 100:
            break
        page += 1
    return len(contributors)


def normalize_project_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip()).lower()


def parse_bigquery_project_url(value: typing.Any) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if stripped.startswith(("http://", "https://")):
        return stripped
    _, separator, url = stripped.partition(",")
    if not separator:
        return None
    url = url.strip()
    return url if url.startswith(("http://", "https://")) else None


def create_pypi_project_metadata(
    classifiers: Iterable[str] | None,
    urls: Iterable[typing.Any],
) -> dict[str, typing.Any]:
    repository = None
    sponsor_handles: list[str] = []
    for url in urls:
        if not isinstance(url, str):
            continue
        stripped = url.strip()
        sponsor_match = GITHUB_SPONSORS_PROFILE_PATTERN.match(stripped)
        if sponsor_match:
            handle = sponsor_match.group(1)
            if handle not in sponsor_handles:
                sponsor_handles.append(handle)
            continue
        if repository:
            continue
        match = GITHUB_REPOSITORY_PATTERN.match(stripped)
        if not match or match.group(1).lower() in GITHUB_NON_REPOSITORY_OWNERS:
            continue
        repository = f"{match.group(1)}/{match.group(2).removesuffix('.git')}"
    return {
        "classifiers": list(classifiers or []),
        "repository": repository,
        "github_sponsor_handles": sponsor_handles,
    }


def fetch_pypi_project_metadata(name: str) -> dict[str, typing.Any]:
    raw, _ = send_http_request(
        PYPI_PROJECT_URL_TEMPLATE.format(name=urllib.parse.quote(name)),
        headers={"Accept": "application/json"},
    )
    payload = json.loads(raw.decode("utf-8"))
    info = payload.get("info") or {}
    urls = list((info.get("project_urls") or {}).values())
    urls.append(info.get("home_page"))
    return create_pypi_project_metadata(info.get("classifiers"), urls)


def fetch_top_pypi_packages() -> dict[str, typing.Any]:
    raw, _ = send_http_request(
        TOP_PYPI_PACKAGES_URL,
        headers={"Accept": "application/json"},
    )
    payload = json.loads(raw.decode("utf-8"))
    rows = payload.get("rows")
    last_update = payload.get("last_update")
    if not isinstance(rows, list) or not isinstance(last_update, str):
        raise FundingDataError
    try:
        updated_at = dt.datetime.strptime(last_update, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=dt.UTC
        )
    except ValueError as exc:
        raise FundingDataError from exc
    items = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("project")
        downloads = row.get("download_count")
        if not isinstance(name, str) or not isinstance(downloads, int):
            continue
        normalized = normalize_project_name(name)
        if (
            not normalized
            or downloads <= CRITICAL_PROJECT_MINIMUM_DOWNLOADS
            or normalized in CRITICAL_PROJECT_EXCLUDED_NAMES
        ):
            continue
        items.append({"name": normalized, "downloads": downloads})
    if not items:
        raise FundingDataError
    items.sort(key=lambda item: (-item["downloads"], item["name"]))
    return {"as_of": format_timestamp(updated_at), "items": items}


def create_bigquery_client() -> bigquery.Client:
    credentials_json = os.environ.get(BIGQUERY_CREDENTIALS_ENVIRONMENT_VARIABLE)
    if not credentials_json:
        return bigquery.Client()
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(credentials_json)
    )
    return bigquery.Client(
        credentials=credentials,
        project=credentials.project_id,
    )


def fetch_bigquery_pypi_metadata(
    names: list[str],
) -> dict[str, dict[str, typing.Any]]:
    if not names:
        return {}
    client = create_bigquery_client()
    query = """
        WITH ranked AS (
          SELECT
            LOWER(REGEXP_REPLACE(name, '[-_.]+', '-')) AS project,
            classifiers,
            home_page,
            project_urls,
            ROW_NUMBER() OVER (
              PARTITION BY LOWER(REGEXP_REPLACE(name, '[-_.]+', '-'))
              ORDER BY upload_time DESC
            ) AS row_rank
          FROM `bigquery-public-data.pypi.distribution_metadata`
          WHERE LOWER(REGEXP_REPLACE(name, '[-_.]+', '-')) IN UNNEST(@names)
        )
        SELECT project, classifiers, home_page, project_urls
        FROM ranked
        WHERE row_rank = 1
    """
    job_config = bigquery.QueryJobConfig(
        query_parameters=[bigquery.ArrayQueryParameter("names", "STRING", names)]
    )
    metadata: dict[str, dict[str, typing.Any]] = {}
    for row in client.query(query, job_config=job_config).result():
        project = row["project"]
        if not isinstance(project, str) or not project:
            continue
        urls = [
            url
            for value in (row["project_urls"] or [])
            if (url := parse_bigquery_project_url(value)) is not None
        ]
        urls.append(row["home_page"])
        metadata[project] = create_pypi_project_metadata(row["classifiers"], urls)
    return metadata


def fetch_critical_pypi_metadata(
    names: list[str],
    cache_directory: Path,
    now: dt.datetime,
) -> dict[str, dict[str, typing.Any]]:
    cache_path = cache_directory / CRITICAL_PYPI_CACHE_FILENAME
    cached = read_gzip_json(cache_path)
    if (
        isinstance(cached, dict)
        and cached.get("version") == CRITICAL_PYPI_CACHE_VERSION
    ):
        projects = cached.get("projects")
        queried_at = parse_timestamp(cached.get("queried_at"))
        if (
            isinstance(projects, dict)
            and queried_at is not None
            and now - queried_at < CACHE_FULL_RECONCILE_INTERVAL
            and all(name in projects for name in names)
        ):
            return {name: projects[name] for name in names}
    metadata = fetch_bigquery_pypi_metadata(names)
    missing = [name for name in names if name not in metadata]
    if len(missing) > CRITICAL_PYPI_FALLBACK_LIMIT:
        raise FundingDataError
    for name in missing:
        metadata[name] = fetch_pypi_project_metadata(name)
    write_gzip_json(
        cache_path,
        {
            "version": CRITICAL_PYPI_CACHE_VERSION,
            "queried_at": format_timestamp(now),
            "projects": metadata,
        },
    )
    return metadata


def is_django_classifier_package(classifiers: Iterable[str]) -> bool:
    return any(
        isinstance(classifier, str) and classifier.startswith("Framework :: Django")
        for classifier in classifiers
    )


def create_github_sponsor_summary(
    accounts: list[dict[str, typing.Any]],
) -> dict[str, typing.Any] | None:
    if not accounts:
        return None
    individual = sum(account["individual_sponsors"] for account in accounts)
    organization = sum(account["organization_sponsors"] for account in accounts)
    anonymous = sum(account["anonymous_sponsors"] for account in accounts)
    classified = individual + organization
    return {
        "current_sponsors": sum(account["current_sponsors"] for account in accounts),
        "individual_sponsors": individual,
        "organization_sponsors": organization,
        "anonymous_sponsors": anonymous,
        "organization_share_ratio": round(organization / classified, 3)
        if classified
        else None,
        "accounts": accounts,
    }


def is_django_organization_repository(repository: str | None) -> bool:
    if not repository:
        return False
    owner, _, _ = repository.partition("/")
    return owner.lower() == DJANGO_ORGANIZATION


def fetch_critical_project_sponsor_handles(
    overrides: dict[str, typing.Any],
    pypi_metadata: dict[str, typing.Any],
    repository: str | None,
) -> list[str]:
    sponsor_handles: list[str] = []
    override_handle = overrides.get("github_sponsor_handle")
    if override_handle:
        sponsor_handles.append(override_handle)
    if repository:
        for handle in fetch_funding_config_github_handles(repository):
            if handle not in sponsor_handles:
                sponsor_handles.append(handle)
    for handle in pypi_metadata["github_sponsor_handles"]:
        if handle not in sponsor_handles:
            sponsor_handles.append(handle)
    return sponsor_handles


def fetch_critical_projects(
    client: GitHubClient,
    now: dt.datetime,
    cache_directory: Path,
) -> dict[str, typing.Any]:
    packages = fetch_top_pypi_packages()
    metadata = fetch_critical_pypi_metadata(
        [package["name"] for package in packages["items"]],
        cache_directory,
        now,
    )
    since = format_timestamp(
        now - dt.timedelta(days=CRITICAL_PROJECT_ACTIVE_CONTRIBUTOR_DAYS)
    )
    sponsor_accounts: dict[str, dict[str, typing.Any] | None] = {}
    rows = []
    for package in packages["items"]:
        name = package["name"]
        project_metadata = metadata.get(name)
        if not project_metadata or not is_django_classifier_package(
            project_metadata["classifiers"]
        ):
            continue
        overrides = CRITICAL_PROJECT_OVERRIDES.get(name, {})
        repository = overrides.get("repository") or project_metadata["repository"]
        if is_django_organization_repository(repository):
            continue
        handles = fetch_critical_project_sponsor_handles(
            overrides, project_metadata, repository
        )
        accounts = []
        for handle in handles:
            if handle not in sponsor_accounts:
                sponsor_accounts[handle] = fetch_github_sponsor_account(client, handle)
            account = sponsor_accounts[handle]
            if account:
                accounts.append(account)
        rows.append(
            {
                "name": name,
                "label": overrides.get("label", name),
                "repository": repository,
                "monthly_downloads": package["downloads"],
                "active_contributors": (
                    fetch_active_contributors(client, repository, since)
                    if repository
                    else 0
                ),
                "github_sponsor_summary": create_github_sponsor_summary(accounts),
            }
        )

    active_accounts = {
        handle: account
        for handle, account in sponsor_accounts.items()
        if account and account["current_sponsors"] > 0
    }
    rows_with_sponsors = [
        row
        for row in rows
        if row["github_sponsor_summary"]
        and row["github_sponsor_summary"]["current_sponsors"] > 0
    ]
    summary = {
        "critical_project_count": len(rows),
        "projects_with_public_sponsors": len(rows_with_sponsors),
        "projects_with_no_public_sponsors": len(rows) - len(rows_with_sponsors),
        "github_sponsor_account_count": len(active_accounts),
        "github_sponsor_count": sum(
            account["current_sponsors"] for account in active_accounts.values()
        ),
        "github_individual_sponsor_count": sum(
            account["individual_sponsors"] for account in active_accounts.values()
        ),
        "github_organization_sponsor_count": sum(
            account["organization_sponsors"] for account in active_accounts.values()
        ),
        "github_anonymous_sponsor_count": sum(
            account["anonymous_sponsors"] for account in active_accounts.values()
        ),
    }
    return {
        "downloads_as_of": packages["as_of"],
        "minimum_monthly_downloads": CRITICAL_PROJECT_MINIMUM_DOWNLOADS,
        "timeframe_days": CRITICAL_PROJECT_ACTIVE_CONTRIBUTOR_DAYS,
        "summary": summary,
        "projects": rows,
    }


def write_json(path: Path, payload: typing.Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    token = os.environ["GITHUB_TOKEN"]
    now = dt.datetime.now(dt.UTC)
    today = now.date()
    generated_at = format_timestamp(now)
    repository_root = Path(__file__).resolve().parent.parent
    output_dir = repository_root / "site" / "data"
    cache_directory = get_cache_directory()
    client = GitHubClient(token)
    with CacheLock(cache_directory):
        cache_state = get_cache_state(cache_directory)
        source_states = cache_state.get("sources", {})

        log("Collecting project contributors...")
        contributors_payload = create_contributors_data(
            repository_root,
            client,
            generated_at,
        )
        log(f"  Project contributors: {len(contributors_payload['contributors'])}")

        log("Fetching django organization repositories...")
        repositories = fetch_organization_repositories(client)

        items_by_repository, items_source_state, items_cache_payload = (
            synchronize_github_items(
                client,
                repositories,
                cache_directory,
                source_states.get(GITHUB_ITEMS_SOURCE),
                now,
            )
        )

        log("Fetching Django release tags...")
        releases = fetch_django_releases(client)

        log("Updating django/django code history...")
        code_half_life, contributor_tenure, code_history_cache_payload = (
            fetch_code_history(cache_directory, generated_at)
        )
        log(
            "  django/django code history: "
            f"{len(code_half_life['versions'])} feature releases, "
            f"{contributor_tenure['summary']['total_contributor_count']} contributors"
        )

        scatter_cutoff = today - dt.timedelta(days=730)
        log("Fetching django/django PR metrics...")
        pull_request_metrics = fetch_pull_request_metrics(client, scatter_cutoff)

        reviews_cutoff = today - dt.timedelta(days=5 * 365)
        reviews_stats, reviews_source_state, reviews_cache_payload = (
            synchronize_github_reviews(
                client,
                cache_directory,
                source_states.get(GITHUB_REVIEWS_SOURCE),
                reviews_cutoff,
                today,
                now,
            )
        )
        log(f"  django/django reviews: {reviews_stats['summary']['total']} reviews")

        log("Fetching new feature board and DEP stages...")
        board = fetch_new_features_board()
        deps_stages = fetch_deps_stages(client)

        log("Fetching funding data...")
        dsf_fundraising = fetch_dsf_fundraising_status(today)
        dsf_annual_report = fetch_dsf_annual_report_2024()
        dsf_filings = fetch_dsf_filings()
        dsf_minutes = fetch_dsf_board_minutes()
        dsf_balance_history = dsf_minutes["balances"]
        dsf_fundraising_history = dsf_minutes["fundraising_history"]
        dsf_sponsor_account = fetch_github_sponsor_account(client, "django")
        critical_projects = fetch_critical_projects(client, now, cache_directory)
        log(
            "  Funding: "
            f"{len(dsf_filings)} DSF filings, "
            f"{len(dsf_balance_history)} DSF balances, "
            f"{critical_projects['summary']['critical_project_count']} critical projects"
        )

        log("Fetching Trac tickets...")
        open_rows = fetch_trac_rows("!closed", TRAC_OPEN_COLUMNS)
        closed_rows = fetch_trac_rows("closed", TRAC_CLOSED_COLUMNS)
        log(f"  Trac: {len(open_rows)} open, {len(closed_rows)} closed tickets")

        log("Fetching Django security advisories...")
        cve_advisories = OsvAdvisory.merge(OsvAdvisory.fetch())
        log(f"  Security: {len(cve_advisories)} CVE advisories")

        all_items = [*items for items in items_by_repository.values()]
        django_items = items_by_repository["django/django"]
        other_items = [
            item for item in all_items if item["repository"] != "django/django"
        ]

        org_stats = aggregate_github_items(all_items, today)
        other_stats = aggregate_github_items(other_items, today)
        django_stats = aggregate_github_items(django_items, today)
        ai_stats = create_ai_stats(django_items, today)
        repositories_by_name = {
            repository["full_name"]: repository for repository in repositories
        }
        proposals = {
            "django/deps": create_deps_data(
                repositories_by_name["django/deps"],
                items_by_repository["django/deps"],
                deps_stages,
                today,
            ),
            "django/new-features": create_new_features_data(
                repositories_by_name["django/new-features"],
                items_by_repository["django/new-features"],
                board,
                today,
            ),
        }
        trac_data = create_trac_data(open_rows, closed_rows, today)
        trac_not_security = trac_data.pop("not_security")
        security_payload = {
            "generated_at": generated_at,
            "cves": OsvAdvisory.summarize(cve_advisories, today),
            "trac_not_security": trac_not_security,
        }
        scatter_points = create_ticket_age_scatter(
            closed_rows, pull_request_metrics, scatter_cutoff, today
        )
        fellowship_data = create_fellowship_data(
            open_rows,
            closed_rows,
            reviews_stats,
            security_payload,
            reviews_cutoff,
            today,
        )
        log(
            "  Django Fellowship: "
            f"{fellowship_data['summary']['current_fellows']} current, "
            f"{fellowship_data['summary']['totals']['work_items']} work items"
        )

        github_payload = {
            "generated_at": generated_at,
            "org": {
                "summary": org_stats["summary"],
                "monthly": org_stats["monthly"],
                "daily": org_stats["daily"],
                "other": {
                    "summary": other_stats["summary"],
                    "monthly": other_stats["monthly"],
                },
            },
            "django": {
                "summary": django_stats["summary"],
                "monthly": django_stats["monthly"],
                "daily": django_stats["daily"],
                "ai": ai_stats,
                "reviews": reviews_stats,
            },
        }
        events_payload = {
            "generated_at": generated_at,
            "releases": releases,
        }
        metadata_payload = {
            "generated_at": generated_at,
            "generated_date": format_date(today),
            "schedule": "0 * * * *",
            "timezone": "UTC",
            "sources": {
                "github_organization": DJANGO_ORGANIZATION,
                "repositories": len(repositories),
                "github_items": len(all_items),
                "trac_open": len(open_rows),
                "trac_closed": len(closed_rows),
                "trac_tickets": len(open_rows) + len(closed_rows),
                "trac_not_security_tickets": trac_not_security["summary"]["total"],
                "cve_advisories": len(cve_advisories),
                "releases": len(releases),
                "new_feature_board_items": board["total"],
                "dep_documents": sum(stage["count"] for stage in deps_stages),
                "scatter_points": len(scatter_points),
                "reviews": reviews_stats["summary"]["total"],
                "fellowship_work_items": fellowship_data["summary"]["totals"][
                    "work_items"
                ],
                "code_half_life_releases": len(code_half_life["versions"]),
                "contributor_tenure_contributor_count": contributor_tenure["summary"][
                    "total_contributor_count"
                ],
                "dsf_filings": len(dsf_filings),
                "dsf_balance_points": len(dsf_balance_history),
                "critical_projects": critical_projects["summary"][
                    "critical_project_count"
                ],
                "project_contributors": len(contributors_payload["contributors"]),
            },
        }

        write_json(output_dir / "contributors.json", contributors_payload)
        write_json(output_dir / "github.json", github_payload)
        write_json(
            output_dir / "fellowship.json",
            {"generated_at": generated_at, **fellowship_data},
        )
        write_json(output_dir / "trac.json", trac_data)
        write_json(output_dir / "security.json", security_payload)
        write_json(output_dir / "events.json", events_payload)
        write_json(
            output_dir / "proposals.json",
            {"generated_at": generated_at, "repositories": proposals},
        )
        write_json(
            output_dir / "scatter.json",
            {"generated_at": generated_at, "points": scatter_points},
        )
        write_json(output_dir / "code_half_life.json", code_half_life)
        write_json(output_dir / "contributor_tenure.json", contributor_tenure)
        write_json(
            output_dir / "funding.json",
            {
                "generated_at": generated_at,
                "dsf": {
                    "fundraising": dsf_fundraising,
                    "annual_report": dsf_annual_report,
                    "filings": dsf_filings,
                    "fundraising_history": dsf_fundraising_history,
                    "balance_history": dsf_balance_history,
                    "latest_balance": dsf_balance_history[-1],
                },
                "github_sponsor_account": dsf_sponsor_account,
                "critical_projects": critical_projects,
            },
        )
        write_json(output_dir / "meta.json", metadata_payload)

        write_gzip_json(
            cache_directory / GITHUB_ITEMS_CACHE_FILENAME, items_cache_payload
        )
        write_gzip_json(
            cache_directory / GITHUB_REVIEWS_CACHE_FILENAME, reviews_cache_payload
        )
        write_gzip_json(
            cache_directory / CODE_HISTORY_STATE_FILENAME,
            code_history_cache_payload,
        )
        write_cache_state(
            cache_directory,
            {
                "sources": {
                    **source_states,
                    GITHUB_ITEMS_SOURCE: items_source_state,
                    GITHUB_REVIEWS_SOURCE: reviews_source_state,
                }
            },
        )
        log(f"Wrote dashboard data to {output_dir}")
        log(f"Saved dashboard cache to {cache_directory}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
