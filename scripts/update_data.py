#!/usr/bin/env python3
"""Fetch Django community data and write static dashboard JSON files."""

from __future__ import annotations

import collections
import csv
import datetime as dt
import gzip
import io
import json
import os
import re
import sys
import time
import typing
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ORG = "django"
GITHUB_API = "https://api.github.com"
GITHUB_GRAPHQL = "https://api.github.com/graphql"
TRAC_BASE = "https://code.djangoproject.com"
USER_AGENT = "django.health-dashboard/1.0 (+https://github.com/codingjoe/django.health)"
RELEASE_URL = "https://github.com/django/django/tree/{version}"
NEW_FEATURES_BOARD_URL = "https://github.com/orgs/django/projects/24/views/1"
NEW_FEATURES_BOARD_CANONICAL = "https://github.com/orgs/django/projects/24"
BOARD_JSON_RE = re.compile(
    r'<script type="application/json" id="memex-paginated-items-data">(.*?)</script>',
    re.DOTALL,
)
DEP_STAGES = ("final", "accepted", "draft", "rejected", "superseded", "withdrawn")

AI_USED_RE = re.compile(
    r"^[ \t]*[-*]\s*\[[xX]\]\s*\*\*if ai tools were used\*\*",
    re.MULTILINE | re.IGNORECASE,
)
AI_NOT_USED_RE = re.compile(
    r"^[ \t]*[-*]\s*\[[xX]\]\s*\*\*no ai tools were used\*\*",
    re.MULTILINE | re.IGNORECASE,
)
AI_LABEL_RE = re.compile(
    r"^(ai|ai[-_ ]assisted|ai[-_ ]generated|ai[-_ ]authored|copilot|llm)$",
    re.IGNORECASE,
)
VERSION_RE = re.compile(r"^(\d+)\.(\d+)(?:\.(\d+))?((?:a|b|rc)\d+)?$")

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
TRAC_CLOSED_COLUMNS = TRAC_COMMON_COLUMNS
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

PR_METRICS_QUERY = """
query($cursor: String) {
  repository(owner: "django", name: "django") {
    pullRequests(first: 100, after: $cursor, orderBy: {field: CREATED_AT, direction: DESC}) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        number
        title
        additions
        deletions
        changedFiles
        mergedAt
        createdAt
        author {
          login
        }
      }
    }
  }
}
"""

ORG_MEMBERS_QUERY = """
query($cursor: String) {
  organization(login: "django") {
    membersWithRole(first: 100, after: $cursor) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        login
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

TYPE_NORMALIZATION = {
    "bug": "Bug",
    "defect": "Bug",
    "bug / defect": "Bug",
    "new feature": "New feature",
    "enhancement": "New feature",
    "cleanup/optimization": "Cleanup/optimization",
    "task": "Cleanup/optimization",
    "uncategorized": "Uncategorized",
    "": "Uncategorized",
}

INVALID_PEOPLE = {"", "nobody", "anonymous", "none", "(none)"}


class GraphQLRequestError(RuntimeError):
    pass


def http_request(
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
    return {rel: url for url, rel in re.findall(r'<([^>]+)>;\s*rel="([^"]+)"', value)}


def without_page_param(url: str) -> str:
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
        raw, response_headers = http_request(url, headers=headers, data=body)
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


def format_date(value: dt.date) -> str:
    return value.isoformat()


def month_key(value: dt.date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def month_keys(start: dt.date, end: dt.date) -> list[str]:
    keys: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year += 1
            month = 1
    return keys


def day_keys(end: dt.date, days: int = 365) -> list[str]:
    start = end - dt.timedelta(days=days - 1)
    return [(start + dt.timedelta(days=offset)).isoformat() for offset in range(days)]


def window_start(today: dt.date, days: int) -> dt.date:
    return today - dt.timedelta(days=days - 1)


def is_bot(login: str | None) -> bool:
    if not login:
        return True
    lower = login.lower()
    if lower.endswith("[bot]"):
        return True
    return lower in {
        "copilot-pull-request-reviewer",
        "dependabot",
        "github-actions",
        "renovate",
        "web-flow",
    }


def classify_ai(body: str | None, labels: Iterable[str] = ()) -> str:
    for label in labels:
        if AI_LABEL_RE.match(label.strip()):
            return "used"
    text = body or ""
    if AI_USED_RE.search(text):
        return "used"
    if AI_NOT_USED_RE.search(text):
        return "not_used"
    return "unknown"


def normalize_trac_type(value: str | None) -> str:
    raw = (value or "").strip()
    return TYPE_NORMALIZATION.get(raw.lower(), raw or "Uncategorized")


def clean_person(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if cleaned.lower() in INVALID_PEOPLE:
        return None
    return cleaned


def parse_trac_datetime(value: str) -> dt.datetime:
    return dt.datetime.strptime(value.strip(), "%b %d, %Y, %I:%M:%S %p")


def parse_trac_date(value: str) -> dt.date:
    return parse_trac_datetime(value).date()


def bool_flag(value: typing.Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip() == "1"


def parse_github_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    return dt.date.fromisoformat(value[:10])


def compact_github_item(
    repo: str, item: dict[str, typing.Any]
) -> dict[str, typing.Any]:
    is_pr = "pull_request" in item
    labels = [label["name"] for label in item["labels"]]
    return {
        "repo": repo,
        "number": item["number"],
        "is_pr": is_pr,
        "state": item["state"],
        "state_reason": item["state_reason"],
        "created": parse_github_date(item["created_at"]),
        "closed": parse_github_date(item["closed_at"]),
        "updated": parse_github_date(item["updated_at"]),
        "merged": parse_github_date(item["pull_request"]["merged_at"])
        if is_pr
        else None,
        "author": item["user"]["login"],
        "closed_by": item["closed_by"]["login"] if item["closed_by"] else None,
        "labels": labels,
        "ai": classify_ai(item["body"], labels) if is_pr else None,
        "title": item["title"],
        "comments": item["comments"],
    }


def github_events(items: Iterable[dict[str, typing.Any]]) -> list[tuple[dt.date, str]]:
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


def active_counts(
    events: Iterable[tuple[dt.date, str]], today: dt.date
) -> dict[str, int]:
    event_list = list(events)
    result: dict[str, int] = {}
    for label, days in (("30d", 30), ("90d", 90), ("365d", 365)):
        cutoff = window_start(today, days)
        result[label] = len(
            {login for day, login in event_list if cutoff <= day <= today}
        )
    result["all"] = len({login for _, login in event_list})
    return result


def count_after(
    items: Iterable[dict[str, typing.Any]], key: str, today: dt.date, days: int
) -> int:
    cutoff = window_start(today, days)
    total = 0
    for item in items:
        value = item.get(key)
        if value and cutoff <= value <= today:
            total += 1
    return total


def is_resolved(item: dict[str, typing.Any]) -> bool:
    if item["is_pr"]:
        return item["merged"] is not None
    return item["state_reason"] == "completed"


def aggregate_github_items(  # noqa: C901
    items: list[dict[str, typing.Any]], today: dt.date
) -> dict[str, typing.Any]:
    earliest = min(item["created"] for item in items)
    months = month_keys(earliest, today)
    month_index = {key: index for index, key in enumerate(months)}
    size = len(months)

    opened = [0] * size
    closed = [0] * size
    merged = [0] * size
    resolved = [0] * size
    closed_other = [0] * size
    closed_unmerged = [0] * size
    opened_issues = [0] * size
    opened_prs = [0] * size
    closed_issues = [0] * size
    closed_prs = [0] * size
    contributor_sets = [set() for _ in range(size)]

    days = day_keys(today, 365)
    day_index = {key: index for index, key in enumerate(days)}
    daily_opened = [0] * len(days)
    daily_closed = [0] * len(days)
    daily_resolved = [0] * len(days)
    daily_closed_other = [0] * len(days)
    daily_closed_unmerged = [0] * len(days)
    daily_opened_issues = [0] * len(days)
    daily_opened_prs = [0] * len(days)
    daily_closed_issues = [0] * len(days)
    daily_closed_prs = [0] * len(days)

    events: list[tuple[dt.date, str]] = []
    for item in items:
        created = item["created"]
        created_key = month_key(created)
        if created_key in month_index:
            index = month_index[created_key]
            opened[index] += 1
            if item["is_pr"]:
                opened_prs[index] += 1
            else:
                opened_issues[index] += 1
        created_day = created.isoformat()
        if created_day in day_index:
            index = day_index[created_day]
            daily_opened[index] += 1
            if item["is_pr"]:
                daily_opened_prs[index] += 1
            else:
                daily_opened_issues[index] += 1

        author = item.get("author")
        if author and not is_bot(author):
            if created_key in month_index:
                contributor_sets[month_index[created_key]].add(author)
            events.append((created, author))

        closed_date = item.get("closed")
        if closed_date:
            closed_key = month_key(closed_date)
            resolved_item = is_resolved(item)
            unmerged_pr = item["is_pr"] and not item["merged"]
            if closed_key in month_index:
                index = month_index[closed_key]
                closed[index] += 1
                if resolved_item:
                    resolved[index] += 1
                else:
                    closed_other[index] += 1
                if unmerged_pr:
                    closed_unmerged[index] += 1
                if item["is_pr"]:
                    closed_prs[index] += 1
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
                if unmerged_pr:
                    daily_closed_unmerged[index] += 1
                if item["is_pr"]:
                    daily_closed_prs[index] += 1
                else:
                    daily_closed_issues[index] += 1
            closer = item.get("closed_by")
            if closer and not is_bot(closer):
                if closed_key in month_index:
                    contributor_sets[month_index[closed_key]].add(closer)
                events.append((closed_date, closer))

        merged_date = item.get("merged")
        if merged_date:
            merged_key = month_key(merged_date)
            if merged_key in month_index:
                merged[month_index[merged_key]] += 1

    open_total: list[int] = []
    running = 0
    for index in range(size):
        running += opened[index] - closed[index]
        open_total.append(running)

    open_items = [item for item in items if item.get("state") == "open"]
    closed_items = [item for item in items if item.get("state") == "closed"]
    prs = [item for item in items if item["is_pr"]]
    issues = [item for item in items if not item["is_pr"]]

    def egress_counts(days: int) -> dict[str, int]:
        cutoff = window_start(today, days)
        window = [
            item
            for item in items
            if item.get("closed") and cutoff <= item["closed"] <= today
        ]
        return {
            "resolved": sum(1 for item in window if is_resolved(item)),
            "closed_other": sum(1 for item in window if not is_resolved(item)),
            "closed_unmerged": sum(
                1 for item in window if item["is_pr"] and not item["merged"]
            ),
        }

    egress_30 = egress_counts(30)
    egress_90 = egress_counts(90)
    summary = {
        "total": len(items),
        "issues": len(issues),
        "prs": len(prs),
        "open": len(open_items),
        "closed": len(closed_items),
        "open_issues": sum(1 for item in open_items if not item["is_pr"]),
        "open_prs": sum(1 for item in open_items if item["is_pr"]),
        "opened_30d": count_after(items, "created", today, 30),
        "closed_30d": count_after(items, "closed", today, 30),
        "resolved_30d": egress_30["resolved"],
        "closed_other_30d": egress_30["closed_other"],
        "closed_unmerged_30d": egress_30["closed_unmerged"],
        "merged_30d": count_after(items, "merged", today, 30),
        "opened_90d": count_after(items, "created", today, 90),
        "closed_90d": count_after(items, "closed", today, 90),
        "resolved_90d": egress_90["resolved"],
        "closed_other_90d": egress_90["closed_other"],
        "closed_unmerged_90d": egress_90["closed_unmerged"],
        "merged_90d": count_after(items, "merged", today, 90),
        "active_contributors": active_counts(events, today),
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
            "closed_unmerged": closed_unmerged,
            "opened_issues": opened_issues,
            "opened_prs": opened_prs,
            "closed_issues": closed_issues,
            "closed_prs": closed_prs,
            "open_total": open_total,
            "contributors": [len(group) for group in contributor_sets],
        },
        "daily": {
            "dates": days,
            "opened": daily_opened,
            "closed": daily_closed,
            "resolved": daily_resolved,
            "closed_other": daily_closed_other,
            "closed_unmerged": daily_closed_unmerged,
            "opened_issues": daily_opened_issues,
            "opened_prs": daily_opened_prs,
            "closed_issues": daily_closed_issues,
            "closed_prs": daily_closed_prs,
        },
    }


def build_ai_stats(
    items: list[dict[str, typing.Any]], today: dt.date
) -> dict[str, typing.Any]:
    prs = [item for item in items if item["is_pr"]]
    by_month: dict[str, dict[str, int]] = collections.defaultdict(
        lambda: {"used": 0, "not_used": 0, "unknown": 0, "opened": 0}
    )
    for item in prs:
        bucket = by_month[month_key(item["created"])]
        bucket["opened"] += 1
        bucket[item["ai"]] += 1

    dates = month_keys(dt.date(2026, 1, 1), today)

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
            "unknown": counts["unknown"],
            "disclosed": disclosed,
            "used_share": round(counts["used"] / disclosed, 4),
        }

    cutoff = window_start(today, 90)
    recent = [item for item in prs if cutoff <= item["created"] <= today]
    return {
        "summary": summarize(prs),
        "recent_90d": summarize(recent),
        "monthly": {
            "dates": dates,
            "used": used,
            "not_used": not_used,
            "undisclosed": undisclosed,
        },
    }


def fetch_org_repos(client: GitHubClient) -> list[dict[str, typing.Any]]:
    url = f"{GITHUB_API}/orgs/{ORG}/repos?per_page=100&type=public"
    repos: list[dict[str, typing.Any]] = []
    while url:
        data, headers = client.request(url)
        repos.extend(data)
        next_url = parse_link_header(headers.get("Link")).get("next")
        url = without_page_param(next_url) if next_url else ""
    return sorted(repos, key=lambda repo: repo["full_name"])


def fetch_repo_items(
    client: GitHubClient, full_name: str
) -> list[dict[str, typing.Any]]:
    url = (
        f"{GITHUB_API}/repos/{full_name}/issues"
        "?state=all&per_page=100&sort=created&direction=asc"
    )
    items: list[dict[str, typing.Any]] = []
    pages = 0
    while url:
        data, headers = client.request(url)
        pages += 1
        items.extend(compact_github_item(full_name, item) for item in data)
        if pages % 50 == 0:
            log(f"    {full_name}: {len(items)} items")
        next_url = parse_link_header(headers.get("Link")).get("next")
        url = without_page_param(next_url) if next_url else ""
    return items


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
            match = VERSION_RE.match(name)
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


def fetch_pr_metrics(
    client: GitHubClient, cutoff: dt.date
) -> dict[int, dict[str, typing.Any]]:
    metrics: dict[int, dict[str, typing.Any]] = {}
    cursor: str | None = None
    pages = 0
    while True:
        data = client.graphql(PR_METRICS_QUERY, {"cursor": cursor})
        connection = data["repository"]["pullRequests"]
        pages += 1
        oldest: dt.date | None = None
        for node in connection["nodes"]:
            created = parse_github_date(node["createdAt"])
            if oldest is None or created < oldest:
                oldest = created
            if not node["mergedAt"]:
                continue
            metrics[node["number"]] = {
                "number": node["number"],
                "title": node["title"],
                "additions": node["additions"],
                "deletions": node["deletions"],
                "changed_files": node["changedFiles"],
                "merged": parse_github_date(node["mergedAt"]),
                "created": parse_github_date(node["createdAt"]),
                "author": node["author"]["login"] if node["author"] else None,
            }
        if pages % 50 == 0:
            log(f"    django/django PR metrics: {pages} pages")
        if not connection["pageInfo"]["hasNextPage"] or (oldest and oldest < cutoff):
            break
        cursor = connection["pageInfo"]["endCursor"]
    return metrics


def fetch_django_org_members(client: GitHubClient) -> set[str]:
    members: set[str] = set()
    cursor: str | None = None
    while True:
        data = client.graphql(ORG_MEMBERS_QUERY, {"cursor": cursor})
        connection = data["organization"]["membersWithRole"]
        for node in connection["nodes"]:
            members.add(node["login"].lower())
        if not connection["pageInfo"]["hasNextPage"]:
            break
        cursor = connection["pageInfo"]["endCursor"]
    return members


def fetch_django_committers(client: GitHubClient, minimum: int = 5) -> set[str]:
    committers: set[str] = set()
    url = f"{GITHUB_API}/repos/django/django/contributors?per_page=100"
    while url:
        data, headers = client.request(url)
        reached_below_minimum = False
        for contributor in data:
            if contributor["contributions"] < minimum:
                reached_below_minimum = True
                break
            committers.add(contributor["login"].lower())
        if reached_below_minimum:
            break
        next_url = parse_link_header(headers.get("Link")).get("next")
        url = next_url or ""
    return committers


def fetch_django_reviews(  # noqa: C901
    client: GitHubClient, cutoff: dt.date, today: dt.date
) -> list[dict[str, typing.Any]]:
    reviews: list[dict[str, typing.Any]] = []
    cursor: str | None = None
    pages = 0
    reached_cutoff = False
    while True:
        data = client.graphql(REVIEWS_QUERY, {"cursor": cursor})
        connection = data["repository"]["pullRequests"]
        pages += 1
        for node in connection["nodes"]:
            updated = parse_github_date(node["updatedAt"])
            if updated < cutoff:
                reached_cutoff = True
                break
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
        if pages % 10 == 0:
            log(f"    django/django reviews: {pages} pages, {len(reviews)} reviews")
        if reached_cutoff or not connection["pageInfo"]["hasNextPage"]:
            break
        cursor = connection["pageInfo"]["endCursor"]
    return reviews


def fetch_reviews_data(
    client: GitHubClient, cutoff: dt.date, today: dt.date
) -> dict[str, typing.Any]:
    org_members = fetch_django_org_members(client)
    committers = fetch_django_committers(client, minimum=5)
    reviews = fetch_django_reviews(client, cutoff, today)
    months = month_keys(cutoff, today)
    month_index = {key: index for index, key in enumerate(months)}
    groups = {
        "org_members": [0] * len(months),
        "committers_5plus": [0] * len(months),
        "under_5_commits": [0] * len(months),
    }
    for review in reviews:
        index = month_index.get(month_key(review["date"]))
        if index is None:
            continue
        login = review["reviewer"].lower()
        if login in org_members:
            group = "org_members"
        elif login in committers:
            group = "committers_5plus"
        else:
            group = "under_5_commits"
        groups[group][index] += 1
    recent_cutoff = window_start(today, 365)
    recent = [review for review in reviews if review["date"] >= recent_cutoff]
    return {
        "summary": {
            "total": len(reviews),
            "last_365d": len(recent),
            "by_group": {name: sum(values) for name, values in groups.items()},
        },
        "monthly": {
            "dates": months,
            "org_members": groups["org_members"],
            "committers_5plus": groups["committers_5plus"],
            "under_5_commits": groups["under_5_commits"],
        },
    }


def build_resolution_scatter(
    closed_rows: list[dict[str, str]],
    pr_metrics: dict[int, dict[str, typing.Any]],
    django_items: list[dict[str, typing.Any]],
    cutoff: dt.date,
    today: dt.date,
) -> list[dict[str, typing.Any]]:
    first_merge: dict[str, tuple[dt.date, int]] = {}
    for item in django_items:
        author = item["author"]
        if not item.get("merged") or not author or is_bot(author):
            continue
        key = (item["merged"], item["number"])
        if author not in first_merge or key < first_merge[author]:
            first_merge[author] = key

    tickets: dict[int, dict[str, typing.Any]] = {}
    for row in closed_rows:
        ticket = parse_trac_ticket(row)
        if ticket["resolution"] == "fixed":
            tickets[ticket["id"]] = ticket

    points: list[dict[str, typing.Any]] = []
    for metric in pr_metrics.values():
        if metric["merged"] < cutoff:
            continue
        matches = re.findall(r"#(\d+)", metric["title"])
        ticket = next(
            (tickets[int(value)] for value in matches if int(value) in tickets), None
        )
        if not ticket:
            continue
        author = metric["author"]
        if not author or is_bot(author):
            continue
        duration = (
            ticket["modified_dt"] - ticket["created_dt"]
        ).total_seconds() / 86400
        days = max(duration, 1 / 24)
        loc = max(1, metric["additions"] + metric["deletions"])
        files = max(1, metric["changed_files"])
        points.append(
            {
                "ticket": ticket["id"],
                "pr": metric["number"],
                "author": author,
                "date": format_date(metric["merged"]),
                "days": round(days, 4),
                "loc": loc,
                "files": files,
                "first_time": (metric["merged"], metric["number"])
                == first_merge[author],
            }
        )
    points.sort(key=lambda item: (item["date"], item["pr"]))
    return points


def trac_query_url(status: str, columns: list[str]) -> str:
    params: list[tuple[str, str]] = [
        ("status", status),
        ("max", "100000"),
        ("format", "csv"),
    ]
    params.extend(("col", column) for column in columns)
    return f"{TRAC_BASE}/query?{urllib.parse.urlencode(params)}"


def fetch_trac_rows(status: str, columns: list[str]) -> list[dict[str, str]]:
    raw, _ = http_request(
        trac_query_url(status, columns), headers={"Accept": "text/csv"}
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
        "type": normalize_trac_type(row["Type"]),
        "has_patch": bool_flag(row["Has patch"]),
        "needs_better_patch": bool_flag(row["Patch needs improvement"]),
        "needs_tests": bool_flag(row["Needs tests"]),
        "needs_docs": bool_flag(row["Needs documentation"]),
        "easy": bool_flag(row["Easy pickings"]),
        "owner": clean_person(row["Owner"]),
        "reporter": clean_person(row["Reporter"]),
        "component": row["Component"].strip(),
        "severity": row.get("Severity", "").strip(),
        "keywords": row.get("Keywords", "").strip(),
        "stage": row.get("Triage Stage", "").strip(),
        "version": row.get("Version", "").strip(),
        "summary": row.get("Summary", "").strip(),
    }


def trac_events(items: Iterable[dict[str, typing.Any]]) -> list[tuple[dt.date, str]]:
    events: list[tuple[dt.date, str]] = []
    for item in items:
        reporter = item.get("reporter")
        if reporter:
            events.append((item["created"], reporter))
        owner = item.get("owner")
        if owner and item.get("modified"):
            events.append((item["modified"], owner))
    return events


def build_trac_data(  # noqa: C901
    open_rows: list[dict[str, str]], closed_rows: list[dict[str, str]], today: dt.date
) -> dict[str, typing.Any]:
    open_items = [parse_trac_ticket(row) for row in open_rows]
    closed_items = [parse_trac_ticket(row) for row in closed_rows]
    all_items = open_items + closed_items
    months = month_keys(min(item["created"] for item in all_items), today)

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

    days = day_keys(today, 365)
    day_index = {key: index for index, key in enumerate(days)}
    daily_opened = [0] * len(days)
    daily_closed = [0] * len(days)
    daily_fixed = [0] * len(days)
    daily_closed_not_fixed = [0] * len(days)
    daily_closed_no_resolution = [0] * len(days)
    daily_closed_with_patch = [0] * len(days)
    daily_closed_without_patch = [0] * len(days)

    for item in open_items:
        created_key = month_key(item["created"])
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
        modified_key = month_key(item["modified"])
        owner = item.get("owner")
        if owner and modified_key in month_index:
            contributor_sets[month_index[modified_key]].add(owner)

    for item in closed_items:
        created_key = month_key(item["created"])
        closed_key = month_key(item["modified"])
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

    events = trac_events(open_items + closed_items)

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
    keyword_counts = collections.Counter(
        keyword.strip()
        for item in open_items
        for keyword in item["keywords"].split(",")
        if keyword.strip()
    )
    open_keywords = [
        {"keyword": name, "count": count}
        for name, count in keyword_counts.most_common(12)
    ]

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

    def egress_window(days: int) -> dict[str, int]:
        cutoff = window_start(today, days)
        window = [item for item in closed_items if cutoff <= item["modified"] <= today]
        return {
            "fixed": sum(1 for item in window if item["resolution"] == "fixed"),
            "closed_not_fixed": sum(
                1
                for item in window
                if item["resolution"] and item["resolution"] != "fixed"
            ),
            "closed_no_resolution": sum(1 for item in window if not item["resolution"]),
        }

    egress_30 = egress_window(30)
    egress_90 = egress_window(90)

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
        "opened_30d": count_after(all_items, "created", today, 30),
        "closed_30d": count_after(closed_items, "modified", today, 30),
        "fixed_30d": egress_30["fixed"],
        "closed_not_fixed_30d": egress_30["closed_not_fixed"],
        "closed_no_resolution_30d": egress_30["closed_no_resolution"],
        "opened_90d": count_after(all_items, "created", today, 90),
        "closed_90d": count_after(closed_items, "modified", today, 90),
        "fixed_90d": egress_90["fixed"],
        "closed_not_fixed_90d": egress_90["closed_not_fixed"],
        "closed_no_resolution_90d": egress_90["closed_no_resolution"],
        "triage_queues": triage_queues,
        "closed_with_patch": closed_with_patch_total,
        "closed_without_patch": closed_without_patch_total,
        "closed_without_patch_share": round(
            closed_without_patch_total / closed_total, 4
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
        "active_contributors": active_counts(events, today),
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
        url_prefix = "pull" if item["is_pr"] else "issues"
        serialized.append(
            {
                "number": item["number"],
                "title": item["title"],
                "url": f"https://github.com/{item['repo']}/{url_prefix}/{item['number']}",
                "created": format_date(item["created"]),
                "updated": format_date(item["updated"]),
                "labels": item["labels"],
                "is_pr": item["is_pr"],
                "author": item["author"],
                "comments": item["comments"],
            }
        )
    return serialized


def build_deps_data(
    repo_meta: dict[str, typing.Any],
    items: list[dict[str, typing.Any]],
    stages: list[dict[str, typing.Any]],
    today: dt.date,
) -> dict[str, typing.Any]:
    open_items = [item for item in items if item["state"] == "open"]
    closed_items = [item for item in items if item["state"] == "closed"]
    return {
        "full_name": repo_meta["full_name"],
        "name": repo_meta["name"],
        "description": repo_meta["description"] or "",
        "html_url": repo_meta["html_url"],
        "stages": stages,
        "summary": {
            "open_issues": sum(1 for item in open_items if not item["is_pr"]),
            "open_prs": sum(1 for item in open_items if item["is_pr"]),
            "open_total": len(open_items),
            "closed_issues": sum(1 for item in closed_items if not item["is_pr"]),
            "closed_prs": sum(1 for item in closed_items if item["is_pr"]),
            "opened_90d": count_after(items, "created", today, 90),
            "closed_90d": count_after(items, "closed", today, 90),
        },
        "open_items": serialize_open_items(items),
    }


def build_new_features_data(
    repo_meta: dict[str, typing.Any],
    items: list[dict[str, typing.Any]],
    board: dict[str, typing.Any],
    today: dt.date,
) -> dict[str, typing.Any]:
    open_issues = [
        item for item in items if item["state"] == "open" and not item["is_pr"]
    ]
    all_issues = [item for item in items if not item["is_pr"]]
    oldest = min(item["created"] for item in open_issues)
    labels = collections.Counter(
        label for item in open_issues for label in item["labels"]
    )
    top_labels = [name for name, _ in labels.most_common(8)]
    months = month_keys(min(item["created"] for item in all_issues), today)
    month_index = {key: index for index, key in enumerate(months)}
    label_series = []
    for label in top_labels:
        values = [0] * len(months)
        for item in all_issues:
            if label not in item["labels"]:
                continue
            start = month_index[month_key(item["created"])]
            end = (
                len(months)
                if not item.get("closed")
                else month_index[month_key(item["closed"])]
            )
            for index in range(start, end):
                values[index] += 1
        label_series.append({"name": label, "data": values})
    statuses = board["statuses"]
    return {
        "full_name": repo_meta["full_name"],
        "name": repo_meta["name"],
        "description": repo_meta["description"] or "",
        "html_url": repo_meta["html_url"],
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
        },
        "labels": [
            {"name": name, "count": count} for name, count in labels.most_common()
        ],
        "label_monthly": {"dates": months, "series": label_series},
        "open_items": serialize_open_items(open_issues),
    }


def fetch_new_features_board() -> dict[str, typing.Any]:
    raw, _ = http_request(NEW_FEATURES_BOARD_URL)
    match = BOARD_JSON_RE.search(raw.decode("utf-8"))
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
        "url": NEW_FEATURES_BOARD_CANONICAL,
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
    generated_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    output_dir = Path(__file__).resolve().parent.parent / "site" / "data"
    client = GitHubClient(token)

    log("Fetching django organization repositories...")
    repos = fetch_org_repos(client)

    log(f"Fetching issues and pull requests for {len(repos)} repositories...")
    items_by_repo: dict[str, list[dict[str, typing.Any]]] = {}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(fetch_repo_items, client, repo["full_name"]): repo
            for repo in repos
        }
        for future in as_completed(futures):
            full_name = futures[future]["full_name"]
            items = future.result()
            items_by_repo[full_name] = items
            log(f"  {full_name}: {len(items)} items")

    log("Fetching Django release tags...")
    releases = fetch_django_releases(client)

    scatter_cutoff = today - dt.timedelta(days=730)
    log("Fetching django/django PR metrics...")
    pr_metrics = fetch_pr_metrics(client, scatter_cutoff)

    reviews_cutoff = today - dt.timedelta(days=5 * 365)
    log("Fetching django/django pull request reviews...")
    reviews_stats = fetch_reviews_data(client, reviews_cutoff, today)
    log(f"  django/django reviews: {reviews_stats['summary']['total']} reviews")

    log("Fetching new feature board and DEP stages...")
    board = fetch_new_features_board()
    deps_stages = fetch_deps_stages(client)

    log("Fetching Trac tickets...")
    open_rows = fetch_trac_rows("!closed", TRAC_OPEN_COLUMNS)
    closed_rows = fetch_trac_rows("closed", TRAC_CLOSED_COLUMNS)
    log(f"  Trac: {len(open_rows)} open, {len(closed_rows)} closed tickets")

    all_items = [item for items in items_by_repo.values() for item in items]
    django_items = items_by_repo["django/django"]
    other_items = [item for item in all_items if item["repo"] != "django/django"]

    org_stats = aggregate_github_items(all_items, today)
    other_stats = aggregate_github_items(other_items, today)
    django_stats = aggregate_github_items(django_items, today)
    ai_stats = build_ai_stats(django_items, today)
    repos_by_name = {repo["full_name"]: repo for repo in repos}
    proposals = {
        "django/deps": build_deps_data(
            repos_by_name["django/deps"],
            items_by_repo["django/deps"],
            deps_stages,
            today,
        ),
        "django/new-features": build_new_features_data(
            repos_by_name["django/new-features"],
            items_by_repo["django/new-features"],
            board,
            today,
        ),
    }
    trac_data = build_trac_data(open_rows, closed_rows, today)
    scatter_points = build_resolution_scatter(
        closed_rows, pr_metrics, django_items, scatter_cutoff, today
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
    meta_payload = {
        "generated_at": generated_at,
        "generated_date": format_date(today),
        "schedule": "0 0 * * *",
        "timezone": "UTC",
        "sources": {
            "github_org": ORG,
            "repos": len(repos),
            "github_items": len(all_items),
            "trac_open": len(open_rows),
            "trac_closed": len(closed_rows),
            "trac_tickets": len(open_rows) + len(closed_rows),
            "releases": len(releases),
            "new_feature_board_items": board["total"],
            "dep_documents": sum(stage["count"] for stage in deps_stages),
            "scatter_points": len(scatter_points),
            "reviews": reviews_stats["summary"]["total"],
        },
    }

    write_json(output_dir / "github.json", github_payload)
    write_json(output_dir / "trac.json", trac_data)
    write_json(output_dir / "events.json", events_payload)
    write_json(
        output_dir / "proposals.json",
        {"generated_at": generated_at, "repos": proposals},
    )
    write_json(
        output_dir / "scatter.json",
        {"generated_at": generated_at, "points": scatter_points},
    )
    write_json(output_dir / "meta.json", meta_payload)
    log(f"Wrote dashboard data to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
