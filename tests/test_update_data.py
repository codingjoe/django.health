import unittest
from datetime import date

from scripts import update_data


def github_item(
    number,
    *,
    is_pr=True,
    state="closed",
    created=date(2026, 12, 1),
    closed=date(2026, 12, 5),
    merged=None,
    author="alice",
    closed_by="bob",
    ai=None,
):
    return {
        "repo": "django/django",
        "number": number,
        "is_pr": is_pr,
        "state": state,
        "created": created,
        "closed": closed,
        "updated": closed or created,
        "merged": merged,
        "author": author,
        "closed_by": closed_by,
        "labels": [],
        "ai": ai,
        "title": f"Item {number}",
        "comments": 1,
    }


def trac_row(**overrides):
    row = {
        "id": "1",
        "Created": "Nov 20, 2026, 10:00:00 AM",
        "Modified": "Dec 5, 2026, 10:00:00 AM",
        "Status": "closed",
        "Resolution": "fixed",
        "Type": "Bug",
        "Has patch": "0",
        "Patch needs improvement": "0",
        "Needs tests": "0",
        "Needs documentation": "0",
        "Easy pickings": "0",
        "Owner": "Sarah Boyce",
        "Reporter": "Alice",
        "Component": "Forms",
        "Severity": "Normal",
        "Keywords": "",
        "Triage Stage": "Accepted",
        "Version": "",
        "Summary": "Example ticket",
    }
    row.update(overrides)
    return row


class UpdateDataTests(unittest.TestCase):
    def test_parse_trac_date(self):
        self.assertEqual(
            update_data.parse_trac_date("Jul 13, 2005, 2:03:27 PM"),
            date(2005, 7, 13),
        )
        self.assertEqual(
            update_data.parse_trac_date("Dec 17, 2026, 12:01:00 AM"),
            date(2026, 12, 17),
        )

    def test_classify_ai(self):
        used = "- [x] **If AI tools were used**, I have disclosed which ones."
        not_used = "- [X] **No AI tools were used** in preparing this PR."
        self.assertEqual(update_data.classify_ai(used), "used")
        self.assertEqual(update_data.classify_ai(not_used), "not_used")
        self.assertEqual(update_data.classify_ai("plain body"), "unknown")
        self.assertEqual(update_data.classify_ai("plain body", ["AI-assisted"]), "used")

    def test_aggregate_github_items(self):
        today = date(2026, 12, 17)
        items = [
            github_item(1, created=date(2026, 11, 20), closed=date(2026, 12, 5), merged=date(2026, 12, 5)),
            github_item(2, state="open", created=date(2026, 12, 1), closed=None, closed_by=None),
            github_item(3, is_pr=False, created=date(2026, 11, 21), closed=date(2026, 12, 6), closed_by="alice"),
        ]
        result = update_data.aggregate_github_items(items, today)
        self.assertEqual(result["summary"]["total"], 3)
        self.assertEqual(result["summary"]["open"], 1)
        self.assertEqual(result["summary"]["closed"], 2)
        self.assertEqual(result["summary"]["opened_30d"], 3)
        self.assertEqual(result["summary"]["active_contributors"]["30d"], 2)
        self.assertEqual(result["monthly"]["dates"][-1], "2026-12")
        self.assertEqual(result["monthly"]["opened"][-1], 1)
        self.assertEqual(result["monthly"]["closed"][-1], 2)
        self.assertEqual(result["monthly"]["open_total"][-1], 1)
        self.assertEqual(result["daily"]["closed"][-1], 0)

    def test_build_ai_stats(self):
        today = date(2026, 12, 17)
        items = [
            github_item(1, ai="used", created=date(2026, 12, 2)),
            github_item(2, ai="not_used", created=date(2026, 12, 3)),
            github_item(3, ai="unknown", created=date(2026, 12, 4)),
            github_item(4, is_pr=False, ai=None, created=date(2026, 12, 5)),
        ]
        result = update_data.build_ai_stats(items, today)
        self.assertEqual(result["summary"]["used"], 1)
        self.assertEqual(result["summary"]["not_used"], 1)
        self.assertEqual(result["summary"]["disclosed"], 2)
        self.assertEqual(result["summary"]["used_share"], 0.5)
        self.assertEqual(result["monthly"]["dates"], ["2026-12"])
        self.assertEqual(result["monthly"]["undisclosed"], [1])

    def test_build_ai_stats_trims_early_sparse_months(self):
        today = date(2026, 12, 17)
        items = [
            github_item(index, ai="used", created=date(2026, 10, 1))
            for index in range(9)
        ]
        items += [
            github_item(100 + index, ai="used", created=date(2026, 11, 1))
            for index in range(10)
        ]
        result = update_data.build_ai_stats(items, today)
        self.assertEqual(result["monthly"]["dates"][0], "2026-11")
        self.assertEqual(result["monthly"]["dates"][-1], "2026-12")

    def test_build_trac_data(self):
        today = date(2026, 12, 17)
        open_rows = [
            trac_row(
                id="10",
                Status="assigned",
                Resolution="",
                Type="New feature",
                **{
                    "Has patch": "1",
                    "Patch needs improvement": "1",
                    "Needs tests": "1",
                    "Modified": "Dec 10, 2026, 10:00:00 AM",
                    "Owner": "Bob",
                    "Reporter": "Alice",
                },
            )
        ]
        closed_rows = [
            trac_row(id="11"),
            trac_row(
                id="12",
                Resolution="wontfix",
                **{"Has patch": "1", "Modified": "Dec 6, 2026, 10:00:00 AM"},
            ),
        ]
        result = update_data.build_trac_data(open_rows, closed_rows, today)
        self.assertEqual(result["summary"]["open"], 1)
        self.assertEqual(result["summary"]["closed"], 2)
        self.assertEqual(result["summary"]["closed_without_patch"], 1)
        self.assertEqual(result["summary"]["closed_with_patch"], 1)
        self.assertEqual(result["summary"]["closed_without_patch_share"], 0.5)
        self.assertEqual(result["summary"]["open_new_feature"], 1)
        self.assertEqual(result["summary"]["open_flags"]["needs_attention"], 1)
        self.assertEqual(result["monthly"]["open_total"][-1], 1)
        self.assertEqual(result["monthly"]["new_feature_open_total"][-1], 1)
        self.assertEqual(result["resolution_patch"][0]["resolution"], "fixed")
        self.assertEqual(result["resolution_patch"][0]["without_patch"], 1)
        self.assertEqual(result["daily"]["closed"][-1], 0)

    def test_build_proposal_repo(self):
        today = date(2026, 12, 17)
        items = [
            github_item(1, is_pr=False, state="open", created=date(2026, 12, 1), closed=None),
            github_item(2, is_pr=False, state="closed", created=date(2026, 11, 1), closed=date(2026, 12, 2)),
            github_item(3, is_pr=True, state="open", created=date(2026, 12, 3), closed=None),
        ]
        meta = {"full_name": "django/new-features", "name": "new-features", "description": "Ideas", "html_url": "https://github.com/django/new-features"}
        result = update_data.build_proposal_repo(meta, items, today)
        self.assertEqual(result["summary"]["open_issues"], 1)
        self.assertEqual(result["summary"]["open_prs"], 1)
        self.assertEqual(result["summary"]["closed_issues"], 1)
        self.assertEqual(len(result["open_items"]), 2)
        self.assertEqual(result["monthly"]["open_total"][-1], 2)


if __name__ == "__main__":
    unittest.main()
