import tempfile
import unittest
from pathlib import Path

from promptlint import (
    DEFAULT_MAX_LINE,
    LintResult,
    estimate_tokens,
    lint_file,
    lint_text,
    normalise_heading,
)

CLEAN = """# Summary

Explain the task in two sentences.

## Inputs

- ticket title
- ticket body

## Output

Return a JSON object with a title and a body field.
"""


class EstimateTokensTest(unittest.TestCase):
    def test_counts_whitespace_groups(self):
        self.assertEqual(estimate_tokens("one two\nthree"), 3)

    def test_empty_text(self):
        self.assertEqual(estimate_tokens(""), 0)


class NormaliseHeadingTest(unittest.TestCase):
    def test_strips_case_and_punctuation(self):
        self.assertEqual(normalise_heading("## Open Questions?"), "open questions")

    def test_punctuation_only_heading_collapses(self):
        self.assertEqual(normalise_heading("---"), "")


class LintTextTest(unittest.TestCase):
    def test_clean_prompt_has_no_issues(self):
        result = lint_text(CLEAN, "clean.md")
        self.assertIsInstance(result, LintResult)
        self.assertTrue(result.ok)
        self.assertEqual(result.path, "clean.md")

    def test_duplicate_heading_reported_once(self):
        text = CLEAN + "\n## Inputs\n\nExtra context.\n"
        codes = [issue.code for issue in lint_text(text, "dup.md").issues]
        self.assertEqual(codes.count("duplicate-heading"), 1)

    def test_empty_section_detected(self):
        text = "# Title\n\n## Empty\n\n## Next\n\nBody.\n"
        messages = [issue.message for issue in lint_text(text, "empty.md").issues if issue.code == "empty-section"]
        self.assertEqual(len(messages), 1)
        self.assertIn("Empty", messages[0])

    def test_trailing_heading_is_empty(self):
        result = lint_text("# Title\n\nBody.\n\n## Appendix\n", "tail.md")
        self.assertIn("empty-section", [issue.code for issue in result.issues])

    def test_long_line_flagged(self):
        text = "# Title\n\n" + "word " * 60 + "\n"
        result = lint_text(text, "long.md", max_line=100)
        self.assertEqual([issue.code for issue in result.issues], ["long-line"])

    def test_token_budget_is_file_level(self):
        text = "# Title\n\n" + "word " * 40 + "\n"
        budget = [issue for issue in lint_text(text, "budget.md", max_tokens=10).issues if issue.code == "token-budget"]
        self.assertEqual(len(budget), 1)
        self.assertEqual(budget[0].line, 0)

    def test_headings_inside_fences_ignored(self):
        text = "# Title\n\n```\n# not a heading\n```\n"
        codes = [issue.code for issue in lint_text(text, "fence.md").issues]
        self.assertNotIn("duplicate-heading", codes)

    def test_default_line_limit(self):
        self.assertEqual(DEFAULT_MAX_LINE, 200)


class LintFileTest(unittest.TestCase):
    def test_reads_utf8_file(self):
        handle = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
        handle.write(CLEAN)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        self.assertTrue(lint_file(handle.name).ok)
