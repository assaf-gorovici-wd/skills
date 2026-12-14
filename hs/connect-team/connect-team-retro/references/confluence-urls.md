# Confluence URL convention

The Confluence MCP runs through a local proxy and returns URLs like `http://127.0.0.1:3737/...`.

**Never** embed proxy URLs in chat, page bodies, or summaries.

| MCP returns | Use in output |
|-------------|---------------|
| `http://127.0.0.1:3737/pages/viewpage.action?pageId=<id>` | `https://confluence.workday.com/pages/viewpage.action?pageId=<id>` |
| `http://127.0.0.1:3737/display/HSCG/Sprint+Retro` | `https://confluence.workday.com/display/HSCG/Sprint+Retro` |

Fixed pages for this skill:

| Page | pageId | Canonical URL |
|------|--------|---------------|
| Sprint Retro (parent) | `3884810738` | https://confluence.workday.com/display/HSCG/Sprint+Retro |
| Retro template | `3884450395` | https://confluence.workday.com/pages/viewpage.action?pageId=3884450395 |
