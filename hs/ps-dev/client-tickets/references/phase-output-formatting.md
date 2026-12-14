# Phase: Output formatting (client-tickets)

Report **header**, **`### HSAccountSettings (client matches)`** table, optional **`### Flagged tickets (F)`** (only when **F ≥ 1**), **HSDLV** / **HSSPT** / **HSDEV** sections, optional **`### Potential Matches (P)`** (only when **P ≥ 1**), caps, footnotes, and **Printed JQL**. Runs after **`references/phase-jira-aggregation.md`** when emitting a full Jira-backed report (not a selection-only or cancel turn). **HS-only report** (after **Step 0.1** **`yes`**) omits Jira sections entirely — see **HS-only report (Jira MCP skipped)** below.

**Selection-exception turns** (**Step 0.1** **only** when Jira is **not Available** — missing, not invokable, verification failed, or **Uncertain** with **no** successful probe; HS bundle / partial / fuzzy / environment — **Global hard rule** in **`references/phase-account-environment-selection.md`**) — when those apply, **do not** emit the four-line header or body until the prompt is answered and the account phase completes. **Never** use the **Step 0.1** selection prompt when Jira is **Available**.

---

### Single response — one complete report (mandatory)

For **each** user-facing answer that contains a full client-tickets report:

1. **Emit the report exactly once.** Build the full structure (header, **Surface split**, section counts, tables) **before** writing any user-visible markdown. The user must see **one** complete version of every table and section—not a first pass and then a revised or “fixed” copy of the same table in the **same** message.
2. **Forbidden in a single answer:** duplicate **###** sections for the same logical content; two or more versions of the same table (e.g. “placeholder” then “corrected”); narrative that says the following table “replaces” or “updates” an earlier table in the **same** reply; pasting partial tables and then completing them later in the **same** reply.
3. **If** data is still being reconciled, **do not** stream partial ticket tables—finish **Jira** reads and classification first, then output. If a follow-up message is required (rare), that **next** message may be a full fresh report; still **one** complete report per message.

---

### Report header (must be the very first lines of output)

Output **must** open with **exactly these four labels** in this order, then a blank line, then the **body** per **Structure** in **Step 4 — Present results** below (optional **`### HSAccountSettings (client matches)`**, optional **`### Flagged tickets (F)`** when **F ≥ 1**, then HSDLV sections, etc.). No other text (no tables, no JQL) **before** the four-line header block—including **no** introductory paragraph that explains read-only mode, how preprod/staging were OR’d in JQL, that **`svc hs-defassignee`** is shown as **`NONE`**, or that epics are last. Those are **agent** rules, not **user** copy.

---


**User-facing shape (mandatory):** Emit **four consecutive lines** as normal markdown text (same look as prior client-tickets runs). **Do not** wrap these four lines in a markdown code fence (` ``` `). No leading bullets, no table, no `#` heading before line 1. Each line is **`Label: value`**. Put **one blank line** after line 4, then the first `###` body section (**`### HSAccountSettings (client matches)`** when included, then **`### Flagged tickets (F)`** when **F ≥ 1**, then the first **HSDLV** **`###`** heading; **`### Potential Matches (P)`** is **last** among ticket sections—see **Step 4 — Present results**). Use fenced **` ```jql `** blocks **only** when **Printed JQL** applies (see **Step 4 — Present results** below).

**Example** (placeholders only):

Client (full name): Acme Legal Name Inc.  
Account ID alias: acme_prod  
Implementers: Jane Doe, Pat Lee  
Latest Assigned: Jane Doe — [HSDLV-1234](https://jira.example/browse/HSDLV-1234)

If no eligible assignee for line 4, it is exactly: `Latest Assigned: Unknown` (no link).

| Line | Content |
|------|--------|
| **Client (full name)** | Legal or primary display name (not the codename alone unless no better name exists—then say so). |
| **Account ID alias** | **Comma-separated** list of **every distinct** HS bundle identifier (**folder name** or **`_id`**) in final **`S`** after **HS account bundle selection** (or **`S_full`** when **|B| ≤ 1**), **sorted alphabetically**. **No** prose on this line. Use **`Unknown`** if unresolved. If several distinct legal names appear across selected bundles, note that **only** under **`### HSAccountSettings`** (not on this line). |
| **Implementers** | People driving this client’s implementation — derived from **HSDLV** issues only (same rules as **`references/phase-jira-aggregation.md`** — **Resolution order for implementers**). **Ignore** HSSPT/HSDEV for this line. **HS-only report (Jira MCP skipped):** always **`Implementers: Unknown`**. |
| **Latest Assigned** | The **human assignee** on **HSDLV** used as the latest-assignment proxy (same eligibility as **`references/phase-jira-aggregation.md`** — **Resolution for Latest Assigned**—typically PS-dev). **Must** use an **HSDLV** issue **key** as a **markdown browse link**. Use **`Unknown`** when no eligible assignee exists on **HSDLV** results. **HS-only report (Jira MCP skipped):** always **`Latest Assigned: Unknown`** (no link). |

---


### HSAccountSettings matches (presentation)

**Placement:** Immediately **after** the **four-line header** and **one blank line**, **before** **`### Flagged tickets (F)`** (when **F ≥ 1**) and **before** the first **HSDLV** **`###`** section — unless the repo is unavailable, in which case omit this block entirely.

**When to include**

- **Include** whenever **`HSAccountSettings`** is on disk and the **full scan** returned **one or more** matching account folders.
- **Omit** only if the repo is missing / unreadable (one short **footnote** after **HSSPT**/**HSDEV** sections is enough: *HSAccountSettings not on disk — aliases not verified*).

**Format (make it scannable)**

1. Section title: **`### HSAccountSettings (client matches)`**  
2. **Full environment coverage (mandatory):** The table lists **every** **`(environment_root, folder_name)`** in final **`S`** (after **HS account bundle selection** when **|B| > 1**). **Wrong and unacceptable:** omitting overlays for a **selected** bundle **`f`** that exist on disk (e.g. **`production_de/capita_preprod`** for **`capita_preprod`**), or showing **only** **`all_environments`** when other roots exist for bundles in **`S`**. **Never** drop tier-specific rows for folders the user included.  
3. If **two or more distinct bundle folder names** remain in **`S`** OR **any row lists multiple aliases** OR **`S`** spans **more than one** distinct **`company_name`**, add **one bold callout line** under the title (e.g. multiple bundles / legal names are included **as selected** and OR’d in JQL).  
4. **Table** — columns: **Environment root** | **Account id** | **Cell id** | **`company_name`** | **Live** | **Aliases & notes**  
   - **Account id:** **One** value per row—**no** `folder / _id` pairing when both would repeat the same string. Prefer **`_id`** from **`config.yml`** (or **`account.yml`**) at **`account_settings/<environment_root>/<folder_name>/`** when it is **non-empty**; if **`_id`** is **missing** or empty in **that** path’s YAML, show the **folder name** (the top-level account directory name under that environment root) **only**. **Do not** show **`jamaica / jamaica`**-style duplicates; if folder name equals **`_id`**, show it **once**. When **`_id`** differs from folder name (rare), show **`_id`** only (the canonical account id for that row).  
   - **Cell id:** **`all_environments`** — always **—** (this environment root is never cell-specific; do **not** infer or copy a cell id into these rows). **All other** environment roots (`preprod`, `production`, `production_de`, `impl`, `suv`, and any other non-`all_environments` tier in the clone) — **always** show a cell: use **`cell_id`** from **that folder’s** overlay YAML when explicitly set (strip decorative quoting, e.g. `'0004'` → **`0004`**). When **`cell_id`** is **absent** or empty in **that** path’s YAML, show **`0000*`** (literal trailing asterisk: **not** explicitly set in YAML; present as inferred default cell **0000**).  
   - **Live:** From **`is_live_client`** in **that** row’s **`config.yml`** (or **`account.yml`** if only that file defines it). YAML boolean/string truthiness: **`true`** → **`Yes`**; **`false`** → **`No`**. When **`is_live_client`** is **missing** in a tier overlay, copy the value from **`all_environments/<folder_name>/config.yml`** when present there (same pattern as **`company_name`** inheritance); if still absent, show **—**.  
   - **Aliases & notes:** `company_aliases` (comma-separated), or **—** if none; optional short note (e.g. *preprod sibling*, *production DE only*); include **`wd_tenants`** slugs here when useful (folder may still differ from tenant slug).  
5. Sort rows by **environment root** (e.g. `all_environments` first, then alphabetical among the rest), then **Account id** (then folder name only for tie-break if two rows share the same id across roots—unusual).

This block is **not** a substitute for the four-line header; it **supplements** it. It **does not** violate the “no post-header paragraph about view mode / implied filters” rule — it is **structured client identity**, not JQL methodology.

If the repo is **not** on disk or is unreadable, you cannot produce **`### HSAccountSettings (client matches)`**; still apply **Client not found — early stop** below when its conditions hold—otherwise continue with **`Account ID alias: Unknown`** and user literals in JQL as today.

---

### Flagged tickets (optional block)

**Placement:** Immediately **after** **`### HSAccountSettings (client matches)`** when that block is present; when **HSAccountSettings** is **omitted**, immediately **after** the **one blank line** following the **four-line header**. **Always before** the first **HSDLV** **`###`** section (**Recently closed**, **Closed**, **Open**, **In progress**, **Epics**).

**When to include**

- **Include** if and **only if** **F ≥ 1**, where **F** is the count of **distinct issue keys** (after merge across **HSDLV** core branches, any **Flagged / impediment supplement** merge, and **HSSPT** / **HSDEV** results for this run) that satisfy **Flagged detection** below **and** are **not** **`potential_only`** (**Surface split** below — **`potential_only`** issues **never** appear in **`### Flagged tickets (F)`** or any other “current” section; they belong only in **`### Potential Matches`**).
- **Omit** the entire block when **F = 0** — **no** heading, **no** empty table, **no** “none flagged” line.

**Flagged detection** (use **already-fetched** issues only — **no** **`jira_search`** whose **sole** purpose is this block; the **Flagged / impediment supplement** in **`references/phase-jira-aggregation.md`** (**mandatory** when its **When to run** conditions hold) includes **client-flagged** issues — **including Sub-tasks** — that tier-scoped branches dropped)

An issue counts toward **F** if **any** of the following holds (evaluate on the **normalized** issue object / **`fields`** the MCP returns):

1. **Standard board flag:** **`flagged`** is boolean **true**, or equivalent boolean from the MCP.
2. **Named Flagged field:** A field named **`Flagged`** (or equivalent) is an object/option whose **`name`**, **`value`**, or display string is **`Impediment`**, **`Yes`**, or boolean **true** (case-insensitive where strings apply).
3. **Impediment / flag on documented custom fields:** For each row in **`references/jira-jql-patterns.md`** — **Flagged / Impediment (field list)**, if that field id is present on the issue payload: the field’s value is **flagged** when it is an **array** containing **`Impediment`** or **`Flagged`** (case-insensitive), a **string** that equals or **contains** **`Impediment`**, or an **object** whose **`value`** / **`name`** / **`displayName`** (or equivalent) contains **`Impediment`** (case-insensitive). **Empty** / **null** → not flagged.
4. **Labels (optional):** **`labels`** includes **`impediment`** or **`flagged`** (case-insensitive) — use only when the label is clearly the team’s impediment marker (avoid unrelated “flagged” product text if noisy on your instance).
5. **Discovery when table empty:** If **`jira_search_fields`** (does **not** count toward **`jira_search`** budget) shows a **single** obvious “Flagged” / “Impediment” custom field not yet in **`jira-jql-patterns.md`**, apply the **same** value rules as item **3** for this run only — then add the id to **`jira-jql-patterns.md`** when the team confirms. **Do not** invent unrelated **`cf[#####]`** from keywords alone without a **`jira_search_fields`** hit that names the field.

**If no issue** matches **1–5** on the merged fetch, **F = 0** — omit this block for that run.

**User-facing wording:** The section title stays **`### Flagged tickets (F)`** — “flagged” includes **standard flag** and **Impediment**-style signals above.

**Content**

- **Heading:** **`### Flagged tickets (F)`** — **F** is the **full** count of flagged issues (**deduped by key**).
- **Table:** Same **seven columns** and cell rules as **Section content format (concise)** (**Key** through **Updated**; **Assignee** / **Reporter** / **`NONE`** / links). Sort by **`updated`** **descending** (same as other sections).
- **Duplication:** Issues in this block **also** appear in their normal **HSDLV** / **HSSPT** / **HSDEV** section — this block is a **highlight**, not a move (**`potential_only`** issues are **excluded** from both this block and the normal sections — they appear **only** under **`### Potential Matches`**). **Sub-task** and other **non-Epic** issue types follow the same rule once merged (**`issuetype = Epic`** issues use only the **Epics** section per **Epic gate**).

**Printed JQL:** When **Printed JQL** is emitted, include the **Flagged / impediment supplement** JQL (if run) in the **HSDLV** fenced blocks alongside the four core branches.

---

### Potential Matches (optional block)

**Purpose:** Jira sometimes returns issues that **match the client JQL** (e.g. **`text ~`**, labels, custom fields, indexed comments) but whose **`summary`** and **`description`** do **not** contain any **client surface token** (**`references/phase-jira-aggregation.md`** — **Primary surface vs potential-only**). The same section also holds issues whose **only** narrative mentions of the client are **negative references** (e.g. *unable to replicate on: … Cancun_orc*—tenant named as non-affected or not reproducing the defect; see **`negative_client_reference_surface`** in that file). Those issues are **easy false positives** in the main report. They are listed **once** at the end for human triage instead of mixing them into implementation/support/dev sections.

**Placement:** Immediately **after** **`### Related dev tickets (HSDEV)`** (or **`No related dev tickets found.`**), and **before** optional **footnotes** and **Printed JQL**.

**When to include**

- **Include** if and **only if** **P ≥ 1**, where **P** is the number of **distinct issue keys** that are **`potential_only`** across **all** merged payloads this run (**HSDLV** core **+** supplement **+** **HSSPT** **+** **HSDEV**).
- **Omit** the entire block when **P = 0** — **no** heading, **no** empty table.

**Routing rules (mandatory)**

1. **Never** place a **`potential_only`** issue in **`### Recently closed`**, **`### Closed`**, **`### Open`**, **`### In progress`**, **`### Epics`**, **`### Support tickets (HSSPT)`**, **`### Related dev tickets (HSDEV)`**, or **`### Flagged tickets (F)`**.
2. **Every** **`potential_only`** issue appears **only** in **`### Potential Matches (P)`** (deduped by **key**).
3. Section **headings counts** (**M**, **N**, **Open**, **In progress**, **Epics**, **K** for aux) and **table rows** for the “current” sections count **only** issues that are **not** **`potential_only`** (after any **`explicit work-type`** row filter for aux tables).

**Content**

- **Heading:** **`### Potential Matches (P)`** — **P** is the **full** count of **`potential_only`** issues (**deduped by key** across projects).
- **Single flat table** — **eight columns:** **Project** | **Key** | **Type** | **Summary** | **Status** | **Assignee** | **Reporter** | **Updated**  
  - **Project:** **`HSDLV`**, **`HSSPT`**, or **`HSDEV`** (from issue **key** prefix / project metadata).  
  - **Type:** Issue type name (**Epic**, **Task**, **Sub-task**, **Story**, etc.) — **all** types allowed here.  
  - **Status:** Current workflow **status** name.  
  - **Assignee** / **Reporter** / **Key** / **Updated:** Same cell rules as **Section content format (concise)** (**`NONE`** for default PS-dev service assignee).  
- **Sort:** **`updated`** **descending** (most recent first).
- **No** split into Closed/Open/In progress/Epics inside this section — it is **one** list.

---

### HS-only report (Jira MCP skipped)

**When:** The user chose **`yes`** on **Step 0.1** (**`references/phase-account-environment-selection.md`**) — **no** Jira searches run for this run.

**Structure:** (1) **Report header** — four lines per **Report header** above; **Client (full name)** and **Account ID alias** from **`HSAccountSettings`** / final **`S`** when known (**`Unknown`** if not). **Implementers** and **Latest Assigned** are **always** **`Unknown`** (no issue link on line 4). (2) Blank line. (3) **`### HSAccountSettings (client matches)`** when the repo is on disk and the scan yielded matches — same table rules as **HSAccountSettings matches (presentation)**. (4) **One** optional short footnote immediately after the HS table (or after the header blank line if HS is omitted): *Jira MCP not used — ticket sections omitted.*

**Omit entirely:** **`### Flagged tickets`**, all **HSDLV** sections, **`### Support tickets (HSSPT)`**, **`### Related dev tickets (HSDEV)`**, **`### Potential Matches`**, **Printed JQL** (there are no executed searches to show). **Do not** invent ticket rows.

---


## Step 4 — Present results

**Do not** open the answer with meta setup (e.g. “Read-only Jira search only…”, “Preprod slice uses…”, “Assignee/Reporter: svc… → NONE”, “Epics only in the final section”, **or** a paragraph after the header about implementation-track vs **all** or which HSDLV issues the tables cover). Start **immediately** with the **four-line header** per **Report header** (start of this file). When **HSDLV Open** has **O ≥ 1**, **never** replace the **Open** table with prose-only summaries (e.g. *full table omitted for length*, *same grid as prior run*, *key range only*)—always render the **seven-column** table per **Open section row cap** below.

**Structure (full Jira report):** (1) **Report header** block (four **plain** lines — not a fenced code block) — already specified above. (2) Blank line. (3) **`### HSAccountSettings (client matches)`** — when the repo is on disk and the full scan found matches (see **HSAccountSettings matches (presentation)**); otherwise skip. (4) **`### Flagged tickets (F)`** — **only** when **F ≥ 1** (see **Flagged tickets (optional block)** above); otherwise skip entirely. (5) **HSDLV** ticket sections — concise (**Surface split** below — **`potential_only`** issues **omitted**). (6) **`### Support tickets (HSSPT)`** — see below. (7) **`### Related dev tickets (HSDEV)`** — see below. (8) **`### Potential Matches (P)`** — **only** when **P ≥ 1** (see **Potential Matches (optional block)** below); otherwise skip entirely. (9) Optional brief footnotes (see below). (10) **Printed JQL** — **only** if the user explicitly asked for JQL (see **Printed JQL (optional output)**).

**Structure (HS-only — Jira MCP skipped):** use **HS-only report (Jira MCP skipped)** above instead of steps (4)–(9).

### Printed JQL (optional output)

**Default:** **Do not** append fenced **` ```jql `** blocks or labeled **HSDLV** / **HSSPT** / **HSDEV** query text to the answer. The agent still builds and runs JQL via **`jira_search`**; it is **internal** unless the user wants it copied out.

**Include labeled JQL when:** The user **explicitly** asks—in the same message as the report request or in a follow-up—for JQL, queries, “show the search”, reproducible Jira search text, pasteable JQL, or the like.

**When included:** Append **after** optional footnotes (or after **HSDEV** / **No related dev tickets found.** if there are no footnotes): fenced blocks for **every** distinct **`jira_search` JQL** executed: for **HSDLV**, use one block **per branch** (label e.g. **`# HSDLV — Done (≤5)`**, **`# HSDLV — Epics`**, **`# HSDLV — In progress`**, **`# HSDLV — Open`**) or a single **`# HSDLV`** section with clearly separated sub-queries—each block must contain the **exact** JQL string. Then **`# HSSPT`** and **`# HSDEV`** with their **exact** JQL (including **`ORDER BY updated DESC`** and the **`limit`** intent). Include **`<work_type_predicate>`** when **`explicit work-type`** applied. **Do not** put JQL before the four-line header.

**Caps and copy:** When **Printed JQL** is **omitted**, cap lines and footnotes must **not** say “the JQL below” or “use the JQL below.” Use these **exact** lines when caps apply: **`Showing 3 most recently updated; ask for JQL if you need reproducible queries for the full set.`** (**M > 3** for **Recently closed**), **`Showing 5 most recently updated; ask for JQL if you need reproducible queries for the full set.`** (**N > 5** for **HSDLV Closed**, **HSSPT**, or **HSDEV** — same line in each case), **`Showing 10 most recently updated; say if you want the remaining Open tickets listed in full.`** (**O > 10** for **HSDLV Open** — **Open section row cap** below). When **Printed JQL** **is** included and fenced blocks **immediately** follow in the same answer, use instead **`Showing 3 most recently updated; use the JQL below for the full set.`** / **`Showing 5 most recently updated; use the JQL below for the full set.`** / **`Showing 10 most recently updated; use the JQL below for the full Open set.`** (**O > 10** for **HSDLV Open**).

**HSDLV — five sections** in this exact order (prefer **skip empty** sections):

1. **Recently closed (up to last week)** (non-epics only)  
2. **Closed** (non-epics only)  
3. **Open** (non-epics only)  
4. **In progress** (non-epics only)  
5. **Epics** — **only** issues whose **`issuetype`** is **Epic** (verify exact name in the project; case-insensitive match on `Epic`). **Never** place an Epic in sections 1–4.

### Surface split (mandatory before bucketing)

Before **HSDLV** section counts, **HSSPT**/**HSDEV** **K** counts, **`### Flagged tickets (F)`**, or **`### Potential Matches (P)`**:

1. **Merge** all issue payloads from this run: **HSDLV** core branches **+** **Flagged / impediment supplement** (**`references/phase-jira-aggregation.md`**), **HSSPT** single search, **HSDEV** single search. **Dedupe** by **key** where the same key could theoretically appear twice.
2. For **each** issue, compute **`potential_only`** using **`client_surface_tokens`**, **`primary_surface_match`**, and **`negative_client_reference_surface`** exactly as in **`references/phase-jira-aggregation.md`** — **Primary surface vs potential-only**.
3. **HSDLV classification input:** Use **only** issues whose **`key`** is in the **HSDLV** merged set **and** **`potential_only` is false**. Apply **Epic gate** and status rules below to **that** subset **only**.
4. **HSSPT / HSDEV tables:** Include **only** rows that are **not** **`potential_only`**. **`K`** is the count of **primary-surface** issues returned for that project (may be **0** even when the raw search returned rows — those rows then appear **only** under **`### Potential Matches`**).
5. **`### Flagged tickets (F)`:** Evaluate **Flagged detection** **only** on issues that are **not** **`potential_only`** (same merged sources as today, minus **`potential_only`** keys).
6. **`### Potential Matches (P)`:** Collect **every** **`potential_only`** issue (**all projects**, **all** statuses, **all** issue types), **dedupe by key**, sort **`updated`** descending.

### Classify each issue into exactly one section

**Step A — Epic gate (HSDLV only):** If **`issue_type.name`** (or equivalent) is **`Epic`**, assign **only** to **Epics** (section 5). **Stop** — do not apply status rules below.

**Step B — Non-epics (HSDLV only):** For all other issue types, use Jira’s **`statusCategory`** when present. **Evaluate the classification rules top-to-bottom** (same order as the **Recently closed** row, then **Closed**, in the table below) so **Recently closed** is decided before **Closed**: any issue that satisfies **Recently closed** must be placed **only** there and **must not** appear in **Closed** (or Open / In progress).

| Section | Rule |
|---------|------|
| **Recently closed (up to last week)** | Category **`done`** (or issue has a **resolution**) **and** **`resolutiondate`** is within the **last 7 calendar days** (rolling window from “now”; state timezone if relevant). |
| **Closed** | Category **`done`** / resolved **and** the issue is **not** in **Recently closed** (per the row above) **and** (**`resolutiondate`** is **older than 7 days** **or** there is **no** `resolutiondate`—count as **Closed**, not “recently closed”, and note the ambiguity when `resolutiondate` is missing). |
| **In progress** | **`statusCategory.key`** is **`indeterminate`** **or** the MCP exposes **`status.category`** / **`statusCategory`** as a string equivalent to **In progress** (case-insensitive, e.g. **`In Progress`**) while the issue is **not** Done / resolved. **Not** Done. |
| **Open** | **`statusCategory.key`** is **`new`** **or** the exposed **category** string maps to **To do** / **Open** (case-insensitive) **and** the issue is **not** **In progress** per the row above. **Not** Done. |

If the API exposes only a flat **status** string, map using the project’s categories; when still ambiguous, use status name heuristics and **state the assumption** (e.g. “On Hold” treated as Open).

**Open vs In progress:** Apply the **In progress** row **before** the **Open** row so an issue never lands in **Open** when it satisfies **In progress**.

**Mutual exclusion:** Each issue appears in **at most one** HSDLV section. A resolved issue never appears under Open or In progress. **No issue** may appear in both **Closed** and **Recently closed**; if a done issue has **`resolutiondate`** in the last-7-day window, it belongs **only** in **Recently closed**. **Epics** never appear in sections 1–4 (even if resolved or in progress).

**Split-query merge (HSDLV):** Build sections from **all** **HSDLV** core branch results **plus** any **Flagged / impediment supplement** issues **merged** and **deduped by issue key** (**`references/phase-jira-aggregation.md`** **Step 3**), then **drop** **`potential_only`** issues per **Surface split** above. Classify **Recently closed** and **Closed** from **Done**-category non-Epics in that **primary-surface** merged set. The **Done** branch query returns **at most five** issues from Jira (**`ORDER BY updated DESC`**) — **do not** treat heading **M** or **N** as Jira’s global Done backlog size. **`### Closed (N)`** uses **N** = the **full** count of issues in the **Closed** bucket (after classification); the **Closed** **table** obeys **Closed section row cap** below (**`min(N, 5)`** rows unless the user asked for the full closed list). When **Recently closed** or **Closed** has rows, a footnote may note the **Done**-branch fetch cap (five issues) when that branch was the sole Done source, **and** the **Closed** display cap when **N > 5**. **`### Open (O)`** uses **O** = the **full** **Open**-bucket count; the **Open** **table** obeys **Open section row cap** below (**`min(O, 10)`** unless the user asked for the full Open list). **In progress** and **Epics** section tables still list **all** primary-surface issues **fetched** for those buckets (subject to pagination limits); if the **HSDLV** **`jira_search`** budget was exhausted mid-pagination, add one footnote line naming which branch(es) may be incomplete.

### Sort inside each section

Within **each HSDLV** section (including **Epics**), sort issues by **`updated`** (**last change on the issue** in Jira—comments, field edits, transitions) **descending** (most recent activity **first**). Show that timestamp in the table (column name e.g. **Last updated**).

### Recently closed section row cap (HSDLV only)

**Hard rule:** the **Recently closed** section table may show **at most three** issue rows—the **three** issues in that section with the **latest** **`updated`** timestamps after sorting **`updated` descending**. **Do not** render four or more data rows in that table.

| Case | What to output |
|------|----------------|
| **Full list override** | If the user **explicitly** asks for every recently closed issue (e.g. *all recently closed*, *full recently closed list*), show **all** **Recently closed**-section rows and **omit** the “Showing 3…” line. |
| **Default (no override)** | Heading **`### Recently closed (M)`** uses the **full** count **M** of recently closed non-epics (per the classification rule). The table contains **`min(M, 3)`** rows only. If **M > 3**, immediately under the heading add **exactly** the line from **Printed JQL — Caps and copy** for **M > 3** (omit-vs-include **Printed JQL** variants). If **M ≤ 3**, **do not** add a cap line. |
| **Footnote** | When **M > 3**, the optional footnote may mention the **Recently closed** cap; if **Printed JQL** is omitted, invite the user to ask for JQL instead of pointing to non-existent blocks. |

### Closed section row cap (HSDLV only)

**Hard rule:** The **`### Closed (N)`** table may show **at most five** data rows by default.

**Definition of N:** After classifying non-epics (**Classify each issue** above), **N** = the number of issues in the **Closed** bucket (Done / resolved, **not** in **Recently closed**). The heading **`### Closed (N)`** always uses this **full** count **N**, even when the table shows fewer than **N** rows.

**Definition of table rows:** Sort **Closed**-bucket issues by **`updated` descending**. The table contains **`min(N, 5)`** rows (the **five** most recently **updated** closed issues). **Do not** render six or more data rows unless the **full list override** applies.

| Case | What to output |
|------|----------------|
| **Full list override** | If the user **explicitly** asks for every closed issue (*all closed*, *full closed list*, *show every closed ticket*, etc.), render **all N** rows in the **Closed** table and **omit** the “Showing 5…” cap line. This **does not** authorize extra **`jira_search`** beyond **`SKILL.md`** — offer **Printed JQL** (user must ask) or Jira UI for backlog queries beyond what was fetched. |
| **Default (no override)** | Heading **`### Closed (N)`** with **N** = full **Closed**-bucket count. Table = **`min(N, 5)`** rows. If **N > 5**, immediately under the heading add **exactly** the line from **Printed JQL — Caps and copy** for **N > 5** (omit-vs-include **Printed JQL** variants — same wording as **HSSPT** / **HSDEV**). If **N ≤ 5**, **do not** add that cap line. |
| **Footnote** | Optional footnote may mention the **Closed** display cap when **N > 5**, and (when the **Done** branch was the only source of Done-class issues) that the **Jira Done fetch** was at most **five** issues—not the full historical backlog. |

**Default split-query note:** When the **only** Done-class issues in the merge are the **≤ five** from the **Done** branch query, **N ≤ 5** always and the “Showing 5…” cap line **does not** apply; a short footnote may still describe the **Done**-slice scope.

### Open section row cap (HSDLV only)

Let **O** = the number of **Open**-bucket non-epics after **Classify each issue** (primary-surface only).

**Hard rule:** When **O ≥ 1**, **always** emit **`### Open (O)`** and a **seven-column** table (**Section content format**). Sort **Open**-bucket issues by **`updated` descending**. The table contains **`min(O, 10)`** rows (the **ten** most recently **updated**). **Do not** render eleven or more data rows unless the **full list override** applies. **Forbidden:** omitting the **Open** table, or substituting **only** narrative (key ranges, “same as prior run”, “omitted for length”) when **O ≥ 1**.

| Case | What to output |
|------|----------------|
| **Full list override** | If the user **explicitly** asks for every Open issue (e.g. *all open*, *full open list*, *show every Open row*), render **all O** rows in the **Open** table and **omit** the “Showing 10…” cap line. This **does not** authorize extra **`jira_search`** beyond **`SKILL.md`**—if **O** exceeds what was fetched, offer **Printed JQL** (user must ask) or Jira UI. |
| **Default (no override)** | Heading **`### Open (O)`** with **O** = full **Open**-bucket count. Table = **`min(O, 10)`** rows. If **O > 10**, immediately under the heading add **exactly** the line from **Printed JQL — Caps and copy** for **O > 10** (omit-vs-include **Printed JQL** variants). If **O ≤ 10**, **do not** add that cap line. |
| **Footnote** | When **O > 10**, the optional footnote may mention the **Open** display cap and invite a follow-up for the full table. |

**Do not** apply the **Recently closed** row cap to **Closed**, **Open**, **In progress**, **Epics**, **HSSPT**, or **HSDEV**; **do not** apply the **Closed** row cap to **Recently closed**, **Open**, **In progress**, **Epics**, **HSSPT**, or **HSDEV**—unless the user explicitly asks to lift a cap for that section. **Do not** apply the **Open** row cap to **Recently closed**, **Closed**, **In progress**, **Epics**, **HSSPT**, or **HSDEV**. **Do not** apply the **HSSPT/HSDEV auxiliary row cap** (below) to any **HSDLV** section.

### HSSPT and HSDEV section row caps (auxiliary projects)

**Hard rule:** for each auxiliary project, the section table may show **at most five** issue rows—the **five** issues with the **latest** **`updated`** timestamps after sorting **`updated` descending** (after **`explicit work-type`** filtering when applicable). **Do not** render six or more data rows in either auxiliary table.

| Case | What to output |
|------|----------------|
| **Full list override** | If the user **explicitly** asks for every support or related-dev issue (e.g. *all HSSPT*, *all HSDEV*, *full support list*, *full dev tickets*), show **all** rows for that section and **omit** the “Showing 5…” line for that section. |
| **Default (no override)** | Heading **`### Support tickets (HSSPT) (K)`** or **`### Related dev tickets (HSDEV) (K)`** uses the **full** count **K** of issues for that project after filtering. The table contains **`min(K, 5)`** rows only. If **K > 5**, immediately under the heading add **exactly** the line from **Printed JQL — Caps and copy** for the **N > 5** case (same wording as **HSDLV Closed**—omit-vs-include **Printed JQL** variants). If **K ≤ 5**, **do not** add a cap line. |
| **Footnote** | When **K > 5**, the optional footnote may mention the **HSSPT** / **HSDEV** cap; if **Printed JQL** is omitted, invite the user to ask for JQL instead of pointing to non-existent blocks. |

### Support tickets (HSSPT) and Related dev tickets (HSDEV)

After the **HSDLV Epics** section (or after the last non-empty HSDLV section if **Epics** is empty):

1. **`### Support tickets (HSSPT) (K)`** — Data comes from **one** **`jira_search`** (**MCP `limit` = 50**, **`ORDER BY updated DESC`**—wide fetch so **`potential_only`** issues are not dropped before **Surface split**). After **Surface split**, **K** = count of **fetched** **HSSPT** issues that are **not** **`potential_only`**. When Jira exposes a global **`total`**, still use **K** as the **primary-surface** count for the heading (do **not** inflate **K** with **`potential_only`** rows moved to **`### Potential Matches`**). **One** table, **seven columns**, sorted **`updated` descending**; obey **HSSPT and HSDEV section row caps** above (**table `min(K, 5)`** rows among **primary-surface** rows; cap line when **K > 5**). If **K = 0** after the split: output exactly **`No support tickets found.`** and **nothing else** for that section (no explanation).  
2. **`### Related dev tickets (HSDEV) (K)`** — Same rules as HSSPT (including **Surface split** and **MCP `limit` = 50** on the single **`jira_search`**); if **K = 0**: exactly **`No related dev tickets found.`**

Do **not** split HSSPT/HSDEV into Closed/Open/In progress/Epics—**single** flat table per project when non-empty. When **`explicit work-type`** applies, **drop** any **primary-surface** row that does **not** match **`work_type_predicate`** before building the table (Jira **`text`** can be noisy). **`potential_only`** rows never appear in these tables (**`### Potential Matches`** only).

### Section content format (concise)

For **each** non-empty **HSDLV** section (after sorting by **`updated`** descending):

- **Section title** + **count** on the same line, e.g. `### Closed (3)` — for **Recently closed**, the count is the **full** **M**; the table obeys **Recently closed section row cap** (max **3** rows unless the user asked for the full recently closed list). For **Closed**, the count is the **full** **N** (closed non-epics **excluding** **Recently closed**); the table obeys **Closed section row cap** (max **5** rows unless the user asked for the full closed list). For **Open**, the count is the **full** **O**; the table obeys **Open section row cap** (max **10** rows unless the user asked for the full open list).  
- **Compact table** — **seven columns:** **Key** | **Summary** | **Status** | **Assignee** | **Reporter** | **Updated** (omit Type, Priority unless the user asks).  
- **Assignee / Reporter cells:** Use Jira **`assignee.display_name`** and **`reporter.display_name`** (or equivalent). If **missing** / empty, show **`—`**. If the display name is the default PS-dev service assignee **`svc hs-defassignee`** (match **case-insensitive**; also treat **`svc-hs-defassignee`** / the same account under any equivalent display string Jira returns) show **`NONE`** in that column instead of the raw service name.  
- **Jira links (required):** **Key** = markdown link `[KEY](browse-url)`; **Summary** plain text. Prefer API **`url`**; else `{jira_base}/browse/{KEY}`.

**Optional footnotes** (after **`### Potential Matches`** when present, else after **HSSPT**/**HSDEV**; **before** any **Printed JQL**; keep brief): truncation note (include **Recently closed** cap when **M > 3**; include **HSDLV Closed** cap when **N > 5**; include **HSDLV Open** cap when **O > 10**; include **HSSPT** / **HSDEV** cap when **K > 5**; when **HSSPT** or **HSDEV** Jira **`total`** exceeds the aux MCP **`limit` (50)**, one phrase that **`### Potential Matches`** and **K** use the **fetched page** only (**`ORDER BY updated DESC`**); include **HSDLV** **In progress** / **Epics** incomplete pagination when the **8-call HSDLV** budget stopped early); **“Recently closed”** = resolved in last **7** days (within the fetched **Done** slice only); sort = **`updated`**; **Epics** are **HSDLV** only; if **Latest Assigned** used the **`updated`** proxy or a heuristic PS-dev filter, say so in one short phrase; if **`explicit work-type`** applied, one short phrase naming the slice (e.g. *BP / business process only*); when **multiple** Jira tiers were OR’d in **`<environment_predicate>`**, one short phrase listing them (comma-separated, e.g. *Jira slice: preprod, production*); when **P ≥ 1**, **one** short phrase that **`### Potential Matches`** lists issues that matched Jira **outside** **summary** and **description** (e.g. **`text`**, comments, labels, or custom fields) **and/or** mention the client **only** under **`negative_client_reference_surface`** (**`references/phase-jira-aggregation.md`**). Do not repeat the four-line header or duplicate long environment explanations. **Never** add disclaimers that tickets lack explicit production/preprod/staging wording when the run **omits environment in JQL** (**adaptation-focused** or **BP** / **business process** explicit slice—see **Step 2**)—that is expected. **Tier-scoped runs:** you may add **one** footnote that **Data / Req / Application adaptation** issues are included via **`OR (<adaptation_general_predicate>)`** with **`<environment_predicate>`** (**`references/jira-jql-patterns.md`**, **`references/phase-jira-aggregation.md`** **Step 2**)—their summaries may omit tier keywords by design.

**Mutations are out of scope:** This skill **never** updates Jira—see **Absolute rule — Jira is read-only** at the top. There is **no** “unless the user asks” exception.
