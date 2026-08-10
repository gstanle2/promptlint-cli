import tempfile
import unittest
from pathlib import Path

from promptlint import Issue, LintResult, recent_runs, record


def make_result(path, issues=0):
    findings = [Issue(index + 1, "long-line", "line too long") for index in range(issues)]
    return LintResult(path=path, tokens=120, line_count=14, issues=findings)


class StoreTest(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
        handle.close()
        self.db_path = Path(handle.name)
        self.addCleanup(self.db_path.unlink)

    def test_record_and_read_back(self):
        record([make_result("a.md", issues=2)], self.db_path)
        rows = recent_runs(self.db_path, limit=5)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["path"], "a.md")
        self.assertEqual(rows[0]["issues"], 2)
        self.assertEqual(rows[0]["tokens"], 120)

    def test_recent_runs_returns_newest_first(self):
        record([make_result("first.md")], self.db_path)
        record([make_result("second.md")], self.db_path)
        rows = recent_runs(self.db_path, limit=5)
        self.assertEqual([row["path"] for row in rows], ["second.md", "first.md"])

    def test_limit_applied(self):
        record([make_result("one.md"), make_result("two.md"), make_result("three.md")], self.db_path)
        self.assertEqual(len(recent_runs(self.db_path, limit=2)), 2)

    def test_schema_reused_across_runs(self):
        record([make_result("a.md")], self.db_path)
        record([make_result("b.md")], self.db_path)
        self.assertEqual(len(recent_runs(self.db_path, limit=10)), 2)
