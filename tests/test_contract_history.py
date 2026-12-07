import json
import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import run_cli

import contract_history as ch
from history_repo import build


@unittest.skipUnless(shutil.which("git"), "git not available")
class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.repo = build(Path(cls.tmp.name) / "billing")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_json(self, *args):
        code, out, err = run_cli(ch.main, "--repo", self.repo, "--format", "json", *args)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def breaking(self, data):
        return {(c["release"], c["rule"], c["object"], c["subject"], (c["introduced_by"] or {}).get("author"))
                for c in data["changes"] if c["level"] == "breaking"}

    def test_releases_in_version_order_plus_unreleased_head(self):
        data = self.run_json()
        self.assertEqual([r["label"] for r in data["revisions"]], ["v1.0", "v1.1", "v1.2", "main (unreleased)"])

    def test_breaking_changes_pinpointed_to_exact_commits(self):
        found = self.breaking(self.run_json())
        self.assertEqual(found, {
            ("v1.2", "param-renamed", "dbo.usp_GetInvoices", "@Status", "Dan"),       # inside a merged feature branch
            ("v1.2", "column-type-narrowed", "dbo.Invoice", "Notes", "Bob"),
            ("main (unreleased)", "routine-removed", "dbo.vw_OpenInvoices", "dbo.vw_OpenInvoices", "Alice"),
        })

    def test_merge_is_traced_to_the_branch_commit(self):
        data = self.run_json()
        rename = next(c for c in data["changes"] if c["rule"] == "param-renamed")
        self.assertEqual(rename["introduced_by"]["subject"], "Rename @Status to @StatusCode for consistency")
        self.assertEqual(rename["introduced_by"]["date"], "2026-03-05")

    def test_safe_changes_counted_and_listed_on_request(self):
        self.assertFalse([c for c in self.run_json()["changes"] if c["level"] == "safe"])
        safe = {(c["release"], c["rule"]) for c in self.run_json("--include-safe")["changes"] if c["level"] == "safe"}
        self.assertEqual(safe, {("v1.1", "column-added"), ("v1.1", "param-appended")})

    def test_object_filter_and_explicit_revs(self):
        data = self.run_json("--revs", "v1.0", "v1.2", "--object", "dbo.usp_GetInvoices")
        self.assertEqual(self.breaking(data), {("v1.2", "param-renamed", "dbo.usp_GetInvoices", "@Status", "Dan")})

    def test_commit_mode(self):
        data = self.run_json("--commits")
        self.assertEqual(len(data["revisions"]), 7)  # commits touching SQL on the first-parent line (docs commit excluded)
        authors = {c["introduced_by"]["author"] for c in data["changes"] if c["level"] == "breaking"}
        self.assertEqual(authors, {"Dan", "Bob", "Alice"})

    def test_no_pinpoint(self):
        data = self.run_json("--no-pinpoint", "--revs", "v1.1", "v1.2")
        self.assertTrue(all(c["introduced_by"] is None for c in data["changes"]))

    def test_markdown_report(self):
        code, out, _ = run_cli(ch.main, "--repo", self.repo)
        self.assertEqual(code, 0)
        self.assertIn("| `v1.2` | 2026-03-20 | **2** | 0 | 0 |", out)
        self.assertIn("Rename @Status to @StatusCode for consistency | Dan | 2026-03-05 | `dbo.usp_GetInvoices` | `param-renamed`", out)
        self.assertIn("## Timeline by object", out)

    def test_export_contract(self):
        code, out, _ = run_cli(ch.main, "--repo", self.repo, "--export", "v1.0")
        data = json.loads(out)
        self.assertEqual([p["name"] for p in data["routines"]["dbo.usp_GetInvoices"]["params"]], ["@CustomerId", "@Status"])

    def test_needs_two_revisions(self):
        code, _, err = run_cli(ch.main, "--repo", self.repo, "--revs", "v1.0")
        self.assertEqual(code, 2)
        self.assertIn("at least two", err)


if __name__ == "__main__":
    unittest.main()
