---
name: confluence-md-sync
description: Edit Confluence pages efficiently by keeping a local file as the source of truth and publishing via a local CLI/REST script (not the token-heavy MCP tool) only when the user is ready to publish. Use whenever creating or iteratively editing a Confluence page, especially across multiple turns or small edits.
disable-model-invocation: true
---

# Confluence MD Sync

Editing Confluence pages directly through MCP on every turn is expensive: each iteration re-downloads the full page, re-uploads the full page, and burns tokens on content the model already saw. Use a local mirror instead and only sync when needed — and when you do sync, publish via a local CLI/REST script (not the MCP tool) so the page body is read from disk rather than streamed through the model context.

## Rules

1. Never use Confluence as the live editing surface for iterative changes.
2. Maintain exactly one local file per Confluence page as the source of truth. Any format is allowed — Markdown, Confluence storage-format XHTML, or a builder script that generates the body — pick whatever the publish path and page content need (e.g. storage-format XHTML for macro-rich pages: expands, code blocks, tables). Whatever you pick, make sure it works with the publish CLI.
3. For every follow-up edit, modify only the local file (or its generator).
4. Fetch from Confluence only once per page (on first interaction) or when the user explicitly asks to re-sync.
5. Push to Confluence only when the user asks to publish, or when local edits for the current request are complete and the user confirms — and push via a local CLI/REST script (see step 3), using the MCP update tool only as a fallback.
6. Never round-trip (fetch → edit → upload) on every small change.

## Workflow

### 1. First interaction with a page

- Decide the local file path and format (see "Local file location" below) and tell the user.
- If the local file does not exist:
  - If the page already exists in Confluence, fetch it **once** via MCP and save the content to the local file.
  - Otherwise, create an empty local file and draft content there.

### 2. Subsequent edits

- Apply changes directly to the local file (or its generator script) using normal file edit tools.
- Do **not** call any Confluence MCP fetch/update tools for these edits.
- Do not re-fetch the Confluence page unless the user explicitly says it may have changed remotely.

### 3. Publishing to Confluence

- Trigger sync only when the user asks to publish, or after confirming with the user that local edits are done.
- **Prefer the CLI + Confluence REST API over the MCP tool.** The MCP create/update tools force a full-page read and write through the model context on every publish, wasting tokens on content the model already has locally. Instead, push with a small local script (e.g. `curl` or a `urllib` helper) that reads the local file from disk and POSTs/PUTs it directly — the page body never has to pass through the model.
  - Auth: resolve `ATLASSIAN_EMAIL` + `ATLASSIAN_API_TOKEN` in this order, then send HTTP Basic auth (`base64(email:token)`):
    1. Already set in the environment
    2. `~/.config/paradox-skills/secrets.env` (machine-wide; preferred for any cloned repo)
    3. Project `app/.env` if present (e.g. gen-ai)
    Never print token values. If all are missing, tell the user to run `./setup.sh --check-secrets --profile <team>` from the skills repo.
  - Create: `POST https://<site>.atlassian.net/wiki/api/v2/pages` with JSON `{spaceId, parentId, status:"current", title, body:{representation:"storage", value:<file contents>}}`.
  - Update: fetch the current version number via `GET /wiki/api/v2/pages/<id>`, then `PUT /wiki/api/v2/pages/<id>` with `version.number` incremented.
  - Keep the publish script in the repo alongside the local file so re-publishing (and `--update <pageId>`) needs no model round-trip.
  - Network: these calls hit `*.atlassian.net`, so run the script with full network access.
- Only fall back to the Confluence MCP update tool if the API token is unavailable or the REST call cannot be made.
- After a successful sync, confirm the publish status (page id + URL) to the user.
- Keep the local file as the canonical version going forward.

## Local file location

Store the local file in a predictable, easy-to-find location:

- Prefer a workspace-local path such as `.confluence/<page-slug>.<ext>` or a path the user suggests, where `<ext>` matches the chosen format (e.g. `.md`, `.storage.html`).
- Use one file per Confluence page; never combine multiple pages into one file.
- Use the page title (kebab-cased) as the filename when no other name is given.
- Record the published page id alongside it (e.g. `.confluence/<page-slug>.page-id`) so the publish CLI can update in place instead of re-creating.

## Output expectations

Every response that touches a Confluence page should clearly state:

- The local file path (and format) being used.
- Whether Confluence was synced in this turn (`synced` / `not synced — local only`).
- If sync was deferred, a one-line note that local changes are ready to publish on request.
