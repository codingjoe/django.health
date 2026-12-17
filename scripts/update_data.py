#!/usr/bin/env python3
"""Fetch Django community data and write static dashboard JSON files."""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

ORG = "django"
GITHUB_API = "https://api.github.com"
GITHUB_GRAPHQL = "https://api.github.com/graphql"
TRAC_BASE = "https://code.djangoproject.com"
USER_AGENT = "django.health-dashboard/1.0 (+https://github.com/codingjoe/django.health)"
PROPOSAL_REPOS = ("django/deps", "django/new-features")
RELEASE_URL = "https://github.com/django/django/tree/{version}"

MONTHS = {
    "Jan": 1,
    "Feb": 2,
    "Mar": 3,
    "Apr": 4,
    "May": 5,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Sep": 9,
    "Oct": 10,
    "Nov": 11,
    "Dec": 12,
}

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
    "priority",
    "severity",
    "keywords",
    "stage",
    "milestone",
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


def retry_delay(exc: urllib.error.HTTPError, attempt: int) -> int:
    headers = exc.headers
    retry_after = headers.get("Retry-After") if headers else None
    if retry_after and retry_after.isdigit():
        return min(120, max(1, int(retry_after)))
    remaining = headers.get("X-RateLimit-Remaining") if headers else None
    reset = headers.get("X-RateLimit-Reset") if headers else None
    if remaining == "0" and reset and reset.isdigit():
        return min(300, max(1, int(reset) - int(time.time()) + 1))
    return min(30, 2 ** attempt)


def http_request(
    url: str,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: int = 60,
    retries: int = 5,
) -> tuple[int, Any, bytes]:
    request_headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    if headers:
        request_headers.update(headers)
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, data=data, headers=request_headers)
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read()
                if response.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
                return response.status, response.headers, raw
        except urllib.error.HTTPError as exc:
            last_error = exc
            if attempt == retries - 1 or exc.code not in {403, 429, 500, 502, 503, 504}:
                raise
            wait = retry_delay(exc, attempt)
            print(f"HTTP {exc.code} for {url}, retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_error = exc
            if attempt == retries - 1:
                raise
            wait = min(30, 2 ** attempt)
            print(f"Network error for {url}: {exc}, retrying in {wait}s", file=sys.stderr)
            time.sleep(wait)
    raise RuntimeError(f"Request failed: {url}") from last_error


def parse_link_header(value: str | None) -> dict[str, str]:
    if not value:
        return {}
    return {rel: url for url, rel in re.findall(r'<([^>]+)>;\s*rel="([^"]+)"', value)}


def without_page_param(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    query = [(key, value) for key, value in urllib.parse.parse_qsl(parts.query) if key != "page"]
    return urllib.parse.urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), parts.fragment)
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

    def request(self, url: str, payload: dict[str, Any] | None = None) -> tuple[Any, Any]:
        headers = dict(self.headers)
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")
        _, response_headers, raw = http_request(url, headers=headers, data=body)
        return json.loads(raw.decode("utf-8")), response_headers

    def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        data, _ = self.request(GITHUB_GRAPHQL, {"query": query, "variables": variables})
        if data.get("errors"):
            raise RuntimeError(f"GitHub GraphQL error: {data['errors']}")
        return data["data"]


def format_date(value: date) -> str:
    return value.isoformat()


def month_key(value: date) -> str:
    return f"{value.year:04d}-{value.month:02d}"


def month_keys(start: date, end: date) -> list[str]:
    keys: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            year += 1
            month = 1
    return keys


def day_keys(end: date, days: int = 365) -> list[str]:
    start = end - timedelta(days=days - 1)
    return [(start + timedelta(days=offset)).isoformat() for offset in range(days)]


def window_start(today: date, days: int) -> date:
    return today - timedelta(days=days - 1)


def is_bot(login: str | None) -> bool:
    if not login:
        return True
    lower = login.lower()
    if lower.endswith("[bot]"):
        return True
    return lower in {"dependabot", "renovate", "github-actions", "web-flow"}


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


def parse_trac_date(value: str) -> date:
    text = value.strip()
    try:
        return datetime.strptime(text, "%b %d, %Y, %I:%M:%S %p").date()
    except ValueError:
        parts = [part.strip() for part in text.split(",")]
        if len(parts) != 3:
            raise
        month_day = parts[0].split()
        year = int(parts[1])
        month = MONTHS[month_day[0][:3].title()]
        day = int(month_day[1])
        clock = parts[2].split()
        hour, minute, second = (int(piece) for piece in clock[0].split(":"))
        meridiem = clock[1].upper() if len(clock) > 1 else "AM"
        if meridiem == "PM" and hour != 12:
            hour += 12
        elif meridiem == "AM" and hour == 12:
            hour = 0
        return date(year, month, day)


def bool_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip() == "1"


def parse_github_date(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value[:10])


def compact_github_item(repo: str, item: dict[str, Any]) -> dict[str, Any]:
    is_pr = "pull_request" in item
    labels = [label.get("name", "") for label in item.get("labels") or []]
    pull_request = item.get("pull_request") or {}
    closed_by = item.get("closed_by") or {}
    author = item.get("user") or {}
    return {
        "repo": repo,
        "number": item.get("number"),
        "is_pr": is_pr,
        "state": item.get("state"),
        "created": parse_github_date(item.get("created_at")),
        "closed": parse_github_date(item.get("closed_at")),
        "updated": parse_github_date(item.get("updated_at")),
        "merged": parse_github_date(pull_request.get("merged_at")),
        "author": author.get("login"),
        "closed_by": closed_by.get("login") if closed_by else None,
        "labels": labels,
        "ai": classify_ai(item.get("body"), labels) if is_pr else None,
        "title": item.get("title") or "",
        "comments": item.get("comments") or 0,
    }


def github_events(items: Iterable[dict[str, Any]]) -> list[tuple[date, str]]:
    events: list[tuple[date, str]] = []
    for item in items:
        author = item.get("author")
        if author and not is_bot(author):
            events.append((item["created"], author))
        closed = item.get("closed")
        closer = item.get("closed_by")
        if closed and closer and not is_bot(closer):
            events.append((closed, closer))
    return events


def active_counts(events: Iterable[tuple[date, str]], today: date) -> dict[str, int]:
    event_list = list(events)
    result: dict[str, int] = {}
    for label, days in (("30d", 30), ("90d", 90), ("365d", 365)):
        cutoff = window_start(today, days)
        result[label] = len({login for day, login in event_list if cutoff <= day <= today})
    result["all"] = len({login for _, login in event_list})
    return result


def count_after(items: Iterable[dict[str, Any]], key: str, today: date, days: int) -> int:
    cutoff = window_start(today, days)
    total = 0
    for item in items:
        value = item.get(key)
        if value and cutoff <= value <= today:
            total += 1
    return total


def empty_flow() -> dict[str, Any]:
    return {
        "summary": {
            "total": 0,
            "issues": 0,
            "prs": 0,
            "open": 0,
            "closed": 0,
            "open_issues": 0,
            "open_prs": 0,
            "opened_30d": 0,
            "closed_30d": 0,
            "merged_30d": 0,
            "opened_90d": 0,
            "closed_90d": 0,
            "merged_90d": 0,
            "active_contributors": {"30d": 0, "90d": 0, "365d": 0, "all": 0},
        },
        "monthly": {
            "dates": [],
            "opened": [],
            "closed": [],
            "merged": [],
            "opened_issues": [],
            "opened_prs": [],
            "closed_issues": [],
            "closed_prs": [],
            "open_total": [],
            "contributors": [],
        },
        "daily": {
            "dates": [],
            "opened": [],
            "closed": [],
            "opened_issues": [],
            "opened_prs": [],
            "closed_issues": [],
            "closed_prs": [],
        },
    }


def aggregate_github_items(items: list[dict[str, Any]], today: date) -> dict[str, Any]:
    if not items:
        return empty_flow()

    earliest = min(item["created"] for item in items)
    months = month_keys(earliest, today)
    month_index = {key: index for index, key in enumerate(months)}
    size = len(months)

    opened = [0] * size
    closed = [0] * size
    merged = [0] * size
    opened_issues = [0] * size
    opened_prs = [0] * size
    closed_issues = [0] * size
    closed_prs = [0] * size
    contributor_sets = [set() for _ in range(size)]

    days = day_keys(today, 365)
    day_index = {key: index for index, key in enumerate(days)}
    daily_opened = [0] * len(days)
    daily_closed = [0] * len(days)
    daily_opened_issues = [0] * len(days)
    daily_opened_prs = [0] * len(days)
    daily_closed_issues = [0] * len(days)
    daily_closed_prs = [0] * len(days)

    events: list[tuple[date, str]] = []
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
            if closed_key in month_index:
                index = month_index[closed_key]
                closed[index] += 1
                if item["is_pr"]:
                    closed_prs[index] += 1
                else:
                    closed_issues[index] += 1
            closed_day = closed_date.isoformat()
            if closed_day in day_index:
                index = day_index[closed_day]
                daily_closed[index] += 1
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
        "merged_30d": count_after(items, "merged", today, 30),
        "opened_90d": count_after(items, "created", today, 90),
        "closed_90d": count_after(items, "closed", today, 90),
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
            "opened_issues": daily_opened_issues,
            "opened_prs": daily_opened_prs,
            "closed_issues": daily_closed_issues,
            "closed_prs": daily_closed_prs,
        },
    }


def build_ai_stats(items: list[dict[str, Any]], today: date) -> dict[str, Any]:
    prs = [item for item in items if item["is_pr"]]
    if not prs:
        empty = {"used": 0, "not_used": 0, "unknown": 0, "disclosed": 0, "used_share": None}
        return {
            "summary": empty,
            "recent_90d": dict(empty),
            "monthly": {"dates": [], "used": [], "not_used": [], "undisclosed": []},
        }

    by_month: dict[str, dict[str, int]] = defaultdict(
        lambda: {"used": 0, "not_used": 0, "unknown": 0, "opened": 0}
    )
    for item in prs:
        bucket = by_month[month_key(item["created"])]
        bucket["opened"] += 1
        bucket[item.get("ai") or "unknown"] += 1

    disclosure_months = sorted(
        key for key, value in by_month.items() if value["used"] or value["not_used"]
    )
    standard_months = [
        key
        for key in disclosure_months
        if by_month[key]["used"] + by_month[key]["not_used"] >= 10
    ]
    if disclosure_months:
        start_key = standard_months[0] if standard_months else disclosure_months[0]
        start = date.fromisoformat(start_key + "-01")
        dates = month_keys(start, today)
    else:
        dates = []

    used: list[int] = []
    not_used: list[int] = []
    undisclosed: list[int] = []
    for key in dates:
        bucket = by_month.get(key, {"used": 0, "not_used": 0, "unknown": 0, "opened": 0})
        used.append(bucket["used"])
        not_used.append(bucket["not_used"])
        undisclosed.append(max(0, bucket["opened"] - bucket["used"] - bucket["not_used"]))

    def summarize(subset: list[dict[str, Any]]) -> dict[str, Any]:
        counts = Counter(item.get("ai") or "unknown" for item in subset)
        disclosed = counts["used"] + counts["not_used"]
        return {
            "used": counts["used"],
            "not_used": counts["not_used"],
            "unknown": counts["unknown"],
            "disclosed": disclosed,
            "used_share": round(counts["used"] / disclosed, 4) if disclosed else None,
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


def build_repo_summary(
    repo: dict[str, Any], items: list[dict[str, Any]], today: date
) -> dict[str, Any]:
    open_items = [item for item in items if item.get("state") == "open"]
    closed_items = [item for item in items if item.get("state") == "closed"]
    events = github_events(items)
    cutoff = window_start(today, 90)
    latest_candidates = [
        value
        for item in items
        for value in (item.get("updated"), item.get("closed"), item.get("created"))
        if value
    ]
    latest = max(latest_candidates) if latest_candidates else None
    return {
        "full_name": repo["full_name"],
        "name": repo["name"],
        "description": repo.get("description") or "",
        "html_url": repo.get("html_url") or f"https://github.com/{repo['full_name']}",
        "archived": bool(repo.get("archived")),
        "fork": bool(repo.get("fork")),
        "stars": repo.get("stargazers_count") or 0,
        "open_issues": sum(1 for item in open_items if not item["is_pr"]),
        "open_prs": sum(1 for item in open_items if item["is_pr"]),
        "closed_issues": sum(1 for item in closed_items if not item["is_pr"]),
        "closed_prs": sum(1 for item in closed_items if item["is_pr"]),
        "total": len(items),
        "opened_90d": sum(1 for item in items if item["created"] >= cutoff),
        "closed_90d": sum(
            1 for item in items if item.get("closed") and item["closed"] >= cutoff
        ),
        "contributors_90d": len(
            {login for day, login in events if cutoff <= day <= today}
        ),
        "latest_activity": format_date(latest) if latest else None,
    }


def fetch_org_repos(client: GitHubClient) -> list[dict[str, Any]]:
    url = f"{GITHUB_API}/orgs/{ORG}/repos?per_page=100&type=public"
    repos: list[dict[str, Any]] = []
    while url:
        data, headers = client.request(url)
        if not isinstance(data, list):
            raise RuntimeError(f"Unexpected repository response: {data}")
        repos.extend(data)
        next_url = parse_link_header(headers.get("Link")).get("next")
        url = without_page_param(next_url) if next_url else ""
    return sorted(repos, key=lambda repo: repo["full_name"])


def fetch_repo_items(client: GitHubClient, full_name: str) -> list[dict[str, Any]]:
    url = (
        f"{GITHUB_API}/repos/{full_name}/issues"
        "?state=all&per_page=100&sort=created&direction=asc"
    )
    items: list[dict[str, Any]] = []
    pages = 0
    while url:
        data, headers = client.request(url)
        if not isinstance(data, list):
            raise RuntimeError(f"Unexpected issues response for {full_name}: {data}")
        pages += 1
        items.extend(compact_github_item(full_name, item) for item in data)
        if pages % 50 == 0:
            print(f"    {full_name}: {len(items)} items", file=sys.stderr)
        if not data:
            break
        next_url = parse_link_header(headers.get("Link")).get("next")
        url = without_page_param(next_url) if next_url else ""
    return items


def extract_tag_date(node: dict[str, Any]) -> date | None:
    target = node.get("target") or {}
    committed = target.get("committedDate")
    if not committed:
        nested = target.get("target") or {}
        committed = nested.get("committedDate")
    if not committed:
        return None
    return parse_github_date(committed)


def fetch_django_releases(client: GitHubClient) -> list[dict[str, Any]]:
    releases: dict[str, dict[str, Any]] = {}
    cursor: str | None = None
    while True:
        data = client.graphql(
            TAG_QUERY, {"owner": "django", "repo": "django", "cursor": cursor}
        )
        refs = data["repository"]["refs"]
        for node in refs.get("nodes") or []:
            name = (node.get("name") or "").strip()
            match = VERSION_RE.match(name)
            if not match:
                continue
            released = extract_tag_date(node)
            if not released:
                continue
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
        page_info = refs.get("pageInfo") or {}
        if not page_info.get("hasNextPage"):
            break
        cursor = page_info.get("endCursor")
    return sorted(releases.values(), key=lambda item: (item["date"], item["version"]))


def trac_query_url(status: str, columns: list[str]) -> str:
    params: list[tuple[str, str]] = [
        ("status", status),
        ("max", "100000"),
        ("format", "csv"),
    ]
    params.extend(("col", column) for column in columns)
    return f"{TRAC_BASE}/query?{urllib.parse.urlencode(params)}"


def fetch_trac_rows(status: str, columns: list[str]) -> list[dict[str, str]]:
    url = trac_query_url(status, columns)
    _, _, raw = http_request(
        url,
        headers={"Accept": "text/csv", "User-Agent": USER_AGENT},
        timeout=120,
        retries=5,
    )
    text = raw.decode("utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def parse_trac_ticket(row: dict[str, str]) -> dict[str, Any]:
    created = parse_trac_date(row["Created"])
    modified_raw = (row.get("Modified") or "").strip()
    modified = parse_trac_date(modified_raw) if modified_raw else created
    status = (row.get("Status") or "").strip().lower()
    resolution = (row.get("Resolution") or "").strip().lower()
    return {
        "id": int(row.get("id") or 0),
        "created": created,
        "modified": modified,
        "status": status,
        "resolution": resolution,
        "type": normalize_trac_type(row.get("Type")),
        "has_patch": bool_flag(row.get("Has patch")),
        "needs_better_patch": bool_flag(row.get("Patch needs improvement")),
        "needs_tests": bool_flag(row.get("Needs tests")),
        "needs_docs": bool_flag(row.get("Needs documentation")),
        "easy": bool_flag(row.get("Easy pickings")),
        "owner": clean_person(row.get("Owner")),
        "reporter": clean_person(row.get("Reporter")),
        "component": (row.get("Component") or "").strip(),
        "priority": (row.get("priority") or row.get("Priority") or "").strip(),
        "severity": (row.get("Severity") or "").strip(),
        "keywords": (row.get("Keywords") or "").strip(),
        "stage": (row.get("Triage Stage") or "").strip(),
        "milestone": (row.get("milestone") or row.get("Milestone") or "").strip(),
        "version": (row.get("Version") or row.get("version") or "").strip(),
        "summary": (row.get("Summary") or "").strip(),
    }


def trac_events(items: Iterable[dict[str, Any]]) -> list[tuple[date, str]]:
    events: list[tuple[date, str]] = []
    for item in items:
        reporter = item.get("reporter")
        if reporter:
            events.append((item["created"], reporter))
        owner = item.get("owner")
        if owner and item.get("modified"):
            events.append((item["modified"], owner))
    return events


def build_trac_data(
    open_rows: list[dict[str, str]], closed_rows: list[dict[str, str]], today: date
) -> dict[str, Any]:
    open_items = [parse_trac_ticket(row) for row in open_rows]
    closed_items = [parse_trac_ticket(row) for row in closed_rows]
    all_items = open_items + closed_items

    if all_items:
        earliest = min(item["created"] for item in all_items)
        months = month_keys(earliest, today)
    else:
        months = []

    month_index = {key: index for index, key in enumerate(months)}
    size = len(months)

    opened = [0] * size
    closed = [0] * size
    closed_with_patch = [0] * size
    closed_without_patch = [0] * size
    contributor_sets = [set() for _ in range(size)]
    nf_opened = [0] * size
    nf_closed = [0] * size

    days = day_keys(today, 365)
    day_index = {key: index for index, key in enumerate(days)}
    daily_opened = [0] * len(days)
    daily_closed = [0] * len(days)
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
    closed_without_patch_total = sum(1 for item in closed_items if not item["has_patch"])
    closed_total = len(closed_items)

    resolutions: dict[str, dict[str, int]] = defaultdict(
        lambda: {"with_patch": 0, "without_patch": 0}
    )
    for item in closed_items:
        resolution = item["resolution"] or "unset"
        key = "with_patch" if item["has_patch"] else "without_patch"
        resolutions[resolution][key] += 1
    resolution_patch = [
        {
            "resolution": name,
            "with_patch": counts["with_patch"],
            "without_patch": counts["without_patch"],
            "total": counts["with_patch"] + counts["without_patch"],
        }
        for name, counts in sorted(
            resolutions.items(),
            key=lambda pair: -(pair[1]["with_patch"] + pair[1]["without_patch"]),
        )
    ]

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
        for name, count in Counter(item["component"] for item in open_items).most_common(12)
    ]
    keyword_counts = Counter(
        keyword.strip()
        for item in open_items
        for keyword in item["keywords"].split(",")
        if keyword.strip()
    )
    open_keywords = [
        {"keyword": name, "count": count} for name, count in keyword_counts.most_common(12)
    ]

    summary = {
        "total": len(all_items),
        "open": len(open_items),
        "closed": closed_total,
        "opened_30d": count_after(all_items, "created", today, 30),
        "closed_30d": count_after(closed_items, "modified", today, 30),
        "opened_90d": count_after(all_items, "created", today, 90),
        "closed_90d": count_after(closed_items, "modified", today, 90),
        "closed_with_patch": closed_with_patch_total,
        "closed_without_patch": closed_without_patch_total,
        "closed_without_patch_share": (
            round(closed_without_patch_total / closed_total, 4) if closed_total else None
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
        "open_by_status": dict(Counter(item["status"] or "unknown" for item in open_items)),
        "open_by_type": dict(Counter(item["type"] for item in open_items)),
        "open_by_stage": dict(
            Counter(item["stage"] or "Unset" for item in open_items)
        ),
        "open_top_components": open_components,
        "open_top_keywords": open_keywords,
        "active_contributors": active_counts(events, today),
    }

    monthly = {
        "dates": months,
        "opened": opened,
        "closed": closed,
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
        "closed_with_patch": daily_closed_with_patch,
        "closed_without_patch": daily_closed_without_patch,
    }
    return {
        "summary": summary,
        "monthly": monthly,
        "daily": daily,
        "resolution_patch": resolution_patch,
    }


def build_proposal_repo(
    repo_meta: dict[str, Any], items: list[dict[str, Any]], today: date
) -> dict[str, Any]:
    if items:
        earliest = min(item["created"] for item in items)
        months = month_keys(earliest, today)
    else:
        months = []
    month_index = {key: index for index, key in enumerate(months)}
    size = len(months)

    opened = [0] * size
    closed = [0] * size
    issue_opened = [0] * size
    issue_closed = [0] * size
    pr_opened = [0] * size
    pr_closed = [0] * size

    for item in items:
        created_key = month_key(item["created"])
        if created_key in month_index:
            index = month_index[created_key]
            opened[index] += 1
            if item["is_pr"]:
                pr_opened[index] += 1
            else:
                issue_opened[index] += 1
        closed_date = item.get("closed")
        if closed_date:
            closed_key = month_key(closed_date)
            if closed_key in month_index:
                index = month_index[closed_key]
                closed[index] += 1
                if item["is_pr"]:
                    pr_closed[index] += 1
                else:
                    issue_closed[index] += 1

    open_issues_series: list[int] = []
    open_prs_series: list[int] = []
    open_total_series: list[int] = []
    running_issues = 0
    running_prs = 0
    for index in range(size):
        running_issues += issue_opened[index] - issue_closed[index]
        running_prs += pr_opened[index] - pr_closed[index]
        open_issues_series.append(running_issues)
        open_prs_series.append(running_prs)
        open_total_series.append(running_issues + running_prs)

    open_items = [item for item in items if item.get("state") == "open"]
    open_items.sort(
        key=lambda item: (item.get("updated") or item["created"], item["created"]),
        reverse=True,
    )
    serialized_open = []
    for item in open_items[:50]:
        url_prefix = "pull" if item["is_pr"] else "issues"
        serialized_open.append(
            {
                "number": item["number"],
                "title": item["title"],
                "url": f"https://github.com/{item['repo']}/{url_prefix}/{item['number']}",
                "created": format_date(item["created"]),
                "updated": format_date(item["updated"]) if item.get("updated") else None,
                "labels": item["labels"],
                "is_pr": item["is_pr"],
                "author": item["author"],
                "comments": item["comments"],
            }
        )

    open_issue_count = sum(1 for item in open_items if not item["is_pr"])
    open_pr_count = sum(1 for item in open_items if item["is_pr"])
    closed_items = [item for item in items if item.get("state") == "closed"]

    return {
        "full_name": repo_meta.get("full_name") or (items[0]["repo"] if items else ""),
        "name": repo_meta.get("name") or "",
        "description": repo_meta.get("description") or "",
        "html_url": repo_meta.get("html_url")
        or f"https://github.com/{repo_meta.get('full_name', '')}",
        "summary": {
            "open_issues": open_issue_count,
            "open_prs": open_pr_count,
            "open_total": len(open_items),
            "closed_issues": sum(1 for item in closed_items if not item["is_pr"]),
            "closed_prs": sum(1 for item in closed_items if item["is_pr"]),
            "total": len(items),
            "opened_90d": count_after(items, "created", today, 90),
            "closed_90d": count_after(items, "closed", today, 90),
        },
        "monthly": {
            "dates": months,
            "opened": opened,
            "closed": closed,
            "open_issues": open_issues_series,
            "open_prs": open_prs_series,
            "open_total": open_total_series,
        },
        "open_items": serialized_open,
    }


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    temp.replace(path)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        default="site/data",
        help="Directory for dashboard JSON files (default: site/data)",
    )
    parser.add_argument(
        "--repos",
        help="Comma separated django/* repositories to fetch (development only)",
    )
    parser.add_argument(
        "--today",
        help="Override the UTC date in YYYY-MM-DD format (development only)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("GITHUB_TOKEN is required to update GitHub data")

    now = datetime.now(timezone.utc)
    today = date.fromisoformat(args.today) if args.today else now.date()
    generated_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    output_dir = Path(args.output)
    client = GitHubClient(token)

    print("Fetching django organization repositories...", file=sys.stderr)
    repos = fetch_org_repos(client)
    if args.repos:
        wanted = {name.strip() for name in args.repos.split(",") if name.strip()}
        repos = [repo for repo in repos if repo["full_name"] in wanted]
    if not repos:
        raise SystemExit("No repositories selected")

    print(f"Fetching issues and pull requests for {len(repos)} repositories...", file=sys.stderr)
    items_by_repo: dict[str, list[dict[str, Any]]] = {}
    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(fetch_repo_items, client, repo["full_name"]): repo
            for repo in repos
        }
        for future in as_completed(futures):
            repo = futures[future]
            full_name = repo["full_name"]
            items = future.result()
            items_by_repo[full_name] = items
            print(f"  {full_name}: {len(items)} items", file=sys.stderr)

    print("Fetching Django release tags...", file=sys.stderr)
    releases = fetch_django_releases(client)

    print("Fetching Trac tickets...", file=sys.stderr)
    open_rows = fetch_trac_rows("!closed", TRAC_OPEN_COLUMNS)
    closed_rows = fetch_trac_rows("closed", TRAC_CLOSED_COLUMNS)
    print(
        f"  Trac: {len(open_rows)} open, {len(closed_rows)} closed tickets",
        file=sys.stderr,
    )

    all_items = [item for items in items_by_repo.values() for item in items]
    django_items = items_by_repo.get("django/django", [])
    other_items = [item for item in all_items if item["repo"] != "django/django"]

    org_stats = aggregate_github_items(all_items, today)
    other_stats = aggregate_github_items(other_items, today)
    django_stats = aggregate_github_items(django_items, today)
    ai_stats = build_ai_stats(django_items, today)
    repo_summaries = [
        build_repo_summary(repo, items_by_repo.get(repo["full_name"], []), today)
        for repo in repos
    ]
    repos_by_name = {repo["full_name"]: repo for repo in repos}
    proposals = {
        repo_name: build_proposal_repo(
            repos_by_name.get(repo_name, {"full_name": repo_name, "name": repo_name.split("/")[-1]}),
            items_by_repo.get(repo_name, []),
            today,
        )
        for repo_name in PROPOSAL_REPOS
    }
    trac_data = build_trac_data(open_rows, closed_rows, today)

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
        },
        "repos": repo_summaries,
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
        },
    }

    write_json(output_dir / "github.json", github_payload)
    write_json(output_dir / "trac.json", trac_data)
    write_json(output_dir / "events.json", events_payload)
    write_json(output_dir / "proposals.json", {"generated_at": generated_at, "repos": proposals})
    write_json(output_dir / "meta.json", meta_payload)
    print(f"Wrote dashboard data to {output_dir}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
