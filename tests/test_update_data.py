import collections
import datetime as dt
import json
import os
import subprocess

import pytest
import update_data


class FakeGraphQLClient:
    def __init__(self, pages):
        self.pages = list(pages)
        self.queries = []

    def graphql(self, query, variables):
        self.queries.append((query, variables))
        return {"repository": {"pullRequests": self.pages.pop(0)}}


class TestFetchPullRequestMetrics:
    CUTOFF_DATE = dt.date(2024, 12, 20)

    @pytest.fixture
    def create_pull_request_node(self):
        def create_node(
            number: int,
            *,
            created_at: str,
            merged_at: str | None,
            updated_at: str,
        ) -> dict[str, object]:
            return {
                "number": number,
                "title": f"Fixed #{number} -- Updated code.",
                "baseRefName": "main",
                "additions": 10,
                "deletions": 2,
                "changedFiles": 2,
                "mergedAt": merged_at,
                "createdAt": created_at,
                "updatedAt": updated_at,
                "author": {"login": "maintainer"},
            }

        return create_node

    @staticmethod
    def create_page(nodes, *, has_next_page: bool = False) -> dict[str, object]:
        return {
            "nodes": nodes,
            "pageInfo": {
                "hasNextPage": has_next_page,
                "endCursor": "cursor" if has_next_page else None,
            },
        }

    def test_fetch_pull_request_metrics__include_pull_request_created_before_cutoff(
        self, create_pull_request_node
    ):
        client = FakeGraphQLClient(
            [
                self.create_page(
                    [
                        create_pull_request_node(
                            100,
                            created_at="2024-06-01T00:00:00Z",
                            merged_at="2025-01-15T00:00:00Z",
                            updated_at="2025-01-15T00:00:00Z",
                        )
                    ],
                    has_next_page=True,
                ),
                self.create_page(
                    [
                        create_pull_request_node(
                            101,
                            created_at="2024-01-01T00:00:00Z",
                            merged_at="2025-02-01T00:00:00Z",
                            updated_at="2025-02-01T00:00:00Z",
                        )
                    ]
                ),
            ]
        )

        metrics = update_data.fetch_pull_request_metrics(client, self.CUTOFF_DATE)

        assert set(metrics) == {100, 101}
        assert "UPDATED_AT" in client.queries[0][0]
        assert "updatedAt" in client.queries[0][0]

    def test_fetch_pull_request_metrics__exclude_pull_request_merged_before_cutoff(
        self, create_pull_request_node
    ):
        client = FakeGraphQLClient(
            [
                self.create_page(
                    [
                        create_pull_request_node(
                            200,
                            created_at="2024-01-01T00:00:00Z",
                            merged_at="2024-12-19T00:00:00Z",
                            updated_at="2024-12-19T00:00:00Z",
                        ),
                        create_pull_request_node(
                            201,
                            created_at="2024-01-01T00:00:00Z",
                            merged_at=None,
                            updated_at="2024-12-19T00:00:00Z",
                        ),
                    ]
                )
            ]
        )

        assert update_data.fetch_pull_request_metrics(client, self.CUTOFF_DATE) == {}


class TestCreateTicketAgeScatter:
    CUTOFF_DATE = dt.date(2024, 12, 20)
    TODAY_DATE = dt.date(2026, 12, 20)

    @pytest.fixture
    def create_closed_ticket_row(self):
        def create_row(
            ticket_id: int,
            *,
            created: str = "Jan 01, 2026, 12:00:00 PM",
            modified: str = "Jan 11, 2026, 12:00:00 PM",
            resolution: str = "fixed",
        ) -> dict[str, str]:
            return {
                "id": str(ticket_id),
                "Created": created,
                "Modified": modified,
                "Status": "closed",
                "Resolution": resolution,
                "Type": "Bug",
                "Has patch": "1",
                "Patch needs improvement": "0",
                "Needs tests": "0",
                "Needs documentation": "0",
                "Easy pickings": "0",
                "Owner": "maintainer",
                "Reporter": "reporter",
                "Component": "Core (Other)",
            }

        return create_row

    @pytest.fixture
    def create_pull_request_metric(self):
        def create_metric(
            number: int,
            title: str,
            *,
            merged: dt.date,
            additions: int = 10,
            deletions: int = 2,
            changed_files: int = 2,
            author: str | None = "maintainer",
            base_branch: str = "main",
        ) -> dict[str, object]:
            return {
                "pull_request_number": number,
                "title": title,
                "base_branch": base_branch,
                "additions": additions,
                "deletions": deletions,
                "changed_files": changed_files,
                "merged": merged,
                "created": merged,
                "author": author,
            }

        return create_metric

    def test_create_ticket_age_scatter__match_fixed_ticket_reference(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_ticket_age_scatter(
            [
                create_closed_ticket_row(
                    35514,
                    created="May 01, 2026, 12:00:00 PM",
                    modified="May 11, 2026, 12:00:00 PM",
                ),
                create_closed_ticket_row(
                    21231,
                    created="Jan 01, 2025, 12:00:00 PM",
                    modified="Feb 01, 2025, 12:00:00 PM",
                ),
            ],
            {
                21244: create_pull_request_metric(
                    21244,
                    "Isolated commits from PR #21231 -- Fixed #35514 -- Implemented dictionary-based EMAIL_PROVIDERS.",
                    merged=dt.date(2026, 5, 8),
                    additions=106,
                    deletions=91,
                    changed_files=2,
                    author="felixxm",
                ),
            },
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )

        assert points == [
            {
                "ticket_id": 35514,
                "pull_request": 21244,
                "author": "felixxm",
                "merged_on": "2026-05-08",
                "ticket_age_days": 10.0,
                "lines_of_code": 197,
                "changed_files": 2,
            }
        ]

    def test_create_ticket_age_scatter__exclude_non_fixing_and_non_main_pull_requests(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_ticket_age_scatter(
            [
                create_closed_ticket_row(100),
                create_closed_ticket_row(101),
                create_closed_ticket_row(102),
                create_closed_ticket_row(103),
                create_closed_ticket_row(104),
                create_closed_ticket_row(105, resolution="invalid"),
            ],
            {
                1: create_pull_request_metric(
                    1, "Refs #100 -- Refactored email docs.", merged=dt.date(2026, 1, 1)
                ),
                2: create_pull_request_metric(
                    2,
                    "[5.2.x] Fixed #101 -- Backported change.",
                    merged=dt.date(2026, 1, 2),
                    base_branch="stable/5.2.x",
                ),
                3: create_pull_request_metric(
                    3,
                    "[5.2.x] Fixed #102 -- Backported change.",
                    merged=dt.date(2026, 1, 3),
                ),
                4: create_pull_request_metric(
                    4,
                    'Reverted "Fixed #103 -- Reverted change."',
                    merged=dt.date(2026, 1, 4),
                ),
                5: create_pull_request_metric(
                    5,
                    "Fixed #104 -- Change on a stable branch.",
                    merged=dt.date(2026, 1, 5),
                    base_branch="stable/5.1.x",
                ),
                6: create_pull_request_metric(
                    6,
                    "Fixed #105 -- Change for an invalid ticket.",
                    merged=dt.date(2026, 1, 6),
                ),
                7: create_pull_request_metric(
                    7,
                    "Fixed #99999 -- Change for an unknown ticket.",
                    merged=dt.date(2026, 1, 7),
                ),
            },
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )

        assert points == []

    def test_create_ticket_age_scatter__deduplicate_ticket_to_latest_main_pull_request(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_ticket_age_scatter(
            [
                create_closed_ticket_row(
                    36620,
                    created="Jan 01, 2025, 12:00:00 PM",
                    modified="Jan 21, 2025, 12:00:00 PM",
                ),
            ],
            {
                19777: create_pull_request_metric(
                    19777,
                    "Fixed #36620 -- Added coverage workflow to comment coverage summary.",
                    merged=dt.date(2025, 11, 21),
                    additions=100,
                    deletions=51,
                ),
                20302: create_pull_request_metric(
                    20302,
                    "Fixed #36620 -- Fixed workflow to summarize coverage in PRs.",
                    merged=dt.date(2025, 12, 4),
                    additions=100,
                    deletions=49,
                    changed_files=3,
                ),
                21236: create_pull_request_metric(
                    21236,
                    "Refs #36620 -- Mentioned coverage workflow uses PostgreSQL.",
                    merged=dt.date(2026, 5, 6),
                    additions=8,
                    deletions=0,
                ),
            },
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )

        assert points == [
            {
                "ticket_id": 36620,
                "pull_request": 20302,
                "author": "maintainer",
                "merged_on": "2025-12-04",
                "ticket_age_days": 20.0,
                "lines_of_code": 149,
                "changed_files": 3,
            }
        ]

    def test_create_ticket_age_scatter__match_multiple_fixed_ticket_references(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_ticket_age_scatter(
            [
                create_closed_ticket_row(36843),
                create_closed_ticket_row(36793),
                create_closed_ticket_row(27489),
                create_closed_ticket_row(37519),
                create_closed_ticket_row(31317),
            ],
            {
                1001: create_pull_request_metric(
                    1001,
                    'Fixed #36843, #36793 -- Reverted "Fixed #27489 -- Renamed permissions."',
                    merged=dt.date(2026, 1, 8),
                ),
                1002: create_pull_request_metric(
                    1002,
                    "Fixed #37519, Refs #31317 -- Preserved unrelated deferred SQL.",
                    merged=dt.date(2026, 1, 9),
                ),
            },
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )

        assert {point["ticket_id"] for point in points} == {36843, 36793, 37519}
        assert len(points) == 3

    def test_create_ticket_age_scatter__exclude_zero_line_changes(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_ticket_age_scatter(
            [create_closed_ticket_row(36789)],
            {
                20387: create_pull_request_metric(
                    20387,
                    "Fixes #36789 -- Added missing .pdf version of contribution_process.svg.",
                    merged=dt.date(2025, 12, 11),
                    additions=0,
                    deletions=0,
                    changed_files=1,
                ),
            },
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )

        assert points == []

    def test_create_ticket_age_scatter__clamp_same_hour_ticket_age(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_ticket_age_scatter(
            [
                create_closed_ticket_row(
                    37000,
                    created="Jan 01, 2026, 12:00:00 PM",
                    modified="Jan 01, 2026, 12:00:00 PM",
                ),
            ],
            {
                21000: create_pull_request_metric(
                    21000,
                    "Fixed #37000 -- Fixed same-hour ticket.",
                    merged=dt.date(2026, 1, 2),
                ),
            },
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )

        assert points[0]["ticket_age_days"] == round(1 / 24, 4)

    def test_create_ticket_age_scatter__include_post_closure_edits(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        """
        Document post-closure edits that increase ticket age for tickets #36052 and #35444.

        Ticket #36052 closed on 2025-01-03 after creation on 2025-01-01. Trac
        Modified is 2025-05-06. Ticket #35444 closed on 2025-03-03 after
        creation on 2024-05-11. Trac Modified is 2026-02-10. The proxy counts
        these edits as ticket age.
        """
        points = update_data.create_ticket_age_scatter(
            [
                create_closed_ticket_row(
                    36052,
                    created="Jan 01, 2025, 12:00:00 PM",
                    modified="May 06, 2025, 12:00:00 PM",
                ),
                create_closed_ticket_row(
                    35444,
                    created="May 11, 2024, 12:00:00 PM",
                    modified="Feb 10, 2026, 12:00:00 PM",
                ),
            ],
            {
                21001: create_pull_request_metric(
                    21001,
                    "Fixed #36052 -- Fixed first ticket.",
                    merged=dt.date(2025, 1, 5),
                ),
                21002: create_pull_request_metric(
                    21002,
                    "Fixed #35444 -- Fixed second ticket.",
                    merged=dt.date(2025, 3, 5),
                ),
            },
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )

        assert [point["ticket_age_days"] for point in points] == [125.0, 640.0]


class TestDjangoFellowship:
    @pytest.mark.parametrize(
        ("login", "reviewed_at", "expected"),
        [
            ("felixxm", dt.date(2019, 3, 31), False),
            ("felixxm", dt.date(2019, 4, 1), True),
            ("felixxm", dt.date(2024, 3, 31), True),
            ("felixxm", dt.date(2024, 4, 1), False),
            ("nessita", dt.date(2023, 3, 31), False),
            ("nessita", dt.date(2023, 4, 1), True),
            ("jacobtylerwalls", dt.date(2025, 8, 24), False),
            ("jacobtylerwalls", dt.date(2025, 8, 25), True),
        ],
    )
    def test_is_paid_fellow__match_term_dates(self, login, reviewed_at, expected):
        assert (
            update_data.DjangoFellowship.is_paid_fellow(login, reviewed_at) is expected
        )


class TestCreateReviewsData:
    def test_create_reviews_data__count_fellow_reviews_during_term(self):
        data = update_data.create_reviews_data(
            {
                1: [
                    {"date": dt.date(2024, 3, 31), "reviewer": "FelixXM"},
                    {"date": dt.date(2024, 4, 1), "reviewer": "felixxm"},
                    {"date": dt.date(2024, 4, 2), "reviewer": "nessita"},
                    {"date": dt.date(2024, 4, 3), "reviewer": "sarahboyce"},
                ]
            },
            {"felixxm", "nessita"},
            dt.date(2024, 3, 1),
            dt.date(2024, 4, 30),
        )

        assert data["summary"]["by_group"] == {
            "fellows": 3,
            "org_members": 1,
            "non_members": 0,
        }
        assert data["summary"]["by_group_90d"] == {
            "fellows": 3,
            "org_members": 1,
            "non_members": 0,
        }
        assert data["monthly"] == {
            "dates": ["2024-03", "2024-04"],
            "fellows": [1, 2],
            "org_members": [0, 1],
            "non_members": [0, 0],
            "reviewers": [1, 3],
            "pull_requests_with_reviews": [1, 1],
            "pull_requests_reviewed_by_fellows": [1, 1],
        }
        assert data["summary"]["pull_requests_with_reviews_90d"] == 1
        assert data["summary"]["pull_requests_reviewed_by_fellows_90d"] == 1

    def test_create_reviews_data__respect_fellow_term_boundaries(self):
        data = update_data.create_reviews_data(
            {
                1: [
                    {"date": dt.date(2023, 3, 31), "reviewer": "nessita"},
                    {"date": dt.date(2023, 4, 1), "reviewer": "nessita"},
                    {"date": dt.date(2023, 3, 31), "reviewer": "carltongibson"},
                    {"date": dt.date(2023, 4, 1), "reviewer": "carltongibson"},
                ]
            },
            {"carltongibson", "nessita"},
            dt.date(2023, 3, 1),
            dt.date(2023, 4, 30),
        )

        assert data["summary"]["by_group"] == {
            "fellows": 2,
            "org_members": 2,
            "non_members": 0,
        }
        assert data["monthly"] == {
            "dates": ["2023-03", "2023-04"],
            "fellows": [1, 1],
            "org_members": [1, 1],
            "non_members": [0, 0],
            "reviewers": [2, 2],
            "pull_requests_with_reviews": [1, 1],
            "pull_requests_reviewed_by_fellows": [1, 1],
        }


class TestCreateFellowshipData:
    CUTOFF_DATE = dt.date(2024, 1, 1)
    TODAY_DATE = dt.date(2024, 4, 30)

    @staticmethod
    def create_ticket_row(
        ticket_id: int,
        *,
        status: str = "closed",
        stage: str = "Accepted",
        owner: str = "Other Owner",
        created: str = "Jan 01, 2024, 12:00:00 PM",
        modified: str = "Jan 02, 2024, 12:00:00 PM",
    ) -> dict[str, str]:
        return {
            "id": str(ticket_id),
            "Created": created,
            "Modified": modified,
            "Status": status,
            "Resolution": "fixed" if status == "closed" else "",
            "Type": "Bug",
            "Has patch": "0",
            "Patch needs improvement": "0",
            "Needs tests": "0",
            "Needs documentation": "0",
            "Easy pickings": "0",
            "Owner": owner,
            "Reporter": "reporter",
            "Component": "Core (Other)",
            "Severity": "Normal",
            "Keywords": "",
            "Triage Stage": stage,
            "Version": "5.2",
            "Summary": "Example",
        }

    def test_create_fellowship_data__count_work_during_fellow_terms(self):
        reviews = update_data.create_reviews_data(
            {
                1: [
                    {"date": dt.date(2024, 1, 15), "reviewer": "nessita"},
                    {"date": dt.date(2024, 4, 10), "reviewer": "nessita"},
                ],
                2: [
                    {"date": dt.date(2024, 1, 16), "reviewer": "orgmember"},
                    {"date": dt.date(2024, 4, 11), "reviewer": "sarahboyce"},
                ],
                3: [
                    {"date": dt.date(2024, 3, 15), "reviewer": "felixxm"},
                    {"date": dt.date(2024, 4, 12), "reviewer": "orgmember"},
                ],
                4: [
                    {"date": dt.date(2024, 4, 15), "reviewer": "felixxm"},
                ],
            },
            {"orgmember"},
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )
        security = {
            "cves": {
                "summary": {
                    "published_90d": 2,
                    "published_previous_90d": 1,
                },
                "monthly": {
                    "dates": ["2024-01", "2024-02", "2024-03", "2024-04"],
                    "published": [1, 0, 1, 1],
                },
            },
            "trac_not_security": {
                "summary": {
                    "opened_90d": 3,
                    "opened_previous_90d": 1,
                },
                "monthly": {
                    "dates": ["2024-01", "2024-02", "2024-03", "2024-04"],
                    "opened": [1, 0, 1, 2],
                },
            },
        }

        data = update_data.create_fellowship_data(
            [
                self.create_ticket_row(
                    1,
                    status="new",
                    stage="Accepted",
                    owner="Sarah Boyce",
                    created="Apr 10, 2024, 12:00:00 PM",
                    modified="Apr 20, 2024, 12:00:00 PM",
                ),
                self.create_ticket_row(
                    2,
                    status="new",
                    stage="Ready for checkin",
                    owner="Natalia Bidart",
                    created="Apr 11, 2024, 12:00:00 PM",
                    modified="Apr 21, 2024, 12:00:00 PM",
                ),
                self.create_ticket_row(
                    3,
                    status="new",
                    stage="Someday/Maybe",
                    owner="Mariusz Felisiak",
                    created="Apr 12, 2024, 12:00:00 PM",
                    modified="Apr 22, 2024, 12:00:00 PM",
                ),
                self.create_ticket_row(
                    4,
                    status="new",
                    stage="Unreviewed",
                    owner="Other Owner",
                    created="Apr 13, 2024, 12:00:00 PM",
                    modified="Apr 23, 2024, 12:00:00 PM",
                ),
            ],
            [
                self.create_ticket_row(
                    5,
                    owner="Natalia Bidart",
                    created="Jan 10, 2024, 12:00:00 PM",
                    modified="Jan 22, 2024, 12:00:00 PM",
                ),
                self.create_ticket_row(
                    6,
                    owner="Mariusz Felisiak",
                    created="Mar 01, 2024, 12:00:00 PM",
                    modified="Mar 12, 2024, 12:00:00 PM",
                ),
                self.create_ticket_row(
                    7,
                    owner="Natalia Bidart",
                    created="Apr 01, 2024, 12:00:00 PM",
                    modified="Apr 6, 2024, 12:00:00 PM",
                ),
                self.create_ticket_row(
                    8,
                    owner="Mariusz Felisiak",
                    created="Apr 02, 2024, 12:00:00 PM",
                    modified="Apr 12, 2024, 12:00:00 PM",
                ),
                self.create_ticket_row(
                    9,
                    owner="Other Owner",
                    created="Apr 03, 2024, 12:00:00 PM",
                    modified="Apr 13, 2024, 12:00:00 PM",
                ),
            ],
            reviews,
            security,
            self.CUTOFF_DATE,
            self.TODAY_DATE,
        )

        assert data["summary"] == {
            "current_fellows": 2,
            "former_fellows": 5,
            "last_90d": {
                "work_items": 15,
                "work_items_previous_90d": 4,
                "pull_requests_reviewed": 3,
                "pull_requests_reviewed_share": 0.75,
                "pull_requests_reviewed_previous_90d": 1,
                "review_submissions": 3,
                "review_submissions_previous_90d": 1,
                "trac_tickets_triaged": 7,
                "trac_tickets_triaged_previous_90d": 1,
                "trac_tickets_updated": 7,
                "trac_tickets_updated_previous_90d": 1,
                "cve_advisories": 2,
                "cve_advisories_previous_90d": 1,
                "not_security_tickets": 3,
                "not_security_tickets_previous_90d": 1,
                "security_work": 5,
                "security_work_previous_90d": 2,
            },
            "totals": {
                "pull_requests_reviewed": 4,
                "review_submissions": 4,
                "trac_tickets_triaged": 8,
                "trac_tickets_updated": 8,
                "cve_advisories": 3,
                "not_security_tickets": 4,
                "security_work": 7,
                "work_items": 19,
            },
        }
        assert data["monthly"] == {
            "dates": ["2024-01", "2024-02", "2024-03", "2024-04"],
            "pull_requests_reviewed": [1, 0, 1, 2],
            "review_submissions": [1, 0, 1, 2],
            "trac_tickets_triaged": [1, 0, 1, 6],
            "trac_tickets_updated": [1, 0, 1, 6],
            "cve_advisories": [1, 0, 1, 1],
            "not_security_tickets": [1, 0, 1, 2],
            "security_work": [2, 0, 2, 3],
        }
        terms_by_login = {term["login"]: term for term in data["terms"]}
        assert terms_by_login["nessita"] == {
            "login": "nessita",
            "name": "Natalia Bidart",
            "is_current": True,
            "terms": [{"started_at": "2023-04-01", "ended_at": None}],
        }
        assert terms_by_login["felixxm"] == {
            "login": "felixxm",
            "name": "Mariusz Felisiak",
            "is_current": False,
            "terms": [{"started_at": "2019-04-01", "ended_at": "2024-03-31"}],
        }


class TestParseTracKeywords:
    def test_parse_trac_keywords__split_on_commas_and_whitespace(self):
        assert update_data.parse_trac_keywords(" admin, security\tfoo  bar, , ") == [
            "admin",
            "security",
            "foo",
            "bar",
        ]

    def test_parse_trac_keywords__drop_empty_entries(self):
        assert update_data.parse_trac_keywords(" , ") == []


class TestCountTracKeywords:
    def test_count_trac_keywords__combine_case_variants_and_keep_spelling(self):
        items = [
            {"keywords": "admin, not-security oracle, CompositePrimaryKey"},
            {"keywords": "Admin  oracle,Oracle"},
            {"keywords": "accessibility, ,"},
            {"keywords": "accessibility"},
        ]

        assert update_data.count_trac_keywords(items) == [
            {"keyword": "oracle", "count": 3},
            {"keyword": "admin", "count": 2},
            {"keyword": "accessibility", "count": 2},
            {"keyword": "not-security", "count": 1},
            {"keyword": "CompositePrimaryKey", "count": 1},
        ]

    def test_count_trac_keywords__limit_to_twelve(self):
        items = [{"keywords": " ".join(f"keyword{index}" for index in range(15))}]

        assert len(update_data.count_trac_keywords(items)) == 12


class TestCleanTracType:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("Bug", "Bug"),
            ("defect", "Bug"),
            ("défaut", "Bug"),
            ("Défaut", "Bug"),
            ("bug / defect", "Bug"),
            ("New feature", "New feature"),
            ("enhancement", "New feature"),
            ("Cleanup/optimization", "Cleanup/optimization"),
            ("task", "Cleanup/optimization"),
            ("Uncategorized", "Uncategorized"),
            ("", "Uncategorized"),
            ("Other", "Other"),
            ("legacy value", "legacy value"),
        ],
    )
    def test_clean_trac_type__map_legacy_values(self, value, expected):
        assert update_data.clean_trac_type(value) == expected


class TestCreateTracData:
    @staticmethod
    def create_ticket_row(
        ticket_id: int,
        *,
        status: str = "new",
        ticket_type: str = "Bug",
        keywords: str = "",
        created: str = "Jan 01, 2026, 12:00:00 PM",
        modified: str = "Jan 02, 2026, 12:00:00 PM",
        resolution: str | None = None,
    ) -> dict[str, str]:
        return {
            "id": str(ticket_id),
            "Created": created,
            "Modified": modified,
            "Status": status,
            "Resolution": resolution
            if resolution is not None
            else ("fixed" if status == "closed" else ""),
            "Type": ticket_type,
            "Has patch": "0",
            "Patch needs improvement": "0",
            "Needs tests": "0",
            "Needs documentation": "0",
            "Easy pickings": "0",
            "Owner": "owner",
            "Reporter": "reporter",
            "Component": "Core (Other)",
            "Severity": "Normal",
            "Keywords": keywords,
            "Triage Stage": "Unreviewed",
            "Version": "5.2",
            "Summary": "Example",
        }

    def test_create_trac_data__count_keywords_and_map_types(self):
        data = update_data.create_trac_data(
            [
                self.create_ticket_row(
                    1, ticket_type="défaut", keywords="admin, oracle"
                ),
                self.create_ticket_row(
                    2, ticket_type="defect", keywords="Admin Oracle"
                ),
                self.create_ticket_row(
                    3,
                    ticket_type="Cleanup/optimization",
                    keywords="accessibility admin",
                ),
            ],
            [
                self.create_ticket_row(
                    4,
                    status="closed",
                    ticket_type="défaut",
                    modified="Dec 15, 2026, 12:00:00 PM",
                ),
                self.create_ticket_row(
                    5,
                    status="closed",
                    modified="Aug 01, 2026, 12:00:00 PM",
                ),
            ],
            dt.date(2026, 12, 20),
        )

        assert data["summary"]["open_top_keywords"] == [
            {"keyword": "admin", "count": 3},
            {"keyword": "oracle", "count": 2},
            {"keyword": "accessibility", "count": 1},
        ]
        assert data["summary"]["open_by_type"] == {
            "Bug": 2,
            "Cleanup/optimization": 1,
        }

    TODAY = dt.date(2026, 3, 10)

    def test_create_trac_data__count_not_security_tickets(self):
        data = update_data.create_trac_data(
            [
                self.create_ticket_row(
                    1,
                    created="Jan 10, 2026, 12:00:00 PM",
                    modified="Jan 10, 2026, 12:00:00 PM",
                    keywords="not-security, security",
                ),
                self.create_ticket_row(
                    2,
                    created="Jan 11, 2026, 12:00:00 PM",
                    modified="Jan 11, 2026, 12:00:00 PM",
                    keywords="SECURITY",
                ),
            ],
            [
                self.create_ticket_row(
                    3,
                    created="Dec 20, 2025, 12:00:00 PM",
                    modified="Feb 10, 2026, 12:00:00 PM",
                    status="closed",
                    resolution="fixed",
                    keywords="Hardening, not-security",
                ),
                self.create_ticket_row(
                    4,
                    created="Jan 05, 2026, 12:00:00 PM",
                    modified="Mar 05, 2026, 12:00:00 PM",
                    status="closed",
                    resolution="wontfix",
                    keywords="not-security",
                ),
                self.create_ticket_row(
                    5,
                    created="Jan 06, 2026, 12:00:00 PM",
                    modified="Mar 06, 2026, 12:00:00 PM",
                    status="closed",
                    resolution="fixed",
                    keywords="databasecache",
                ),
                self.create_ticket_row(
                    6,
                    created="Dec 01, 2025, 12:00:00 PM",
                    modified="Dec 05, 2025, 12:00:00 PM",
                    status="closed",
                    resolution="fixed",
                ),
            ],
            self.TODAY,
        )

        assert data["not_security"]["summary"] == {
            "total": 3,
            "open": 1,
            "opened_90d": 3,
            "opened_previous_90d": 0,
            "closed_90d": 2,
            "closed_previous_90d": 0,
            "fixed_total": 1,
            "fixed_90d": 1,
            "fixed_previous_90d": 0,
        }
        assert data["not_security"]["monthly"] == {
            "dates": ["2025-12", "2026-01", "2026-02", "2026-03"],
            "opened": [1, 2, 0, 0],
            "closed": [0, 0, 1, 1],
            "fixed": [0, 0, 1, 0],
            "closed_other": [0, 0, 0, 1],
            "open_total": [1, 3, 2, 1],
        }
        assert data["summary"]["open_top_keywords"] == [
            {"keyword": "security", "count": 2},
            {"keyword": "not-security", "count": 1},
        ]


class CodeHistoryRepository:
    def __init__(self, path):
        self.path = path
        self.git_executable = update_data.require_git_executable()
        self.environment = os.environ.copy()
        self.environment.update(
            {
                "GIT_AUTHOR_NAME": "Test Author",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test Author",
                "GIT_COMMITTER_EMAIL": "test@example.com",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_SYSTEM": os.devnull,
            }
        )
        self.path.mkdir()
        self.run("init", "--initial-branch=main")
        self.run("config", "user.name", "Test Author")
        self.run("config", "user.email", "test@example.com")
        self.run("config", "commit.gpgsign", "false")

    def run(self, *args):
        return subprocess.run(  # noqa: S603
            [self.git_executable, "-C", str(self.path), *args],
            check=True,
            capture_output=True,
            text=True,
            env=self.environment,
        ).stdout.strip()

    def create_commit_environment(self, *, committed_at, author, email=None):
        environment = self.environment.copy()
        commit_email = email or f"{author.lower().replace(' ', '.')}@example.com"
        environment.update(
            {
                "GIT_AUTHOR_DATE": committed_at,
                "GIT_COMMITTER_DATE": committed_at,
                "GIT_AUTHOR_NAME": author,
                "GIT_AUTHOR_EMAIL": commit_email,
                "GIT_COMMITTER_NAME": author,
                "GIT_COMMITTER_EMAIL": commit_email,
            }
        )
        return environment

    def commit(
        self,
        content,
        message,
        *,
        committed_at,
        author,
        email=None,
        file_path="django/app.py",
    ):
        target = self.path / file_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self.run("add", file_path)
        subprocess.run(  # noqa: S603
            [self.git_executable, "-C", str(self.path), "commit", "-m", message],
            check=True,
            capture_output=True,
            text=True,
            env=self.create_commit_environment(
                committed_at=committed_at,
                author=author,
                email=email,
            ),
        )
        return self.run("rev-parse", "HEAD")

    def merge(
        self,
        branch,
        message,
        *,
        committed_at,
        author,
        email=None,
    ):
        subprocess.run(  # noqa: S603
            [
                self.git_executable,
                "-C",
                str(self.path),
                "merge",
                "--no-ff",
                "-m",
                message,
                branch,
            ],
            check=True,
            capture_output=True,
            text=True,
            env=self.create_commit_environment(
                committed_at=committed_at,
                author=author,
                email=email,
            ),
        )
        return self.run("rev-parse", "HEAD")


class TestCreateCodeHistoryData:
    @staticmethod
    def create_release_repository(tmp_path):
        repository = CodeHistoryRepository(tmp_path / "repository")
        release_1_0 = repository.commit(
            "first = 1\nsecond = 2\n",
            "Django 1.0",
            committed_at="2024-01-01T00:00:00Z",
            author="First Author",
        )
        repository.run("tag", "1.0")
        repository.commit(
            "first = 1\nsecond = 2\nfeature = 3\n",
            "Add 1.1 feature",
            committed_at="2024-02-01T00:00:00Z",
            author="Feature Author",
        )
        repository.run("branch", "stable/1.1.x")
        repository.run("checkout", "stable/1.1.x")
        release_1_1 = repository.commit(
            "first = 1\nsecond = 2\nfeature = 3\nfix = 4\n",
            "Fix 1.1 issue",
            committed_at="2024-04-01T00:00:00Z",
            author="Fix Author",
        )
        repository.run("tag", "1.1")
        repository.run("tag", "1.1.1")
        repository.run("tag", "1.1rc1")
        repository.run("checkout", "main")
        repository.commit(
            "first = 1\nsecond = 2\nfeature = 3\nfix = 4\npre = 5\n",
            "Start next release",
            committed_at="2024-03-01T00:00:00Z",
            author="Pre Author",
        )
        repository.commit(
            "first = 1\nsecond = 2\nfeature = 3\nfix = 4\npre = 5\npost = 6\n",
            "Post release work",
            committed_at="2024-05-01T00:00:00Z",
            author="Post Author",
        )
        return repository, release_1_0, release_1_1

    def test_create_code_history_data__use_final_release_tags_for_snapshots(
        self, tmp_path
    ):
        repository, release_1_0, release_1_1 = self.create_release_repository(tmp_path)

        versions, snapshot_commit_shas, release_base_commit_shas = (
            update_data.collect_feature_releases(repository.path)
        )
        assert versions == ["1.0", "1.1"]
        assert snapshot_commit_shas == [release_1_0, release_1_1]
        assert release_base_commit_shas != snapshot_commit_shas

        code_half_life, contributor_tenure, _ = update_data.create_code_history_data(
            repository.path, "2026-01-01T00:00:00Z"
        )
        assert code_half_life["shipped_kloc"] == [0.002, 0.002, 0.001]
        assert code_half_life["survival_kloc"] == [
            [0.002, 0.002, 0.002],
            [None, 0.002, 0.002],
            [None, None, 0.001],
        ]
        assert contributor_tenure["release_contributor_counts"] == [1, 2, 1]

    def test_create_code_history_data__resume_main_updates(self, tmp_path):
        repository, _, _ = self.create_release_repository(tmp_path)
        _, _, cached_state = update_data.create_code_history_data(
            repository.path, "2026-01-01T00:00:00Z"
        )
        repository.commit(
            "first = 1\nsecond = 2\nfeature = 3\nfix = 4\npre = 5\npost = 6\nlater = 7\n",
            "Later post release work",
            committed_at="2024-06-01T00:00:00Z",
            author="Later Author",
        )

        code_half_life, contributor_tenure, _ = update_data.create_code_history_data(
            repository.path, "2026-01-02T00:00:00Z", cached_state
        )
        full_half_life, full_tenure, _ = update_data.create_code_history_data(
            repository.path, "2026-01-02T00:00:00Z"
        )
        assert code_half_life == full_half_life
        assert contributor_tenure == full_tenure
        assert code_half_life["shipped_kloc"] == [0.002, 0.002, 0.002]
        assert contributor_tenure["release_contributor_counts"] == [1, 2, 2]

    def test_create_code_history_data__attribute_ignored_formatting_commit_lines(
        self, tmp_path
    ):
        repository = CodeHistoryRepository(tmp_path / "repository")
        repository.commit(
            "first = 1\nsecond = 2\n",
            "Django 1.0",
            committed_at="2024-01-01T00:00:00Z",
            author="First Author",
        )
        repository.run("tag", "1.0")
        repository.commit(
            "first = 1\nsecond = 2\nfeature = 3\n",
            "Add 1.1 feature",
            committed_at="2024-02-01T00:00:00Z",
            author="Feature Author",
        )
        formatting_commit = repository.commit(
            "first = 1\nsecond = 2\nsecond_details = 20\nfeature = 3\n",
            "Format code",
            committed_at="2024-02-15T00:00:00Z",
            author="Format Author",
        )
        repository.commit(
            formatting_commit + "\n",
            "Ignore formatting revision",
            committed_at="2024-02-16T00:00:00Z",
            author="Ignore Author",
            file_path=".git-blame-ignore-revs",
        )
        repository.run("tag", "1.1")

        code_half_life, _, cached_state = update_data.create_code_history_data(
            repository.path, "2026-01-01T00:00:00Z"
        )
        assert code_half_life["shipped_kloc"] == [0.002, 0.002, 0.0]
        assert code_half_life["survival_kloc"] == [
            [0.002, 0.002, 0.002],
            [None, 0.002, 0.002],
            [None, None, 0.0],
        ]
        replay_state = cached_state["replay"]
        assert all(
            origin is not None
            for origins in replay_state["file_origins"].values()
            for origin in origins
        )
        assert sum(replay_state["alive_line_counts"].values()) == 4

    @staticmethod
    def create_formatting_release_repository(tmp_path):
        repository = CodeHistoryRepository(tmp_path / "repository")
        base_source = (
            "def first():\n"
            "    return 1\n"
            "\n"
            "def second():\n"
            "    return 2\n"
            "\n"
            "def calculate(a, b, c, d):\n"
            '    return call(a, b, c, d, "long argument one", "long argument two")\n'
        )
        base_commit = repository.commit(
            base_source,
            "Django 1.0",
            committed_at="2024-01-01T00:00:00Z",
            author="First Author",
        )
        repository.run("tag", "1.0")
        feature_commit = repository.commit(
            base_source
            + "".join(f"feature_one_{index:02d} = {index}\n" for index in range(1, 21)),
            "Add 1.1 feature",
            committed_at="2024-02-01T00:00:00Z",
            author="Feature Author",
        )
        formatted_source = (
            "def first():\n"
            "    return 1\n"
            "\n"
            "def second():\n"
            "    return 2\n"
            "\n"
            "def calculate(a, b, c, d):\n"
            "    return call(\n"
            "        a,\n"
            "        b,\n"
            "        c,\n"
            "        d,\n"
            '        "long argument one",\n'
            '        "long argument two",\n'
            "    )\n"
        )
        formatting_commit = repository.commit(
            formatted_source
            + "".join(f"feature_one_{index:02d} = {index}\n" for index in range(1, 21)),
            "Format code",
            committed_at="2024-02-15T00:00:00Z",
            author="Format Author",
        )
        repository.commit(
            formatting_commit + "\n",
            "Ignore formatting revision",
            committed_at="2024-02-16T00:00:00Z",
            author="Ignore Author",
            file_path=".git-blame-ignore-revs",
        )
        repository.run("tag", "1.1")
        release_1_2 = repository.commit(
            formatted_source
            + "feature_one_01 = 1\n"
            + "".join(f"feature_two_{index:02d} = {index}\n" for index in range(1, 21)),
            "Add 1.2 feature",
            committed_at="2024-03-01T00:00:00Z",
            author="Feature Two Author",
        )
        repository.run("tag", "1.2")
        release_1_3_source = (
            formatted_source
            + "feature_one_01 = 1\n"
            + "feature_two_01 = 1\n"
            + "".join(f"feature_three_{index:02d} = {index}\n" for index in range(1, 6))
        )
        release_1_3 = repository.commit(
            release_1_3_source,
            "Add 1.3 feature",
            committed_at="2024-04-01T00:00:00Z",
            author="Feature Three Author",
        )
        repository.run("tag", "1.3")
        main_commit = repository.commit(
            release_1_3_source
            + "".join(f"main_change_{index:02d} = {index}\n" for index in range(1, 79)),
            "Post release work",
            committed_at="2024-05-01T00:00:00Z",
            author="Post Author",
        )
        return repository, {
            base_commit: "1.0",
            feature_commit: "1.1",
            formatting_commit: "1.1",
            release_1_2: "1.2",
            release_1_3: "1.3",
            main_commit: "main",
        }

    def test_create_code_history_data__match_independent_formatting_blame(
        self, tmp_path
    ):
        repository, cohort_by_commit_sha = self.create_formatting_release_repository(
            tmp_path
        )

        code_half_life, _, cached_state = update_data.create_code_history_data(
            repository.path, "2026-01-01T00:00:00Z"
        )
        assert code_half_life["shipped_kloc"] == [
            0.008,
            0.02,
            0.02,
            0.005,
            0.078,
        ]
        assert code_half_life["summary"] == {
            "half_life_releases": 0.8,
            "current_kloc": 0.1,
        }
        replay_state = cached_state["replay"]
        assert all(
            origin is not None
            for origins in replay_state["file_origins"].values()
            for origin in origins
        )
        assert sum(replay_state["alive_line_counts"].values()) == 100
        assert sum(
            survival_row[-1] or 0 for survival_row in code_half_life["survival_kloc"]
        ) == pytest.approx(code_half_life["summary"]["current_kloc"])

        ignore_path = repository.path / update_data.CODE_HALF_LIFE_IGNORE_FILE
        snapshot_line_counts = {}
        for label in code_half_life["labels"]:
            blame_output = repository.run(
                "blame",
                "--line-porcelain",
                f"--ignore-revs-file={ignore_path}",
                "HEAD" if label == "main" else label,
                "--",
                "django/app.py",
            )
            cohort_line_counts = collections.Counter()
            for line in blame_output.splitlines():
                commit_sha = line.partition(" ")[0]
                if len(commit_sha) == 40 and all(
                    character in "0123456789abcdef" for character in commit_sha
                ):
                    cohort_line_counts[cohort_by_commit_sha[commit_sha]] += 1
            snapshot_line_counts[label] = cohort_line_counts
        expected_survival_kloc = []
        for release_index, version in enumerate(code_half_life["versions"]):
            survival_row = [None] * len(code_half_life["labels"])
            for label_index, label in enumerate(code_half_life["labels"]):
                if label_index < release_index:
                    continue
                survival_row[label_index] = round(
                    snapshot_line_counts[label][version] / 1000, 3
                )
            expected_survival_kloc.append(survival_row)
        expected_survival_kloc.append(
            [None] * len(code_half_life["versions"])
            + [round(snapshot_line_counts["main"]["main"] / 1000, 3)]
        )
        assert code_half_life["survival_kloc"] == expected_survival_kloc

    def test_create_code_history_data__include_merge_commit_authors(self, tmp_path):
        repository = CodeHistoryRepository(tmp_path / "repository")
        repository.commit(
            "base = 1\n",
            "Django 1.0",
            committed_at="2024-01-01T00:00:00Z",
            author="Base Author",
            file_path="django/base.py",
        )
        repository.run("tag", "1.0")
        repository.run("checkout", "-b", "feature")
        repository.commit(
            "feature = 1\n",
            "Add feature",
            committed_at="2024-02-01T00:00:00Z",
            author="Side Author",
            file_path="django/feature.py",
        )
        repository.run("checkout", "main")
        repository.commit(
            "main = 1\n",
            "Add main feature",
            committed_at="2024-02-02T00:00:00Z",
            author="Main Author",
            file_path="django/main.py",
        )
        repository.merge(
            "feature",
            "Merge feature",
            committed_at="2024-02-03T00:00:00Z",
            author="Base Author",
        )
        repository.run("tag", "1.1")
        repository.run("checkout", "-b", "post-release")
        repository.commit(
            "post_side = 1\n",
            "Add post release side feature",
            committed_at="2024-03-01T00:00:00Z",
            author="Post Side Author",
            file_path="django/post_side.py",
        )
        repository.run("checkout", "main")
        repository.commit(
            "post_main = 1\n",
            "Add post release main feature",
            committed_at="2024-03-02T00:00:00Z",
            author="Base Author",
            file_path="django/post_main.py",
        )
        repository.merge(
            "post-release",
            "Merge post release",
            committed_at="2024-03-03T00:00:00Z",
            author="Post Merge Author",
        )

        _, contributor_tenure, _ = update_data.create_code_history_data(
            repository.path, "2026-01-01T00:00:00Z"
        )
        assert contributor_tenure["release_contributor_counts"] == [1, 3, 3]
        assert contributor_tenure["continuing_contributor_counts"] == [
            [1, 1, 1],
            [None, 3, 1],
            [None, None, 3],
        ]
        assert contributor_tenure["summary"] == {
            "mean_tenure_releases": 1.3,
            "total_contributor_count": 5,
        }

    def test_create_code_history_data__exclude_bot_identities(self, tmp_path):
        repository = CodeHistoryRepository(tmp_path / "repository")
        repository.commit(
            "first = 1\n",
            "Django 1.0",
            committed_at="2024-01-01T00:00:00Z",
            author="First Author",
        )
        repository.commit(
            "first = 1\nbot = 2\n",
            "Bot formatting",
            committed_at="2024-01-02T00:00:00Z",
            author="django-bot",
            email="ops@djangoproject.com",
        )
        repository.run("tag", "1.0")
        repository.commit(
            "first = 1\nbot = 2\ndependabot = 3\n",
            "Update dependency",
            committed_at="2024-02-01T00:00:00Z",
            author="Dependabot",
            email="updates@example.com",
        )
        repository.commit(
            "first = 1\nbot = 2\ndependabot = 3\nnoreply_bot = 4\n",
            "Update action",
            committed_at="2024-02-02T00:00:00Z",
            author="Some Person",
            email="49699333+dependabot[bot]@users.noreply.github.com",
        )
        repository.commit(
            "first = 1\nbot = 2\ndependabot = 3\nnoreply_bot = 4\nbuild = 5\n",
            "Run build script",
            committed_at="2024-02-03T00:00:00Z",
            author="Build Person",
            email="build-bot@example.com",
        )
        repository.commit(
            "first = 1\nbot = 2\ndependabot = 3\nnoreply_bot = 4\nbuild = 5\nreal = 6\n",
            "Add real feature",
            committed_at="2024-02-04T00:00:00Z",
            author="Real Contributor",
        )
        repository.run("tag", "1.1")
        repository.commit(
            "first = 1\nbot = 2\ndependabot = 3\nnoreply_bot = 4\nbuild = 5\nreal = 6\nactions = 7\n",
            "Run workflow",
            committed_at="2024-03-01T00:00:00Z",
            author="GitHub Actions",
            email="ci@example.com",
        )
        repository.commit(
            "first = 1\nbot = 2\ndependabot = 3\nnoreply_bot = 4\nbuild = 5\nreal = 6\nactions = 7\npost = 8\n",
            "Add post release work",
            committed_at="2024-03-02T00:00:00Z",
            author="Post Contributor",
        )

        _, contributor_tenure, _ = update_data.create_code_history_data(
            repository.path, "2026-01-01T00:00:00Z"
        )
        assert contributor_tenure["release_contributor_counts"] == [1, 1, 1]
        assert contributor_tenure["summary"] == {
            "mean_tenure_releases": 1.0,
            "total_contributor_count": 3,
        }


class TestIsBotIdentity:
    @pytest.mark.parametrize(
        ("name", "email"),
        [
            ("django-bot", "ops@djangoproject.com"),
            ("Dependabot", "updates@example.com"),
            ("GitHub Actions", "ci@example.com"),
            ("Build Person", "build-bot@example.com"),
            ("Some Person", "49699333+dependabot[bot]@users.noreply.github.com"),
        ],
    )
    def test_is_bot_identity__exclude_bot_identities(self, name, email):
        assert update_data.is_bot_identity(name, email)

    @pytest.mark.parametrize(
        ("name", "email"),
        [
            ("Robot Builder", "robot@example.com"),
            ("Abbot", "abbot@example.com"),
            ("Botanist", "botanist@example.com"),
        ],
    )
    def test_is_bot_identity__allow_human_identities(self, name, email):
        assert not update_data.is_bot_identity(name, email)


class TestCalculateMeanTenureReleases:
    def test_calculate_mean_tenure_releases__exclude_main_only_contributors(self):
        contributors_by_release = {
            "1.0": {"first@example.com", "returning@example.com"},
            "1.1": {"middle@example.com"},
            "1.2": {"returning@example.com", "new@example.com"},
            update_data.MAIN_BRANCH_LABEL: {"main-only@example.com"},
        }

        assert (
            update_data.calculate_mean_tenure_releases(
                ["1.0", "1.1", "1.2"], contributors_by_release
            )
            == 1.5
        )


class TestCriticalPypiMetadata:
    NOW = dt.datetime(2026, 12, 20, 12, tzinfo=dt.UTC)

    def test_fetch_top_pypi_packages__filter_exclusions_and_order(self, monkeypatch):
        payload = {
            "last_update": "2026-12-01 06:58:41",
            "rows": [
                {"project": "django", "download_count": 52_000_000},
                {"project": "markdownify", "download_count": 63_000_000},
                {"project": "django-health-check", "download_count": 3_583_818},
                {"project": "low-package", "download_count": 2_500_000},
                {"project": "factory-boy", "download_count": 24_566_274},
            ],
        }
        monkeypatch.setattr(
            update_data,
            "send_http_request",
            lambda url, headers=None: (json.dumps(payload).encode(), {}),
        )

        packages = update_data.fetch_top_pypi_packages()

        assert packages == {
            "as_of": "2026-12-01T06:58:41Z",
            "items": [
                {"name": "factory-boy", "downloads": 24_566_274},
                {"name": "django-health-check", "downloads": 3_583_818},
            ],
        }

    def test_create_pypi_project_metadata__parse_urls(self):
        metadata = update_data.create_pypi_project_metadata(
            ["Framework :: Django"],
            [
                "https://github.com/codingjoe/django-health-check",
                "https://github.com/sponsors/codingjoe",
                "https://github.com/codingjoe/django-health-check/releases",
            ],
        )

        assert metadata == {
            "classifiers": ["Framework :: Django"],
            "repository": "codingjoe/django-health-check",
            "github_sponsor_handles": ["codingjoe"],
        }
        assert (
            update_data.parse_bigquery_project_url(
                "Homepage, https://github.com/codingjoe/django-health-check"
            )
            == "https://github.com/codingjoe/django-health-check"
        )
        assert (
            update_data.parse_bigquery_project_url(
                "https://github.com/sponsors/codingjoe"
            )
            == "https://github.com/sponsors/codingjoe"
        )
        assert update_data.parse_bigquery_project_url("not a url") is None

    def test_fetch_critical_pypi_metadata__use_cached_metadata(
        self, tmp_path, monkeypatch
    ):
        project = {
            "classifiers": ["Framework :: Django"],
            "repository": "codingjoe/django-health-check",
            "github_sponsor_handles": ["codingjoe"],
        }
        update_data.write_gzip_json(
            tmp_path / update_data.CRITICAL_PYPI_CACHE_FILENAME,
            {
                "version": update_data.CRITICAL_PYPI_CACHE_VERSION,
                "queried_at": "2026-12-19T12:00:00Z",
                "projects": {"django-health-check": project},
            },
        )
        monkeypatch.setattr(
            update_data,
            "fetch_bigquery_pypi_metadata",
            lambda names: pytest.fail("BigQuery should not be queried"),
        )

        metadata = update_data.fetch_critical_pypi_metadata(
            ["django-health-check"], tmp_path, self.NOW
        )

        assert metadata == {"django-health-check": project}

    def test_fetch_critical_pypi_metadata__refresh_and_fallback(
        self, tmp_path, monkeypatch
    ):
        project = {
            "classifiers": ["Framework :: Django"],
            "repository": None,
            "github_sponsor_handles": [],
        }
        monkeypatch.setattr(
            update_data,
            "fetch_bigquery_pypi_metadata",
            lambda names: {"known": project},
        )
        monkeypatch.setattr(
            update_data,
            "fetch_pypi_project_metadata",
            lambda name: project,
        )

        metadata = update_data.fetch_critical_pypi_metadata(
            ["known", "missing"], tmp_path, self.NOW
        )

        assert metadata == {"known": project, "missing": project}
        assert (tmp_path / update_data.CRITICAL_PYPI_CACHE_FILENAME).exists()

    def test_fetch_critical_projects__filter_packages(self, tmp_path, monkeypatch):
        packages = {
            "as_of": "2026-12-01T06:58:41Z",
            "items": [
                {"name": "django-health-check", "downloads": 3_600_000},
                {"name": "channels", "downloads": 7_000_000},
                {"name": "non-django", "downloads": 4_000_000},
            ],
        }
        metadata = {
            "django-health-check": {
                "classifiers": ["Framework :: Django"],
                "repository": "codingjoe/django-health-check",
                "github_sponsor_handles": ["codingjoe"],
            },
            "channels": {
                "classifiers": ["Framework :: Django"],
                "repository": "django/channels",
                "github_sponsor_handles": [],
            },
            "non-django": {
                "classifiers": ["Programming Language :: Python"],
                "repository": "example/non-django",
                "github_sponsor_handles": [],
            },
        }
        sponsor_account = {
            "handle": "codingjoe",
            "url": "https://github.com/sponsors/codingjoe",
            "current_sponsors": 4,
            "past_sponsors": 3,
            "individual_sponsors": 3,
            "organization_sponsors": 1,
            "anonymous_sponsors": 0,
            "goal_percent": None,
            "monthly_goal": None,
        }
        monkeypatch.setattr(update_data, "fetch_top_pypi_packages", lambda: packages)
        monkeypatch.setattr(
            update_data,
            "fetch_critical_pypi_metadata",
            lambda names, cache_directory, now: metadata,
        )
        monkeypatch.setattr(
            update_data,
            "fetch_funding_config_github_handles",
            lambda repository: [],
        )
        monkeypatch.setattr(
            update_data,
            "fetch_github_sponsor_account",
            lambda client, handle: sponsor_account,
        )
        monkeypatch.setattr(
            update_data,
            "fetch_active_contributors",
            lambda client, repository, since: 2,
        )

        critical = update_data.fetch_critical_projects(object(), self.NOW, tmp_path)

        assert critical["downloads_as_of"] == "2026-12-01T06:58:41Z"
        assert critical["minimum_monthly_downloads"] == 2_500_000
        assert [project["name"] for project in critical["projects"]] == [
            "django-health-check"
        ]
        project = critical["projects"][0]
        assert project["monthly_downloads"] == 3_600_000
        assert project["repository"] == "codingjoe/django-health-check"
        assert project["active_contributors"] == 2
        assert project["github_sponsor_summary"]["current_sponsors"] == 4
        assert critical["summary"]["critical_project_count"] == 1
        assert critical["summary"]["projects_with_public_sponsors"] == 1


class TestFetchGitHubSponsorAccount:
    @pytest.fixture
    def create_fake_github_client(self):
        def create_client(responses):
            class FakeGitHubClient:
                def graphql(self, query, variables):
                    return responses[variables.get("cursor")]

            return FakeGitHubClient()

        return create_client

    def test_fetch_github_sponsor_account__classify_sponsors_and_goal(
        self, create_fake_github_client
    ):
        client = create_fake_github_client(
            {
                None: {
                    "user": None,
                    "organization": {
                        "sponsorsListing": {
                            "activeGoal": {
                                "kind": "MONTHLY_SPONSORSHIP_AMOUNT",
                                "percentComplete": 33,
                                "targetValue": 300,
                            }
                        },
                        "active": {
                            "totalCount": 3,
                            "pageInfo": {
                                "hasNextPage": False,
                                "endCursor": None,
                            },
                            "nodes": [
                                {
                                    "privacyLevel": "PUBLIC",
                                    "sponsorEntity": {"__typename": "User"},
                                },
                                {
                                    "privacyLevel": "PUBLIC",
                                    "sponsorEntity": {"__typename": "Organization"},
                                },
                                {
                                    "privacyLevel": "PRIVATE",
                                    "sponsorEntity": None,
                                },
                            ],
                        },
                        "all": {"totalCount": 7},
                    },
                }
            }
        )

        result = update_data.fetch_github_sponsor_account(client, "maintainer")

        assert result == {
            "handle": "maintainer",
            "url": "https://github.com/sponsors/maintainer",
            "current_sponsors": 3,
            "past_sponsors": 4,
            "individual_sponsors": 1,
            "organization_sponsors": 1,
            "anonymous_sponsors": 1,
            "goal_percent": 33,
            "monthly_goal": 300.0,
        }

    def test_fetch_github_sponsor_account__count_missing_sponsor_node_as_anonymous(
        self, create_fake_github_client
    ):
        client = create_fake_github_client(
            {
                None: {
                    "user": {
                        "sponsorsListing": None,
                        "active": {
                            "totalCount": 3,
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [
                                {
                                    "privacyLevel": "PUBLIC",
                                    "sponsorEntity": {"__typename": "User"},
                                },
                                {
                                    "privacyLevel": "PRIVATE",
                                    "sponsorEntity": None,
                                },
                                None,
                            ],
                        },
                        "all": {"totalCount": 3},
                    },
                    "organization": None,
                }
            }
        )

        result = update_data.fetch_github_sponsor_account(client, "maintainer")

        assert result["individual_sponsors"] == 1
        assert result["anonymous_sponsors"] == 2
        assert result["current_sponsors"] == 3

    def test_fetch_github_sponsor_account__omit_sponsor_count_goal(
        self, create_fake_github_client
    ):
        client = create_fake_github_client(
            {
                None: {
                    "user": {
                        "sponsorsListing": {
                            "activeGoal": {
                                "kind": "TOTAL_SPONSORS_COUNT",
                                "percentComplete": 30,
                                "targetValue": 10,
                            }
                        },
                        "active": {
                            "totalCount": 0,
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [],
                        },
                        "all": {"totalCount": 4},
                    },
                    "organization": None,
                }
            }
        )

        result = update_data.fetch_github_sponsor_account(client, "maintainer")

        assert result["goal_percent"] is None
        assert result["monthly_goal"] is None

    def test_fetch_github_sponsor_account__merge_paginated_sponsors(
        self, create_fake_github_client
    ):
        client = create_fake_github_client(
            {
                None: {
                    "user": {
                        "sponsorsListing": None,
                        "active": {
                            "totalCount": 2,
                            "pageInfo": {
                                "hasNextPage": True,
                                "endCursor": "page-2",
                            },
                            "nodes": [
                                {
                                    "privacyLevel": "PUBLIC",
                                    "sponsorEntity": {"__typename": "User"},
                                }
                            ],
                        },
                        "all": {"totalCount": 4},
                    },
                    "organization": None,
                },
                "page-2": {
                    "user": {
                        "active": {
                            "pageInfo": {
                                "hasNextPage": False,
                                "endCursor": None,
                            },
                            "nodes": [
                                {
                                    "privacyLevel": "PUBLIC",
                                    "sponsorEntity": {"__typename": "Organization"},
                                }
                            ],
                        }
                    },
                    "organization": None,
                },
            }
        )

        result = update_data.fetch_github_sponsor_account(client, "maintainer")

        assert result["current_sponsors"] == 2
        assert result["past_sponsors"] == 2
        assert result["individual_sponsors"] == 1
        assert result["organization_sponsors"] == 1

    def test_fetch_github_sponsor_account__return_none_for_unknown_handle(
        self, create_fake_github_client
    ):
        client = create_fake_github_client({None: {"user": None, "organization": None}})

        assert update_data.fetch_github_sponsor_account(client, "maintainer") is None

    def test_fetch_github_sponsor_account__raise_funding_data_error_for_count_mismatch(
        self, create_fake_github_client
    ):
        client = create_fake_github_client(
            {
                None: {
                    "user": {
                        "sponsorsListing": None,
                        "active": {
                            "totalCount": 2,
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": [
                                {
                                    "privacyLevel": "PUBLIC",
                                    "sponsorEntity": {"__typename": "User"},
                                }
                            ],
                        },
                        "all": {"totalCount": 2},
                    },
                    "organization": None,
                }
            }
        )

        with pytest.raises(update_data.FundingDataError):
            update_data.fetch_github_sponsor_account(client, "maintainer")


class TestTracKeyword:
    def test_parse__split_commas_and_whitespace(self):
        assert update_data.TracKeyword.parse(" admin, Oracle\nnot-security , ") == [
            "admin",
            "Oracle",
            "not-security",
        ]

    def test_count__combine_case_variants_and_keep_first_spelling(self):
        items = [
            {"keywords": "admin, not-security"},
            {"keywords": "Admin  Oracle"},
            {"keywords": "oracle, NOT-SECURITY"},
        ]

        assert update_data.TracKeyword.count(items) == [
            {"keyword": "admin", "count": 2},
            {"keyword": "not-security", "count": 2},
            {"keyword": "Oracle", "count": 2},
        ]


class TestOsvAdvisory:
    @staticmethod
    def create_vulnerability(
        identifier: str,
        *,
        aliases: tuple[str, ...] = (),
        published: str = "2022-05-01T00:00:00Z",
        nvd_published_at: str | None = None,
        summary: str | None = "Advisory",
        fixed_versions: tuple[str, ...] = ("5.2.1",),
        range_type: str = "ECOSYSTEM",
        withdrawn: str | None = None,
    ) -> dict[str, object]:
        vulnerability: dict[str, object] = {
            "id": identifier,
            "aliases": list(aliases),
            "published": published,
            "summary": summary,
            "affected": [
                {
                    "package": {"name": "django", "ecosystem": "PyPI"},
                    "ranges": [
                        {
                            "type": range_type,
                            "events": [
                                {"fixed": version} for version in fixed_versions
                            ],
                        }
                    ],
                }
            ],
        }
        if nvd_published_at is not None:
            vulnerability["database_specific"] = {"nvd_published_at": nvd_published_at}
        if withdrawn is not None:
            vulnerability["withdrawn"] = withdrawn
        return vulnerability

    def test_fetch__paginate(self, monkeypatch):
        responses = [
            (
                json.dumps(
                    {
                        "vulns": [{"id": "GHSA-first"}],
                        "next_page_token": "next-page",
                    }
                ).encode(),
                {},
            ),
            (json.dumps({"vulns": [{"id": "GHSA-second"}]}).encode(), {}),
        ]
        requests = []

        def fake_send_http_request(url, headers=None, data=None):
            requests.append((url, headers, json.loads(data)))
            return responses.pop(0)

        monkeypatch.setattr(update_data, "send_http_request", fake_send_http_request)

        vulnerabilities = update_data.OsvAdvisory.fetch()

        assert [item["id"] for item in vulnerabilities] == [
            "GHSA-first",
            "GHSA-second",
        ]
        assert requests[0][0] == update_data.OsvAdvisory.QUERY_URL
        assert requests[0][2] == {"package": {"name": "django", "ecosystem": "PyPI"}}
        assert requests[1][2]["page_token"] == "next-page"  # noqa: S105

    def test_merge__combine_duplicate_cve_records(self):
        advisories = update_data.OsvAdvisory.merge(
            [
                self.create_vulnerability(
                    "GHSA-aaaa",
                    aliases=("CVE-2020-1234", "PYSEC-2020-1"),
                    published="2022-05-01T00:00:00Z",
                    nvd_published_at="2020-02-03T00:00:00Z",
                    summary="Merged summary",
                    fixed_versions=("5.2.1",),
                ),
                self.create_vulnerability(
                    "PYSEC-2020-1",
                    aliases=("CVE-2020-1234", "GHSA-aaaa"),
                    published="2020-02-03T00:00:00Z",
                    summary=None,
                    fixed_versions=("5.1.2",),
                ),
                self.create_vulnerability(
                    "GHSA-gitonly",
                    aliases=("CVE-2020-1234",),
                    published="2022-05-01T00:00:00Z",
                    range_type="GIT",
                    fixed_versions=("abc123",),
                ),
            ]
        )

        assert advisories == [
            {
                "cve": "CVE-2020-1234",
                "osv_id": "GHSA-aaaa",
                "summary": "Merged summary",
                "published": dt.date(2020, 2, 3),
                "fixed_versions": ["5.1.2", "5.2.1"],
                "url": "https://osv.dev/vulnerability/GHSA-aaaa",
            }
        ]

    def test_merge__skip_withdrawn_and_use_fallback_date(self):
        advisories = update_data.OsvAdvisory.merge(
            [
                self.create_vulnerability(
                    "GHSA-bbbb",
                    aliases=("CVE-2019-0001",),
                    published="2022-05-01T00:00:00Z",
                ),
                self.create_vulnerability(
                    "PYSEC-2019-1",
                    aliases=("CVE-2019-0001", "GHSA-bbbb"),
                    published="2019-12-18T00:00:00Z",
                    summary=None,
                ),
                self.create_vulnerability(
                    "GHSA-withdrawn",
                    aliases=("CVE-2019-9999",),
                    withdrawn="2020-01-01T00:00:00Z",
                ),
            ]
        )

        assert len(advisories) == 1
        assert advisories[0]["published"] == dt.date(2019, 12, 18)

    def test_summarize__count_monthly_and_window_totals(self):
        advisories = [
            {
                "cve": "CVE-2025-0001",
                "osv_id": "GHSA-1",
                "summary": "One",
                "published": dt.date(2025, 10, 1),
                "fixed_versions": ["5.2.1"],
                "url": "https://osv.dev/vulnerability/GHSA-1",
            },
            {
                "cve": "CVE-2026-0002",
                "osv_id": "GHSA-2",
                "summary": "Two",
                "published": dt.date(2026, 1, 15),
                "fixed_versions": [],
                "url": "https://osv.dev/vulnerability/GHSA-2",
            },
            {
                "cve": "CVE-2026-0003",
                "osv_id": "GHSA-3",
                "summary": "Three",
                "published": dt.date(2026, 2, 20),
                "fixed_versions": ["6.0.1"],
                "url": "https://osv.dev/vulnerability/GHSA-3",
            },
            {
                "cve": "CVE-2026-0004",
                "osv_id": "GHSA-4",
                "summary": "Four",
                "published": dt.date(2026, 3, 1),
                "fixed_versions": ["6.1"],
                "url": "https://osv.dev/vulnerability/GHSA-4",
            },
        ]

        data = update_data.OsvAdvisory.summarize(advisories, dt.date(2026, 3, 10))

        assert data["summary"] == {
            "total": 4,
            "fixed_total": 3,
            "published_90d": 3,
            "published_previous_90d": 1,
            "latest_advisory_age_days": 9,
            "latest": {
                "cve": "CVE-2026-0004",
                "summary": "Four",
                "published_on": "2026-03-01",
                "fixed_versions": ["6.1"],
                "url": "https://osv.dev/vulnerability/GHSA-4",
            },
        }
        assert data["monthly"] == {
            "dates": ["2025-10", "2025-11", "2025-12", "2026-01", "2026-02", "2026-03"],
            "published": [1, 0, 0, 1, 1, 1],
        }
        assert [advisory["published_on"] for advisory in data["advisories"]] == [
            "2025-10-01",
            "2026-01-15",
            "2026-02-20",
            "2026-03-01",
        ]
