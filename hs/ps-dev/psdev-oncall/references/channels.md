# Channels and links

## Alert channels

| Channel | ID | Query |
|---------|-----|--------|
| `#ps_dev_errors` | `C091KJXRAQM` | Warnings — OOM, success rate, queue load, infra |
| `#ps_dev_critical` | `C091MAGG2AE` | Critical alerts |
| `#not_live_clients_errors` | `CMTLL5FCK` | Non-live client errors (often plain `text`, not VM FIRING/RESOLVED) |

## OnCall roster

| Channel | ID |
|---------|-----|
| `#psdev_support` | `C08CJH4S9JS` |

Fetch latest message (`size: 1`, sort `ts` desc). Evaluate the current local system date/time provided in your environment context. If the message's `@ts` date matches **today** in the user's local timezone, report:

`Current OnCall: {message text}`

If empty or not in archive:

`For current oncall refer to #psdev_support or use /hsbot oncall command`

## Slack permalinks (unresolved only)

```
https://workday.enterprise.slack.com/archives/{channel_id}/p{ts_without_dot}
```

Example: ts `1779708028.588679` → `p1779708028588679`

## External links (unresolved only)

From alert `attachments`:

- `title_link` — Alertmanager
- `actions[]` where `text` contains `Groundcover`, `Grafana`, `Query` — use button `url`
