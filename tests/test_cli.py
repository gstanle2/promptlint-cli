import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from promptlint import main


class CliTest(unittest.TestCase):
    def make_prompt(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8")
        handle.write(text)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return handle.name

    def test_clean_prompt_exits_zero(self):
        path = self.make_prompt("# Title\n\nBody text.\n")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = main([path])
        self.assertEqual(code, 0)
        self.assertIn("ok", buffer.getvalue())

    def test_duplicate_heading_exits_one(self):
        path = self.make_prompt("# Title\n\nBody.\n\n# Title\n\nMore.\n")
        with redirect_stdout(io.StringIO()):
            code = main([path])
        self.assertEqual(code, 1)

    def test_json_payload_shape(self):
        path = self.make_prompt("# Title\n\nBody.\n")
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            main([path, "--json"])
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload[0]["path"], path)
        self.assertTrue(payload[0]["ok"])
        self.assertEqual(payload[0]["issues"], [])

    def test_missing_file_exits_two(self):
        with redirect_stdout(io.StringIO()):
            code = main(["/nonexistent/prompt.md"])
        self.assertEqual(code, 2)
