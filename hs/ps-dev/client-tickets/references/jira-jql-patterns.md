# Jira JQL patterns (PS-dev — maintain locally)

This file is **optional team-maintained** context. Canonical behavior is split across **`../SKILL.md`** (orchestrator + read-only + search budget) and **`phase-account-environment-selection.md`**, **`phase-jira-aggregation.md`**, **`phase-output-formatting.md`**. Update this when project keys, custom fields, or standard labels stabilize so agents need less discovery per run.

**Account id not in Jira?** Resolve **`account_id`** from **`HSAccountSettings`** (`account_settings/<env>/<account_id>/`) per the main skill — folder name is the id; YAML may hold **`company_name`** / aliases. The main skill uses **exact** equality for HS auto-match (no silent substring). **Substring** matches surface only in the **HS partial match selection** prompt for explicit user choice. After an **exact** anchor, apply **same-customer expansion**: include **every** scanned bundle whose **`company_name`** equals any matched row’s **`company_name`** (non-empty, normalized). **`<client_predicate>` must OR** every resulting folder/`_id` **and** **`company_name`** (plus **`company_aliases`**) — tickets may use only one form.

**HSAccountSettings table in reports:** list **every** matching **`account_settings/<environment_root>/<folder>/`** (one table row per pair). Columns include **Live** (**`is_live_client`** from YAML, per **`references/phase-output-formatting.md`**). **Do not** show **only** `all_environments` when the same client also appears under `preprod`, `production`, `production_de`, etc. After same-customer expansion, run **folder-name closure**: for every matched folder name **`f`**, add **`(R, f)`** for **each** environment root **`R`** where **`account_settings/R/f/`** exists—overlays often lack **`company_name`** (e.g. **`production_de/capita_preprod`**, **`preprod/capitapreview`**).

## Default project keys

| Project | Key | Notes |
|---------|-----|--------|
| PS-dev implementation (main) | **HSDLV** | Client implementation sections |
| Support | **HSSPT** | Support section |
| Related dev | **HSDEV** | Related dev section |

## Client dimension

How PS-dev records **client** in Jira (pick one primary approach):

- **Custom field:** name / `cf[#####]` / example JQL fragment:
- **Labels:** pattern (e.g. `client-<slug>`):
- **Component:**

### Alias table (codename ↔ display name ↔ account_id)

Maintaining rows here lets the agent **OR** JQL clauses when the user gives only one identifier and **fill the report header** without guessing.

| Codename | Display / legal name | Account ID | Notes |
|----------|----------------------|------------|--------|
| `EXAMPLE_ONLY` | Example Client Name | `EXAMPLE_ACCOUNT_ID` | EXAMPLE ONLY — replace with live values before use |
<!-- EXAMPLE ONLY — rows below this header are placeholders and must not be used in JQL -->

## PS-dev assignee detection (for “Latest Assigned” header)

How to tell **PS-dev humans** apart from customers, bots, or other assignees:

- **Service accounts:** Always exclude (same patterns as the main skill — `svc` bots, default assignee service users).
- **Strong signal (preferred):** Jira **group** membership, **`accountType`**, or **email domain** the team treats as PS-dev — document here when known (e.g. `hiredscore.com`, internal group name).
- **Fallback:** If nothing is documented yet, treat **any non-service human assignee** on the client slice as eligible and say so once in an optional footnote (`assignee filter: any human on slice`).

## Adaptation tickets

**Adaptation-focused** requests: **omit environment from JQL** on **HSDLV**, **HSSPT**, and **HSDEV**—queries across **all** environments. Same HSDLV sections/tables plus HSSPT/HSDEV tables. **No** footnotes about missing env keywords (see main **`SKILL.md`**).

### General adaptation work (cross-tier — with tier selection)

**Data Adaptation**, **Req Adaptation**, **Application Adaptation**, and similar PS-dev work is often **not** tagged with **preprod** / **staging** / **production** in the **summary** even though it applies to the implementation. When the user names **one or more environment tiers** but the run is **not** **adaptation-focused** and **not** explicit **BP** / **business process** (environment-omit), **still OR** this predicate into the **environment** position of **HSDLV**, **HSSPT**, and **HSDEV** JQL so adaptation tickets match **whatever tiers they selected** (e.g. **preprod** alone, **production** alone, or **preprod OR production**).

**`<environment_scope_predicate>`** (use inside the main **`AND`** after **`<client_predicate>`**):

```text
((<environment_predicate>) OR (<adaptation_general_predicate>))
```

**`<adaptation_general_predicate>`** — **summary**-scoped (tune if Jira noise; escape quotes per instance):

```jql
(summary ~ "Data Adaptation" OR summary ~ "Data Adaptations" OR summary ~ "Req Adaptation" OR summary ~ "Req Adaptations" OR summary ~ "Application Adaptation" OR summary ~ "Application Adaptations" OR summary ~ "Adaptations")
```

**Rules**

- **Do not** use a bare **`summary ~ "Adaptation"`** (singular, alone) — too noisy next to **`text`** fallbacks. **`summary ~ "Adaptations"`** (plural) is **allowed** here because it still ties to adaptation-style titles (**Opt In/Out Adaptations**, **Data Adaptations Setup**, etc.); it is **only** combined with the rest of **`B_env`** after **`<client_predicate>`**, which limits breadth.
- **`references/phase-jira-aggregation.md`** — **Step 2** builds **`<environment_predicate>`** as today; then wraps it with **`OR (<adaptation_general_predicate>)`** into **`<environment_scope_predicate>`** for **HSDLV** / **HSSPT** / **HSDEV** when tiers apply.
- **Adaptation-focused** or **BP** environment-omit runs: **do not** add this wrapper — JQL already spans all tiers **without** **`<environment_predicate>`**.

## Environment dimension

When the user selects **several** Jira tiers in one run, **`<environment_predicate>`** is **`(P₁ OR P₂ OR …)`**—one sub-predicate per tier at the top level (see main **`SKILL.md`** **Step 2**). **`__all__`** in the environment tier structured prompt (**`references/phase-account-environment-selection.md`** — **Global hard rule**) means OR **every** tier row offered in that prompt (same shape). **Preprod ↔ staging** expansion applies **only** inside **`P_preprod`**, not across unrelated tiers.

For **preprod**-tier client slices, **`preprod` and `staging` are interchangeable in JQL**: OR both (and common variants such as `Preprod`, `Workday Staging`, `UAT Staging`) **inside that tier’s** sub-predicate—do not run separate searches for each word unless technically unavoidable.

For **production**-tier client slices, **`production` and `prod` (any casing, e.g. `PROD`, `Prod`) are interchangeable in JQL** for the **same tier**: treat them as the same environment signal. When building **`P_production`**, **OR** clauses that cover **both** (e.g. `summary` / `description` / `text` or the system **`environment`** field—whatever the project already uses) so tickets titled *`Client - PROD - …`* or *`… Production …`* are not dropped because only one word appears in the **summary**. This applies to **`P_production`** only—**do not** repurpose it for unrelated “prod” substrings; if a bare `~ "prod"` is too noisy on your instance, restrict to the same phrasing patterns the team already uses (e.g. with **`-`**, **`|`**) or add **`text`** / **`description`** conjuncts under **`client_predicate`**.

Allowed values and field:

| Jira value | User-facing synonym |
|------------|---------------------|
| | |

## Flagged tickets (report section)

The optional **`### Flagged tickets (F)`** block uses **Flagged detection** in **`references/phase-output-formatting.md`** on issues from the **merged** set: **HSDLV** four core branches **plus** the **Flagged / impediment supplement** when run (**`references/phase-jira-aggregation.md`**), **HSSPT**, **HSDEV**. The supplement is the **`jira_search`** that pulls **client-scoped** **Impediment**/**flagged** issues (**including Sub-tasks**) that **missed** **`<environment_scope_predicate>`** on the four branches.

### Flagged / impediment supplement (JQL)

Use as **`<flagged_impediment_jql>`** inside **`B_client AND (...)`** when **`phase-jira-aggregation.md`** runs the supplement (**environment** present on **`B_env`**; cap allows).

| Instance | **`<flagged_impediment_jql>`** (append inside outer `AND (...)`) | Notes |
|----------|-------------------------------------------------------------------|--------|
| **`jira2.workday.com`** **HSDLV** | **`(Flagged = Impediment OR cf[10000] in ("Impediment"))`** | **`Flagged`** is the board **Impediment** option; **`cf[10000]`** is the same signal on some payloads. If Jira **errors** on one conjunct, drop it and retry **once** with the other only (counts toward **8** cap). **Do not** use raw **`flagged = true`** here — **`true`** is a **reserved JQL word** on this instance. |

### Flagged / Impediment (field list)

Add **`jira_search`** **`fields`** for each id below **in addition to** **`flagged`**, for the project column indicated, so Impediment raised on the board counts as **flagged** in the report.

| Where | Extra `fields` fragment | When to treat as flagged |
|-------|-------------------------|---------------------------|
| **HSDLV** on **`jira2.workday.com`** (PS-dev) | **`customfield_10000`** | Value is **`["Impediment"]`**, another array entry matching **Impediment**, or string/object containing **Impediment** (see **`phase-output-formatting.md`** rules). |
| **HSSPT** / **HSDEV** | *(same if field exists on those projects)* | Same value rules; if the field does not exist on a project, omit for that project’s query. |

If your instance uses a **different** id for the legacy “Flagged” / **Impediment** dropdown, add a row here after confirming with **`jira_search_fields`**.

## HSDLV split queries (`statusCategory` + `issuetype` on branches only)

Default **HSDLV** execution uses **four** tier-scoped JQL branches on **`B_env`** (**`references/phase-jira-aggregation.md`** **Step 3**), plus the **client-wide flagged/impediment** supplement on **`B_client`** when **`<environment_scope_predicate>`** is on **`B_env`** and cap allows (**`references/phase-jira-aggregation.md`** — **mandatory** when **When to run** holds). **Done** (`statusCategory = Done`, **`issuetype != Epic`**, **`limit` = 5**), **Epics**, **In progress** (`statusCategory = indeterminate`; retry **`"In Progress"`** string only on Jira **error**), **Open** (`statusCategory = "To Do"` or **`new`** per instance). **`issuetype`** appears **only** on those **HSDLV** branches. **HSSPT** / **HSDEV** use **one** query each: **`ORDER BY updated DESC`**, MCP **`limit` = 50** (classification merge; auxiliary section tables still cap at **five** primary-surface rows per **`references/phase-output-formatting.md`**), no **`issuetype`**.

PS-dev work often appears in **summaries** while **`issuetype`** is **`Task`**—the **Open** / **In progress** branches still return those issues because they do **not** filter on implementation-track type names.

## Example JQL fragments (template)

**HSDLV Done slice (five rows):**

```jql
project = HSDLV AND <client_predicate> [AND ((<environment_predicate>) OR (<adaptation_general_predicate>))] AND statusCategory = Done AND issuetype != Epic ORDER BY updated DESC
```

Use **`((<environment_predicate>) OR (<adaptation_general_predicate>))`** only when the run applies **tiers** per **General adaptation work** above; when the run **omits** environment (**adaptation-focused** / explicit **BP**), omit that whole **`AND (...)`** group.

**HSSPT / HSDEV** (MCP **`limit` = 50** for merge and **Surface split**; auxiliary tables show **`min(K, 5)`** primary-surface rows—same client + **environment scope** + optional **`work_type_predicate`** as **HSDLV**):

```jql
project = HSSPT AND <client_predicate> [AND ((<environment_predicate>) OR (<adaptation_general_predicate>))] [AND <work_type_predicate>] ORDER BY updated DESC
project = HSDEV AND <client_predicate> [AND ((<environment_predicate>) OR (<adaptation_general_predicate>))] [AND <work_type_predicate>] ORDER BY updated DESC
```

Add **`AND <work_type_predicate>`** to **HSDLV** branch **`B`** when the user asked for an **explicit work-type** slice.

**User-visible output:** The skill **does not** append these queries to the report unless the user **explicitly** asks for JQL—see main **`SKILL.md`** **Printed JQL (optional output)**.
