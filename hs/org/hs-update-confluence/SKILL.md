---
name: hs-update-confluence
description: >-
  Safely update Confluence pages while preserving inline comments. Use when
  editing Confluence page content, removing expand macros, updating tables,
  or making any changes to a Confluence page via REST API.
---

# Update Confluence Page (Preserving Inline Comments)

## Critical Rule

**Always preserve all `ac:inline-comment-marker` tags.** These anchor inline comments to specific text on the page. Removing or altering a marker tag orphans the associated comment.

## Workflow

### 1. Fetch the page

```bash
curl -s -H "Authorization: Bearer $MCP_CONFLUENCE_TOKEN" \
  "https://confluence.workday.com/rest/api/content/{PAGE_ID}?expand=body.storage,version" \
  | python3 -c "
import json, sys
data = json.load(sys.stdin)
print('VERSION:', data['version']['number'])
with open('/tmp/confluence_page.html', 'w') as f:
    f.write(data['body']['storage']['value'])
print('Markers:', data['body']['storage']['value'].count('ac:inline-comment-marker'))
"
```

Record the **version number** and **marker count** before editing.

### 2. Locate inline comment markers

Before editing any text, check whether it contains or is near a marker:

```bash
grep -n "ac:inline-comment-marker" /tmp/confluence_page.html
```

Marker format:
```html
<ac:inline-comment-marker ac:ref="UUID">text</ac:inline-comment-marker>
```

When editing text wrapped by a marker, keep the marker tags intact and change only the text inside or around them.

### 3. Make edits

Use `StrReplace` on `/tmp/confluence_page.html`. For each edit:
- Include enough surrounding context to make the match unique
- If the target text contains a marker tag, include the full marker in both `old_string` and `new_string`

### 4. Verify markers preserved

After all edits, count markers again -- must match the original count:

```python
python3 -c "
with open('/tmp/confluence_page.html') as f:
    content = f.read()
print(f'Markers: {content.count(\"ac:inline-comment-marker\")}')
"
```

**Do not push if the count changed.**

### 5. Push the update

Increment the version number by 1:

```python
python3 -c "
import json, os, urllib.request

with open('/tmp/confluence_page.html', 'r') as f:
    content = f.read()

payload = json.dumps({
    'version': {'number': NEW_VERSION},
    'title': 'PAGE_TITLE',
    'type': 'page',
    'body': {'storage': {'value': content, 'representation': 'storage'}}
}).encode('utf-8')

req = urllib.request.Request(
    'https://confluence.workday.com/rest/api/content/{PAGE_ID}',
    data=payload, method='PUT',
    headers={
        'Authorization': f'Bearer {os.environ[\"MCP_CONFLUENCE_TOKEN\"]}',
        'Content-Type': 'application/json'
    }
)

with urllib.request.urlopen(req) as resp:
    result = json.loads(resp.read())
    print(f'Version {result[\"version\"][\"number\"]}')
"
```

## Common Operations

### Embed a mermaid diagram

Confluence doesn't have a native mermaid macro. Use the HTML macro with mermaid.js from CDN. Each diagram needs a unique `ac:macro-id`.

```html
<ac:structured-macro ac:macro-id="mermaid-diagram-NNN" ac:name="html" ac:schema-version="1"><ac:plain-text-body><![CDATA[<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script>
<div style="transform-origin: top left;">
  <div class="mermaid">
flowchart TB
    A["Step 1"] --> B["Step 2"]
    B --> C["Step 3"]
  </div>
</div>
<script>
  mermaid.initialize({ startOnLoad: true });
</script>]]></ac:plain-text-body></ac:structured-macro>
```

Key points:
- The entire diagram goes inside `<![CDATA[...]]>` within `<ac:plain-text-body>`
- Mermaid syntax (flowchart, sequenceDiagram, etc.) goes inside `<div class="mermaid">`
- The `<script>` loading mermaid.js must be included in every diagram block
- Use `transform-origin: top left` on the wrapper div for proper scaling
- Increment the `ac:macro-id` suffix (`mermaid-diagram-001`, `002`, etc.) for each diagram on the page

### Reply to an inline comment (threaded)

The MCP `confluence_reply_to_comment` tool may post replies as page-level comments. Use the REST API directly for proper threading:

```python
payload = json.dumps(
    {
        "type": "comment",
        "container": {"id": "PAGE_ID", "type": "page"},
        "ancestors": [{"id": "PARENT_COMMENT_ID"}],
        "body": {
            "storage": {"value": "<p>Reply HTML</p>", "representation": "storage"}
        },
    }
)
# POST to https://confluence.workday.com/rest/api/content
```

### Get comment details with timestamps

The MCP tool returns empty timestamps. Use REST directly:

```bash
curl -s -H "Authorization: Bearer $MCP_CONFLUENCE_TOKEN" \
  "https://confluence.workday.com/rest/api/content/{PAGE_ID}/child/comment?expand=body.storage,version,extensions.resolution"
```

## Rollback

Confluence keeps version history. If comments are lost, revert to a previous version from the page's "..." menu > Page History.
