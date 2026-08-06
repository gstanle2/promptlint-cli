"""Structural linter for Markdown prompt files.

Checks stay shallow on purpose: empty sections, duplicate headings, oversized
lines and an approximate token budget. Everything runs on the standard library
so the tool drops into a minimal CI image, and results can be appended to a
local SQLite file for later comparison.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*$")
FENCE_RE = re.compile(r"^[ \t]*(```|~~~)")
TOKEN_RE = re.compile(r"\S+")
PUNCT_RE = re.compile(r"[^a-z0-9 ]+")

DEFAULT_MAX_TOKENS = 800
DEFAULT_MAX_LINE = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL,
    checked_at TEXT NOT NULL,
    tokens INTEGER NOT NULL,
    line_count INTEGER NOT NULL,
    issue_count INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS issues (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    line INTEGER NOT NULL,
    code TEXT NOT NULL,
    message TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Issue:
    """One finding tied to a line, or to the file when line is zero."""

    line: int
    code: str
    message: str

    def as_dict(self):
        return {"line": self.line, "code": self.code, "message": self.message}


@dataclass
class LintResult:
    """Findings plus size statistics for a single prompt file."""

    path: str
    tokens: int
    line_count: int
    issues: list = field(default_factory=list)

    @property
    def ok(self):
        return not self.issues

    def as_dict(self):
        return {
            "path": self.path,
            "tokens": self.tokens,
            "lines": self.line_count,
            "ok": self.ok,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def estimate_tokens(text):
    """Whitespace token count, close enough for a budget check."""
    return len(TOKEN_RE.findall(text))


def normalise_heading(text):
    """Reduce a heading to lowercase words so casing cannot hide duplicates."""
    return PUNCT_RE.sub("", text.lower()).strip()


def iter_headings(lines):
    """Yield (index, level, title) for headings outside fenced code blocks."""
    in_fence = False
    for index, line in enumerate(lines):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = HEADING_RE.match(line)
        if match:
            yield index, len(match.group(1)), match.group(2)


def section_is_empty(lines, index, level):
    """True when nothing sits between this heading and the next peer."""
    for cursor in range(index + 1, len(lines)):
        line = lines[cursor]
        if not line.strip():
            continue
        match = HEADING_RE.match(line)
        if match:
            return len(match.group(1)) <= level
        return False
    return True


def lint_text(text, path, max_tokens=DEFAULT_MAX_TOKENS, max_line=DEFAULT_MAX_LINE):
    """Lint prompt text and return a LintResult."""
    lines = text.splitlines()
    issues = []
    headings = list(iter_headings(lines))
    seen = {}

    for index, level, title in headings:
        key = normalise_heading(title)
        if not key:
            continue
        if key in seen:
            issues.append(Issue(index + 1, "duplicate-heading", f"heading '{title}' already used on line {seen[key]}"))
        else:
            seen[key] = index + 1

    for index, level, title in headings:
        if section_is_empty(lines, index, level):
            issues.append(Issue(index + 1, "empty-section", f"section '{title}' has no body"))

    for index, line in enumerate(lines):
        if len(line) > max_line:
            issues.append(Issue(index + 1, "long-line", f"line is {len(line)} characters, limit {max_line}"))

    tokens = estimate_tokens(text)
    if tokens > max_tokens:
        issues.append(Issue(0, "token-budget", f"prompt uses about {tokens} tokens, limit {max_tokens}"))

    issues.sort(key=lambda issue: (issue.line, issue.code))
    return LintResult(path=str(path), tokens=tokens, line_count=len(lines), issues=issues)


def lint_file(path, max_tokens=DEFAULT_MAX_TOKENS, max_line=DEFAULT_MAX_LINE):
    """Read a UTF-8 prompt file and lint it."""
    target = Path(path)
    return lint_text(target.read_text(encoding="utf-8", errors="replace"), target, max_tokens, max_line)


def connect(db_path):
    """Open the history database and make sure the schema exists."""
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def record(results, db_path):
    """Append one run per result plus one row per issue."""
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn = connect(db_path)
    try:
        with conn:
            for result in results:
                cursor = conn.execute(
                    "INSERT INTO runs (path, checked_at, tokens, line_count, issue_count) VALUES (?, ?, ?, ?, ?)",
                    (result.path, checked_at, result.tokens, result.line_count, len(result.issues)),
                )
                conn.executemany(
                    "INSERT INTO issues (run_id, line, code, message) VALUES (?, ?, ?, ?)",
                    [(cursor.lastrowid, issue.line, issue.code, issue.message) for issue in result.issues],
                )
    finally:
        conn.close()
    return checked_at


def recent_runs(db_path, limit=10):
    """Return the newest stored runs first."""
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT path, checked_at, tokens, line_count, issue_count FROM runs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    finally:
        conn.close()
    return [
        {"path": row[0], "checked_at": row[1], "tokens": row[2], "lines": row[3], "issues": row[4]}
        for row in rows
    ]


def build_parser():
    parser = argparse.ArgumentParser(prog="promptlint", description="Lint Markdown prompt files for structural problems.")
    parser.add_argument("paths", nargs="+", help="prompt files to lint")
    parser.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS, help="token budget per file")
    parser.add_argument("--max-line-length", type=int, default=DEFAULT_MAX_LINE, help="character limit per line")
    parser.add_argument("--store", type=Path, default=None, help="SQLite file for run history")
    parser.add_argument("--history", type=int, default=None, metavar="N", help="print the last N stored runs and exit")
    parser.add_argument("--json", action="store_true", dest="as_json", help="emit JSON instead of text")
    return parser


def format_text(results):
    lines = []
    for result in results:
        status = "ok" if result.ok else f"{len(result.issues)} issue(s)"
        lines.append(f"{result.path}: {result.tokens} tokens, {result.line_count} lines, {status}")
        for issue in result.issues:
            where = f"line {issue.line}" if issue.line else "file"
            lines.append(f"  {where}: [{issue.code}] {issue.message}")
    return "\n".join(lines)


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.history is not None:
        if args.store is None:
            parser.error("--history requires --store")
        rows = recent_runs(args.store, args.history)
        if args.as_json:
            print(json.dumps(rows, indent=2))
        else:
            for row in rows:
                print(f"{row['checked_at']} {row['path']} tokens={row['tokens']} issues={row['issues']}")
        return 0

    results = []
    for raw in args.paths:
        try:
            results.append(lint_file(raw, args.max_tokens, args.max_line_length))
        except OSError as exc:
            print(f"promptlint: cannot read {raw}: {exc}", file=sys.stderr)
            return 2

    if args.store is not None:
        record(results, args.store)

    if args.as_json:
        print(json.dumps([result.as_dict() for result in results], indent=2))
    else:
        print(format_text(results))

    return 0 if all(result.ok for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
