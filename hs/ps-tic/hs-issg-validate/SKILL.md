---
name: hs-issg-validate
description: Validate a client's Workday ISSG security export against the HiredScore template. Detects missing domain/business process entries and entries with wrong or missing operations. Use when asked to validate a Workday ISSG export, check client security permissions, or compare a client's ISSG file against the HiredScore template.
---
## Invocation format

```
/hs-issg-validate <check-type> <client-file> [--output [file]]
```

- `<check-type>` — required. One of `domains`, `bp`, or `all`.
- `<client-file>` — required. Path to the client's Workday ISSG export (.xlsx).
- `--output` — optional. Save results as an Excel report. Optionally followed by a path; if omitted, defaults to `~/Downloads/<client-stem>_report.xlsx`.

**Examples:**
```
/hs-issg-validate domains ~/Downloads/client.xlsx
/hs-issg-validate bp ~/Downloads/client.xlsx
/hs-issg-validate all ~/Downloads/client.xlsx
/hs-issg-validate all ~/Downloads/client.xlsx --output
/hs-issg-validate all ~/Downloads/client.xlsx --output ~/Downloads/client_report.xlsx
```

Parse the arguments in order: first arg is the check type, second arg is the client file path, optional `--output` flag (with or without a trailing path).

## When to use

Invoke this skill when the user:
- Types `/hs-issg-validate` with a check type and a client file path
- Provides a path to a client's Workday ISSG export (.xlsx) and asks to validate it
- Says "validate ISSG", "check the client's security export", "compare against template", or similar
- Asks which domains or business process permissions are missing from a client's ISSG

## How to run

Run via the wrapper script (handles venv setup and Drive downloads automatically):

```bash
bash ~/.claude/skills/hs-issg-validate/scripts/run.sh \
  --client "<client-file>" \
  --check <domains|bp|all>
```

To also export results as an Excel file:

```bash
bash ~/.claude/skills/hs-issg-validate/scripts/run.sh \
  --client "<client-file>" \
  --check <domains|bp|all> \
  --output "<output-path.xlsx>"
```

**When to add `--output`:** If the user says "save as Excel", "export to Excel", "download the results", or provides a third path argument, pass it as `--output`. Always save to `~/Downloads/<client-stem>_report.xlsx` unless the user specifies a different path. If a file with that name already exists, the script automatically appends `_1`, `_2`, etc.

## Bundled assets

The skill ships two files in `assets/` (synced from the repo, no download required):

- **`ISSG_HiredScore Template.xlsx`** — the HiredScore ISSG permissions template used for comparison
- **`02 HiredScore Request for Access to Workday ATS & HCM - May 2026.docx.pdf`** — the HiredScore ISSG reference document

## Interpreting the output

The script prints up to two tables:

**Table 1 — Missing entries:** Domains or business process types completely absent from the client's ISSG. These need to be added to the client's security group configuration in Workday.

**Table 2 — Missing operations:** Domains present but missing a required operation the client doesn't already have — including transitively, since `Get and Put` satisfies a `Get Only` requirement and `View and Modify` satisfies a `View Only` requirement. Extra operations beyond what's required, or a broader operation covering a narrower requirement, are fine and don't produce a row. The client needs to add only the genuinely missing operations to the existing domain entry.

Exit code `0` = no issues found. Exit code `1` = issues found. Exit code `2` = bad arguments or file not found.

## When invoked without arguments

If the user runs `/hs-issg-validate` with no arguments, respond with this usage description:

**Usage:** `/hs-issg-validate <check-type> <client-file> [--output [file]]`

| Argument | Required | Description |
|---|---|---|
| `domains` | — | Validate domain security permissions only |
| `bp` | — | Validate business process permissions only |
| `all` | — | Validate both |
| `<client-file>` | Yes | Path to the client's Workday ISSG export (`.xlsx`) |
| `--output [file]` | No | Save results as an Excel report. With a path: saves there. Without a path: saves to `~/Downloads/<client-name>_report.xlsx`. Existing files get `_1`, `_2`, … appended. |

**Examples:**

| Command | What it does |
|---|---|
| `/hs-issg-validate domains ~/Downloads/client.xlsx` | Validate domains only |
| `/hs-issg-validate bp ~/Downloads/client.xlsx` | Validate business processes only |
| `/hs-issg-validate all ~/Downloads/client.xlsx` | Validate everything, no report saved |
| `/hs-issg-validate all ~/Downloads/client.xlsx --output` | Validate everything, save report to `~/Downloads/` |
| `/hs-issg-validate all ~/Downloads/client.xlsx --output ~/Downloads/my_report.xlsx` | Validate everything, save report to specified path |

## What to tell the user

After running, **always reproduce the full script output verbatim** — never summarize or truncate the tables, even if they are long. Then add:
- For missing entries: tell the user these domains need to be added to the ISSG in Workday
- For missing operations: list which operations need to be added per domain
- If no issues: confirm the client's ISSG matches the HiredScore template

## Requirements

- Python 3.8+
- `openpyxl` — installed automatically by `run.sh` on first use
