# promptlint-cli

Prompt files grow by accretion: a section is added and never filled, a
heading is reused, a paragraph balloons past the context window. promptlint-cli
reads a set of Markdown prompt files and reports the structural problems
that are cheap to fix before the prompt reaches a model.

## Quick start

```console
$ python -m promptlint prompts/*.md --max-tokens 800
prompts/system.md: 612 tokens, 48 lines, ok
prompts/summarise.md: 903 tokens, 71 lines, 3 issue(s)
  line 12: [duplicate-heading] heading 'Examples' already used on line 4
  line 27: [empty-section] section 'Constraints' has no body
  file: [token-budget] prompt uses about 903 tokens, limit 800
```

The exit code is 0 when every file is clean and 1 when at least one issue is
found, so the command can gate a pre-commit hook or a CI step.

## How it works

Each file is scanned once. Headings are matched outside fenced code blocks
(backtick and tilde fences are both recognised), normalised to lowercase
alphanumerics, and compared with the headings seen earlier in the same file.
A section counts as empty when the next non-blank line is another heading of
the same or higher level, or when the file ends. Line length is measured in
characters; the token count is a whitespace split, which tracks byte-pair
counts closely enough for a budget check.

## Options

| Flag | Default | Purpose |
| --- | --- | --- |
| `--max-tokens N` | 800 | Flag files above the token budget |
| `--max-line-length N` | 200 | Flag lines longer than N characters |
| `--store PATH` | off | Append results to a SQLite database |
| `--history N` | off | Print the last N stored runs and exit |
| `--json` | off | Emit machine-readable results |

## Output and exit codes

- `0` for no issues
- `1` for at least one issue
- `2` when a path could not be read

With `--json` each file becomes an object with `path`, `tokens`, `lines`, `ok`
and an `issues` array of `{line, code, message}` entries. The `line` value is
0 for file-level findings such as the token budget.

## Run history

`--store lint.sqlite3` writes one row per file per run plus one row per issue,
so token counts can be compared over time:

```console
$ python -m promptlint prompts/*.md --store lint.sqlite3
$ python -m promptlint --store lint.sqlite3 --history 3
2026-02-11T09:14:03+00:00 prompts/system.md tokens=612 issues=0
```

## Development

```console
$ python -m unittest discover -s tests
```

The suite covers heading normalisation, empty-section detection, long lines,
the token budget and the SQLite store. Only the standard library is used, so
there is nothing to install before running it.

## Limitations

Fenced blocks only suppress heading detection; a long line inside a fence is
still reported. Token counts are approximate. The SQLite history file is a
local artefact and should not be committed.

## License

MIT. See [LICENSE](LICENSE); the source lives at
https://github.com/gstanle2/promptlint-cli.
