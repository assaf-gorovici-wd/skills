# Paradox Confluence Spaces & Search Guide

Confluence lives on the same Atlassian Cloud site (`https://paradoxai.atlassian.net/wiki/`) as Paradox Jira, so `user-jira-ghe-paradox` → `executeApi` can query Confluence directly via `jira(fullUrl)` using the same API token.

**Token discipline:** Never dump raw Confluence JSON or HTML into context. Always project minimal fields (`id`, `title`, `space`, `url`, `lastModified`, `excerpt`) in the search call, and strip HTML/XML tags inside the JS sandbox when reading 1–2 matching pages.

---

## Space Routing Table

Pick spaces by tier — **never** run unscoped searches across all 200+ spaces unless targeted searches return nothing.

### Tier 1 — Always Search First (Highest SQL & Support Signal)

| Key | Space Name | What's Inside |
|---|---|---|
| `DTT` | Database Glossary | **#1 priority (~382 pages).** Pre-written troubleshooting SQL queries, table relationships, `applydb` vs `highio` guides. |
| `FA` | False Alarms | Known non-bugs / expected behaviors — fast check to rule out false alarms before deep investigation. |
| `TS` | Technical Support Engineering | TSE runbooks and investigation guides. |
| `VTT` | Vietnam TSE Team | Component-level TSE troubleshooting docs. |
| `Escalation` | Escalations | Past escalated issues and root-cause writeups. |

### Tier 2 — Conditional by Ticket Domain (Pick 1–3 Matching Keys)

| Ticket Area | Space Keys |
|---|---|
| **Scheduling / Calendars / Timezones** | `SP` (Conversational Scheduling), `SC` (Calendars Troubleshooting), `SI` (Interviews Troubleshooting), `SC1` (Communications Troubleshooting), `ST1` (Timezones Troubleshooting), `TLT` (Timezone Technical Logic), `CI` (Calendar Integrations) |
| **Integrations / ATS / Feeds / Auth** | `IT` (Integration Troubleshooting), `IDF` (Integrations & Data Feeds), `EITD` (Enterprise Integrations Tech Docs), `DF` (Data Feeds), `OF` (Outbound Feeds), `sFTP`, `SCIM`, `SSOS` (SSO), `IA` (Indeed Apply), `OIS` (Olivia Integrated Services), `Okta` |
| **Messaging / Channels / Unsubscribe** | `AM` (Assistant Messaging), `MC` (Messaging Channels), `CI1` (Candidate Inbox), `UL` (Unsubscribe), `Twilio`, `SendGrid`, `WhatsApp`, `Spam`, `EE` (Employee Communications) |
| **Hiring / Journeys / Workflows / Forms / Perms** | `Hire` (Hire / Conversational ATS), `CJ1` (Candidate Journey), `Workflows`, `Forms`, `Events`, `Approvals`, `ERAP` (Employee, Roles & Permissions), `MultiApp`, `UL1` (User Login), `I9`, `GIP` (Gryphon/Paradox I-9), `AT` (Admin Tools), `OA` (Olivia Assist) |
| **Jobs / Career Sites / Scrapes** | `PJ` (Paradox Jobs), `JS` (Job Search), `JSUT` (Job Scrape UI Tool), `CCS` (Conversational Career Sites), `CS1` (C# Scrapes) |
| **Database / Data / AI / Monitoring** | `DAT` (DatabaseTeam), `DATA` (Data Insights), `DKB` (Data Knowledge Base), `NLP`, `CA` (Contextual AI), `AAR` (Analytics & Reporting), `DT` (Datadog), `DS` (Dev Sentry) |
| **General Product / Eng Fallback** | `OLIVIA`, `DOC` (Product Documentation), `TECH`, `VET`, `IE`, `IL`, `DOPS` |

### Tier 3 — Client-Specific Space (Only When Ticket Names a Matching Client)

Search the client's space when investigating custom ATS mappings, special company settings, or client-specific workarounds:

- **Major client space keys:** `MCDONALDS` (McDonald's), `Lowes`, `Sodexo`, `FED` (FedEx), `Pfizer`, `Disney`, `GM` (General Motors), `Dell`, `Nike`, `Nestle`, `Mondelez`, `UKG`, `WFM` (Whole Foods Market), `CVSH` (CVS Health), `AW` (Amazon WFS), `KornFerry`, `KF` (KornFerry Adidas), `KM` (KornFerry - Metcash), `Darden`, `Valvoline2` / `VVECG`, `Optus`, `LMCO` (Lockheed Martin), `Novartis`, `AnheuserBusch`, `Neighborly` / `NCS`, `CommScope`, `Fonterra`, `GEODIS`, `MARKEL`, `PS` (Public Storage), `PRG1` (Panda Restaurant Group), `LCL1` (Loblaw), `FMC` (Fresenius), `CC` (Chick-fil-A), `SS` (Stanley Steemer), `CH` (Client Hub), `CS` (Client Spaces).

### Skip (Noise)

Do not include pod/team spaces (`PAD`, `POST`, `TLV`, `TM`, `TR`, `TTT`, `Sky`, `CHAOS`, `TMNT`, `TSC`, `WINE`), test/template spaces (`JIR`, `ITSAMPLE`, `TESTER`, `test`, `CT`, `KCTIP`, `TTAPT`, `TCS`, `BTC`), or unrelated admin spaces (`MR`, `GOT`, `IWP`, `PR2021`, `SCRM`, `PISS`, `PISH`, `PISD`, `PSD`, `HiredScore`).

---

## Reusable `executeApi` Snippets

### 1. Compact CQL Search (1 call)

Replace `TERMS` and `DOMAIN_SPACES` (and optional `CLIENT_SPACE`) based on the ticket:

```js
const base = "https://paradoxai.atlassian.net/wiki";
const terms = 'text ~ "<keyword1>" AND text ~ "<keyword2>"'; // keep concise; OR for synonyms
const tier1AndDomain = ["TS", "VTT", "Escalation", "FA", /* matched Tier 2 keys */];
const clientSpace = null; // e.g. "MCDONALDS" if applicable

const queries = [
  `space = "DTT" AND type = page AND (${terms})`,
  `space IN (${tier1AndDomain.map(s => `"${s}"`).join(",")}) AND type = page AND (${terms})`
];
if (clientSpace) {
  queries.push(`space = "${clientSpace}" AND type = page AND (${terms})`);
}

const seen = new Map();
const responses = await Promise.all(
  queries.map(cql => jira(`${base}/rest/api/search?cql=${encodeURIComponent(cql)}&limit=6`))
);
for (const res of responses) {
  if (!res.ok) continue;
  const data = await res.json();
  for (const r of (data.results || [])) {
    const id = r.content?.id;
    if (!id || seen.has(id)) continue;
    seen.set(id, {
      id,
      title: r.content?.title,
      space: r.resultGlobalContainer?.title,
      url: base + (r.url || ""),
      lastModified: r.lastModified?.slice(0, 10),
      excerpt: (r.excerpt || "").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim().slice(0, 220)
    });
  }
}
return [...seen.values()];
```

### 2. Fetch & Clean 1–2 Matching Pages (1 call)

Only fetch pages whose title/excerpt clearly match the ticket symptom. Strip Confluence storage HTML inside the sandbox so token usage stays tiny:

```js
const base = "https://paradoxai.atlassian.net/wiki";
const pageIds = ["<PAGE_ID_1>"]; // max 2 IDs

function cleanStorage(html) {
  return (html || "")
    .replace(/<ac:plain-text-body><!\[CDATA\[([\s\S]*?)\]\]><\/ac:plain-text-body>/g, "\n```\n$1\n```\n")
    .replace(/<\/(p|div|h[1-6]|li|tr|br)>/gi, "\n")
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
    .slice(0, 6000);
}

const pages = await Promise.all(pageIds.map(async id => {
  const res = await jira(`${base}/rest/api/content/${id}?expand=body.storage,space,version`);
  if (!res.ok) return { id, error: res.status };
  const p = await res.json();
  return {
    id,
    title: p.title,
    space: p.space?.key,
    lastModified: p.version?.when?.slice(0, 10),
    url: base + (p._links?.webui || ""),
    text: cleanStorage(p.body?.storage?.value)
  };
}));
return pages;
```
