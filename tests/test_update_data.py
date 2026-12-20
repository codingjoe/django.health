import datetime as dt

import pytest
import update_data


class TestCreateResolutionScatter:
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

    def test_create_resolution_scatter__match_fixed_ticket_reference(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_resolution_scatter(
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
                "resolution_days": 10.0,
                "lines_of_code": 197,
                "changed_files": 2,
            }
        ]

    def test_create_resolution_scatter__exclude_non_fixing_and_non_main_pull_requests(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_resolution_scatter(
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

    def test_create_resolution_scatter__deduplicate_ticket_to_latest_main_pull_request(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_resolution_scatter(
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
                "resolution_days": 20.0,
                "lines_of_code": 149,
                "changed_files": 3,
            }
        ]

    def test_create_resolution_scatter__match_multiple_fixed_ticket_references(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_resolution_scatter(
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

    def test_create_resolution_scatter__exclude_zero_line_changes(
        self, create_closed_ticket_row, create_pull_request_metric
    ):
        points = update_data.create_resolution_scatter(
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
