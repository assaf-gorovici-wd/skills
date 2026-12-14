---
name: client-tickets
description: >-
  Allows browsing client tickets using the local HSAccountSettings information and the Jira MCP.
  Provide a client and an environment and the skill will fetch all potential matches (the provided client name will be matched against both the account_id and the account name and aliases), if found it will then reach out to Jira and collect all relevant ps-dev tickets as well as support and dev tickets and display them along with a breakdown of the ticket reporter and assignee.
  Issues that match Jira only outside summary/description, or mention the client only as a negative reference (e.g. unable to replicate on that tenant), are listed under an optional Potential Matches section at the end instead of the main tables.
---

# Client Tickets (PS-dev)

Use the **Jira MCP** to return client-scoped tickets. **Implementation / PS-dev work** always comes from **`project = HSDLV`** only. **Support** and **related dev** use **`project = HSSPT`** and **`project = HSDEV`** respectively with the **same client predicate** as HSDLV. Follow the **Workflow** below; discover **field names** when needed—do not invent custom field IDs without discovery or user confirmation.

## Absolute rule — Jira is read-only

This skill **never** changes Jira. **No exceptions**—not if the user asks, not for convenience, not to “fix” data.

**Forbidden (non-exhaustive):** transition or change status; add, edit, or delete **comments**; change **assignee**, **reporter**, or any **field**; create, delete, clone, or bulk-edit **issues**; add or remove **issue links**, **labels**, **components**, **versions**, or **attachments**; log **work**; edit **description** or **summary**; run **configuration** or **admin** changes; use any MCP tool whose purpose is **write** or **update** when the outcome would alter Jira data or project configuration.

**Allowed:** **`jira_search`**, **`jira_search_fields`**, **`jira_get_issue`**, and other **read-only** discovery that does not mutate Jira.

If the user wants a ticket updated, say they must do it in **Jira** (or use a different workflow explicitly built for edits)—this skill **only lists**.

### Jira `jira_search` budget (hard cap)

For **one** client-tickets run (one answered report):

- **HSDLV:** **at most 8** **`jira_search`** invocations — **split-query** strategy (**Done** slice, **Epics**, **In progress**, **Open**), then when **`<environment_scope_predicate>`** is on **`B_env`** and cap remains, the **Flagged / impediment supplement** on **`B_client`** (**`references/phase-jira-aggregation.md`**) — **required** when its **When to run** conditions hold (**do not** skip to save calls). Still within the **8** cap. Each distinct call (including pagination `start_at` / `page_token`) counts.
- **HSSPT:** **exactly 1** **`jira_search`** — `ORDER BY updated DESC`, MCP **`limit` = 50** (same ceiling as **HSDLV** **Epics** / **Open**—wide enough for **Surface split** and **`### Potential Matches`**; auxiliary tables still show **`min(K, 5)`** primary-surface rows per **`references/phase-output-formatting.md`**). **No** pagination follow-up for HSSPT.
- **HSDEV:** **exactly 1** **`jira_search`** — same as HSSPT.
- **Combined main report ceiling:** **at most 10** **`jira_search`** calls (**8** + **1** + **1**), excluding the **client-not-found** diagnostic below.
- **Counts toward this cap:** only **`jira_search`** (each call with a `jql`, including pagination follow-ups).
- **Does not count:** **`jira_search_fields`**, **`jira_get_issue`**, and other read-only tools—use **sparingly** (prefer **`HSAccountSettings`** + **`references/jira-jql-patterns.md`** before any field discovery). **Also does not count:** (1) the **single** diagnostic **`jira_search`** allowed under **Client not found — early stop** in **`references/phase-account-environment-selection.md`** (that probe runs **only** when that gate triggers and **must not** be used as a substitute for the main ticket searches when the gate does **not** apply); (2) **at most one** **`jira_search`** used **only** for **Step 0.1 — verify works** in **`references/phase-account-environment-selection.md`** (connectivity check; **must not** substitute for main branch searches or populate the report).

**Forbidden under this skill:** **`jira_search`** beyond the ceilings above (except the **client-not-found** diagnostic and **one** **Step 0.1** **verify-works** search). **No** searches used **only** to populate implementers beyond merged **HSDLV** results. Derive **Implementers** and **Latest Assigned** **only** from **HSDLV** issues returned across **all** **`jira_search`** calls for **HSDLV** this run (core branches **plus** supplement when executed — merged, deduped by key — **`references/phase-jira-aggregation.md`**).

## Prerequisites

| Requirement | Purpose |
|-------------|---------|
| **Jira MCP** enabled (`jira_search`, optionally `jira_search_fields`, `jira_get_issue`) | Issue search and field discovery (**read-only**; see **Absolute rule** above) |
| **Project keys (fixed)** | **HSDLV** = main implementation slice; **HSSPT** = support; **HSDEV** = related dev—do not substitute other keys unless the user explicitly overrides |
| **HSAccountSettings** (recommended, for **account_id** + **aliases**) | Local clone of **`HiredScore/HSAccountSettings`** — **`HIREDSCORE_SETTINGS_PATH`** or **`~/HSAccountSettings`**. Used per **`references/phase-account-environment-selection.md`**. |

If Jira MCP is **not Available** after **`references/phase-account-environment-selection.md`** — **Step 0.1** (missing, not invokable, verification failed, or **Uncertain** with **no** successful probe), **do not** fabricate ticket lists. Emit **Step 0.1** structured selection (**Global hard rule**; **`id`:** **`no`** with **`label`:** **`None — exit without a report`**, then **`yes`**) before HS-only work — **or** honor **`Jira MCP unavailable — cancelled.`** / HS-only continuation per that file. When Jira is **Available** (**Step 0.1** passed), **never** use that **Step 0.1** prompt.

---

## Workflow — phased references

**This `SKILL.md` is the orchestrator.** For **each** new client-tickets report request, apply **`references/phase-account-environment-selection.md`** — **Global hard rule** (top of that file) governs **every** structured user choice through **Step 0** and account selection. **Step 0.1** (Jira MCP **exists** + **live function**) runs **first** inside that file (may use **at most one** excluded **`jira_search`** for verification — **not** part of the main **8+1+1** budget); **Step 0.2** collects remaining inputs. Then read and apply the phase files below **in order**, unless an earlier step **ends the run** (**Step 0.1** **`no`** / **None**, environment cancel line, client-not-found exact message, or a **selection-only** turn that waits for user input).

| Phase | File | Responsibility |
|-------|------|------------------|
| **0 — Step 0.1 Jira readiness** | **`references/phase-account-environment-selection.md`** — **Step 0.1** | **First:** confirm Jira MCP is **invokable** **and** **working** (**`jira_search_fields`** and/or **≤1** excluded **`jira_search`** — see that file). **Unavailable** (or **Uncertain** with **no** successful probe) → structured **AskQuestion** only (**Global hard rule**): **`no`** → **`Jira MCP unavailable — cancelled.`**; **`yes`** → continue **phase 1** then **HS-only** output (**skip** phases **2–3**). Payload: **`None`** label on **`id`:** **`no`**, then **`yes`**, **`allow_multiple`:** **`false`**. **Available** → **no** **Step 0.1** prompt; continue to **Step 0.2** in the same file, then **phase 1**. |
| **1 — Account & environment** | **`references/phase-account-environment-selection.md`** | **Step 0.2** inputs, client string rules, **`HSAccountSettings`** scan (**cache between runs** in session — **`git status`** / **`git diff`** or **mtime** + dir diff to invalidate; **re-read only changed** YAML; cold start = full scan), exact / partial / bundle / Step A fuzzy, environment tiers — all structured choices per **Global hard rule** (**`allow_multiple`:** **`true`** where specified, first **`__none__`** row **`None — exit without a report`** on bundle/partial/env; **no** **`__all__`** on bundle/partial—select every row to include all; env includes **`__all__`** tier row per that file). |
| **2 — Aggregation** | **`references/phase-jira-aggregation.md`** | **Skip** when the run is **HS-only** after **Step 0.1** **`yes`**. Else: **Client predicate** from final **`S`**, **Step 1** field discovery, **Step 2** JQL (environment, adaptation, explicit work-type, aux projects), **Step 3** **`jira_search`**, **Implementers** / **Latest Assigned** resolution from **HSDLV** results. |
| **3 — Output** | **`references/phase-output-formatting.md`** | **HS-only report** when **Step 0.1** **`yes`**; else full report: four-line **Report header**, **`### HSAccountSettings (client matches)`**, optional **`### Flagged tickets (F)`** (only if **F ≥ 1**), **HSDLV** / **HSSPT** / **HSDEV** sections, optional **`### Potential Matches (P)`** (only if **P ≥ 1** — issues matched **outside** **summary** and **description**, or **only** **`negative_client_reference_surface`** per **`references/phase-jira-aggregation.md`**), row caps (**HSDLV Open** defaults to **`min(O, 10)`** table rows—never prose-only when **O ≥ 1**), footnotes, **Printed JQL**. **One complete report per user message**—see **`### Single response — one complete report (mandatory)`** in that file (no draft then revised tables in the same answer). |

**Shared pattern reference:** **`references/jira-jql-patterns.md`** — use when those phase files point to it (alias table, PS-dev assignee hints, environment note).

**Early stop:** If **Step 0.1** returns **`Jira MCP unavailable — cancelled.`** (user chose **`no`** / **None**), or phase **1** outputs **`Environment selection — cancelled.`**, **`Client selection — cancelled.`**, **`HS bundle selection — cancelled.`**, or a **Client not found** exact line from its **Messages** table, **do not** run phases **2–3** for that turn.

**After a selection-only turn** (**Step 0.1** **`yes`** — proceed HS-only; HS bundle; HS partial; fuzzy Step A; or environment tier prompt): the **next** user message continues the run—after **Step 0.1** **`yes`**, run **phase 1** then **HS-only** **`references/phase-output-formatting.md`** (**no** phases **2–3**). Otherwise re-enter phase **1** as needed, then **2**, then **3**.

---

## Optional deep reference

For maintained JQL fragments, default projects, and field IDs specific to HiredScore PS-dev, update **`references/jira-jql-patterns.md`** when the team agrees on canonical values.

---

## Evals and iteration

Benchmark prompts and expectations live in **`evals/evals.json`**. After runs, use the org **hs-create-claude-skill** workflow (`eval-viewer/generate_review.py`, grader) to iterate on this skill.
