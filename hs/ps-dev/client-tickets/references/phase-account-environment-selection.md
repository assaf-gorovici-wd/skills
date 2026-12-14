# Phase: Account and environment selection (client-tickets)

Normative rules for **client resolution**, **`HSAccountSettings`**, **environment tiers**, **client-not-found** gates, and **Step 0** (Jira readiness **then** input collection). The main **`SKILL.md`** runs **`references/phase-account-environment-selection.md`** from **Step 0** onward **before** Jira aggregation (unless the run is **HS-only** after **Step 0.1** **`yes`** — then **skip** **`references/phase-jira-aggregation.md`**). **Adaptation / BP** (omit environment in JQL) is defined in **`references/phase-jira-aggregation.md`** — Step 2.

---

## Global hard rule — structured selection (Cursor `AskQuestion`)

**Non-negotiable for the whole client-tickets flow:** whenever this skill needs the user to pick among **fixed** outcomes (**Step 0.1** Jira MCP readiness when **Unavailable**, **HS account bundle selection**, **HS partial match selection**, **Client not found — Step A** fuzzy confirmation, **Environment tier selection**), the implementation **must** follow all of the below. **No** branch of this skill may substitute an open-ended prompt, a prose-only “which option?” without the structured UI, or an extra “type anything” path for those choices.

**Mechanism:** use the Cursor **`AskQuestion`** tool whenever it is **invokable** in the session. When it is **not** invokable, use **only** the **numbered markdown fallback** defined in the relevant subsection (**identical** option set and order).

1. **Invokable:** present **only** **`AskQuestion`** on that turn — **no** “reply in your own words,” **no** “paste a correction / other id,” **no** plain prose that expects free-form answers instead of the defined **`options`**.
2. **None exit:** every structured prompt **must** include **None — exit without a report** — **`id`:** **`__none__`** (**`label`** as in each subsection) except **Step 0.1** (Jira readiness), which uses **`id`:** **`no`** / **`yes`** with the first **`label`** set to **`None — exit without a report`** (same cancel outcome as **`no`**).
3. **Not invokable:** one numbered list; replies are **only** line numbers and/or the **fixed** keywords that subsection defines — **no** unconstrained text replies.

---

## Step 0

Every client-tickets run **starts** here. **Do not** collect **Step 0.2** inputs, scan **`HSAccountSettings`** for a ticket-report body, or emit ticket output **until** **Step 0.1** has classified Jira as **Available** or the user has answered **Step 0.1** structured selection with **`yes`** (HS-only continuation).

### Step 0.1 — Jira MCP exists and is functional (readiness gate)

**Purpose:** Confirm the **Jira MCP** is both **present** (read-only issue search tools can be invoked in this session) **and** **working** (a live read-only call succeeds — **Step B**). If that is **not** true, **you must** offer the structured choice: **exit** (**None**) **or** continue with **`HSAccountSettings` only** (**yes**) — **Global hard rule**. **Do not** fabricate **HSDLV** / **HSSPT** / **HSDEV** ticket lists when Jira is not **Available**.

**Order:** **Step 0.1** runs **before** **Step 0.2 — Collect inputs** and **before** any **`HSAccountSettings`** scan used for the ticket-report body. **Step 0.1** may use **at most one** **`jira_search`** for live verification (**excluded** from the main **8+1+1** **`jira_search`** budget — main **`SKILL.md`**); **`jira_search_fields`** does **not** count toward that budget either.

**Critical:** The **Step 0.1** **structured selection** (**None** / **Yes** — see **`options`** under **When Unavailable** below) appears **only** when Jira is **Unavailable**. **Never** show it when Jira is **Available** (tools invokable **and** **Step B** succeeded). **Never** ask in free text whether to proceed without Jira when **Available** — go straight to **Step 0.2**.

### Step A — Configured?

**Not configured:** **No** read-only Jira issue-search tool is invokable in this session, **or** the Jira MCP server is **known disabled** / not connected (**`mcp.json`**, Cursor MCP settings, user message). → **Unavailable** (skip **Step B** — nothing to verify).

**Configured:** At least one read-only Jira tool for issue search can be invoked (e.g. **`jira_search`**, **`jira_search_fields`**). → **Step B — Verify works**.

**Uncertain (tool catalog opaque or session capabilities unclear):** **Do not** skip **Step 0.1** on speculation. **Prefer** invoking **`jira_search_fields`** or **`jira_search`** (known tool names) once. **Successful** read-only response → run **Step B** as needed → **Available** → **Step 0.2**. If **every** read-only Jira probe **fails** **or** you **cannot** invoke any Jira issue-search tool at all → **Unavailable** → emit the **same** **Step 0.1** structured selection (**None** / **Yes — HSAccountSettings only**) — **do not** proceed to a full Jira ticket report **without** **Available** or an explicit **`yes`** on this prompt.

### Step B — Verify works (**only** if **Step A** = Configured)

Prove Jira responds to a **read-only** call. **Do not** use these results for the ticket report (ignore for bucketing).

1. **Prefer** **`jira_search_fields`** (or equivalent read-only discovery the MCP exposes) with a neutral keyword (e.g. `project`, `summary`). **Success:** normal response without transport/auth/config failure → **Available** → continue to **Step 0.2** (**no** **Step 0.1** selection prompt). **Auth / permission / HTTP failure** → **Unavailable** (do **not** treat as “try search next” — same backend). **Tool missing / not implemented** → go to step **2** (do **not** count as verification failure by itself).

2. **Else** if **`jira_search`** is invokable **and** step **1** did not already prove **Available**: **at most one** **`jira_search`** with minimal JQL, e.g. **`project = HSDLV ORDER BY updated DESC`**, MCP **`limit` = 1`. **Zero issues** with a **successful** call still counts as **success** → **Available**. **Failure** (error, timeout, invalid token, permission denied) → **Unavailable**.

3. **At most one** excluded **`jira_search`** for verification **per run** (total). If **`jira_search_fields`** in step **1** **succeeds**, **do not** also run a verification **`jira_search`**.

### When **Available** (Step A configured **and** Step B succeeded)

Continue with **Step 0.2 — Collect inputs** below, then the rest of this file, then **`references/phase-jira-aggregation.md`** and full **`references/phase-output-formatting.md`**. **Do not** show the **Step 0.1** selection prompt.

### When **Unavailable** (Jira not **Available**)

Treat as **Unavailable** when **any** holds: **Step A** = not configured; **Step B** failed (auth, timeout, transport, permission, etc.); **or** the **Uncertain** path ended with **no** successful read-only Jira probe so Jira **existence + function** could not be confirmed.

**Only in this branch** may you emit the **Step 0.1** structured selection (or its numbered fallback). **Do not** emit the four-line report header, **`### HSAccountSettings`**, or ticket tables **in this same assistant turn** before the user answers (same pattern as other selection-only turns).

**When the tool is invokable — mandatory in this Unavailable branch only** (per **Global hard rule**)

- **`questions`:** one question (e.g. **`questions[0].id`:** **`client_tickets_jira_mcp_unavailable`**).
- **`prompt`:** State that the **Jira MCP is missing, not invokable, or not working** in this session (not configured, disabled, unreachable, **or** auth / error / timeout on the live check — **or** you could not confirm a successful read-only Jira call), so **Jira ticket lists cannot be produced**. Explain that **Yes** continues with **`HSAccountSettings` only**: account resolution per this file (**from Step 0.2**), then the usual **four-line report header** with **`Implementers: Unknown`** and **`Latest Assigned: Unknown`**, plus **`### HSAccountSettings (client matches)`** when the repo matches — **no** **HSDLV** / **HSSPT** / **HSDEV** sections, **no** **`### Flagged tickets`**, **no** **`jira_search`**, **no** **Printed JQL** from searches.
- **`allow_multiple`:** **`false`**.
- **`options`** — exactly **two**, in this order:
  1. **`id`:** **`no`**, **`label`:** **`None — exit without a report`** (ends the run — same outcome as **`no`** in **After selection returns** below)
  2. **`id`:** **`yes`**, **`label`:** **`Yes — continue with HSAccountSettings only (no Jira tickets)`**

**After selection returns**

- If **`no`** **or** selection is **empty** / unusable → output **exactly** **`Jira MCP unavailable — cancelled.`** then **stop** (**no** four-line header, **no** HS table, **no** **`jira_search`**).
- If **`yes`** → on the **next** continuation for this run, execute **Step 0.2** onward through account resolution, then emit the **HS-only report** per **`references/phase-output-formatting.md`** — **HS-only report (Jira MCP skipped)**. **Do not** run **`references/phase-jira-aggregation.md`**.

**If the tool is not invokable:** one short lead-in, then numbered fallback — **1.** **`None — exit without a report`** **2.** **`Yes — continue with HSAccountSettings only (no Jira tickets)`**. Reply **`1`** / **`2`** / **`cancel`** / **`none`** (treat as line **1**) / **`yes`** (treat as line **2**) — **no** free-form text replies.

**Exception — Step 0.1 (Jira readiness) turn:** **Do not** emit the four-line header, **`### HSAccountSettings`**, or any ticket body in the same turn as this selection prompt.

---

### Step 0.2 — Collect inputs

Ask only for what is missing.

| Input | Required | Notes |
|-------|----------|--------|
| **Client identifier** | Yes | **Legal/display name** (e.g. `Johnson & Johnson`), **codename** (e.g. `jamaica_wd`), or **both**. Codenames are often lowercase with underscores and appear in labels, components, or summary; legal names often appear in account/customer fields. See **Client identifier (full name vs codename)** below. |
| **Account ID** | No | If the user provides **`account_id`**, use it in JQL when fields support it and echo it under **Account ID alias** in the header. If omitted, **infer** from Jira (see resolution order), then **HSAccountSettings (full scan — see below)**, then **`references/jira-jql-patterns.md`**, then ask **once** if still unknown. |
| **Environment** | Yes (one or more tiers), or **cancel** | The user may name **several** Jira tiers in one message (e.g. *preprod and production*, comma-separated). When **Environment** is **missing** **or** unusably vague **and** this run **does** use an environment clause in JQL (**not** adaptation-focused **and** **not** explicit BP / business process), **you must** collect tiers via **Environment tier selection** (see that subsection — **Global hard rule**). **Do not** substitute a free-text “which environment?” as the **only** path. That prompt is **multi-select** from **zero** outcomes to **all** tiers: **`__none__`**, **`__all__`**, and empty selection per that subsection. If the tool is not invokable, use the **same** option set in a **numbered markdown** fallback. **Exception — omit environment in JQL:** for **adaptation**-focused requests **and** for **explicit BP / business process** work-type runs (see **`references/phase-jira-aggregation.md`** — Step 2), **do not** add an **environment** clause—return tickets **across all tiers** without this prompt. Normalize tier tokens as in **`references/phase-jira-aggregation.md`** — Step 2 (e.g. `production`, `preprod`, `dev`, `impl`, `suv`, `production_de`); **preprod** still folds **staging** wording **inside** that tier’s sub-predicate only. |
| **View mode** | No | **Default: `implementation-track`** — **JQL** is **client** (+ **environment** when the run uses it) + **`work_type_predicate`** when applicable; **do not** add **`issuetype`** to JQL unless the user **explicitly** asks to filter by issue type (see **`references/phase-jira-aggregation.md`** — **Mode: `implementation-track`**). Use **`all`** when the user **explicitly** asks for every client ticket (e.g. *all tickets*, *full backlog*); **JQL** is the **same** as default—**do not** add post-header prose about view mode or what rows the tables “include.” |
| **Explicit work / ticket type** | No | **Only when the user clearly asks for one kind of work** (e.g. *BP tickets*, *business process*, *integration tickets*, *export tickets*, *RPA tickets*, *adaptation tickets* as a **narrow** ask). See **Explicit work-type slice** in **`references/phase-jira-aggregation.md`** — Step 2. If they do **not** name a type, do **not** add this filter. |

### Client identifier (full name vs codename)

The user may refer to the same account by **full name** or **codename** (or both). Handle this without asking them to rephrase unless Jira is ambiguous.

1. **Single string from the user:** Build a **client predicate** that matches that string against **every** discovered client-related field that makes sense (OR together). Typical split:
   - **Codename-shaped** input (e.g. `jamaica_wd`, `acme_prod`): prioritize **labels**, **components**, **summary**, and any **short code / account key** fields.
   - **Human-readable** input (e.g. `Johnson & Johnson`): prioritize **account / customer / client name** fields and text that holds legal names; still include **labels** if the codename might appear there and you have a second token from **`references/jira-jql-patterns.md`** (alias row) or the user.
   - **HSAccountSettings match:** Resolve the account with **Exact HS match** first; if none, run **HS partial match selection** when partial candidates exist (substring **only** for that prompt—**never** auto-use). After **same-customer expansion**, **folder-name closure**, and **HS account bundle selection** when **`|B| > 1`** (see below), build the **client predicate** from the **final** narrowed set **`S`**: OR **both** (a) **every distinct account-id token** from **`S`** (folder name, **`_id`**, slug-like variants, **`wd_tenants`** slugs from those YAMLs) **and** (b) **every distinct `company_name`** and non-redundant **`company_aliases`** appearing on rows in **`S`** (escape for JQL). **Do not** use only account ids **or** only legal/company name when **both** are present for the **selected** bundles. Before selection, discovery may find many bundles; **after** selection, JQL and tables use **only** the user-chosen subset (or **all** if they pick **`all`**).
2. **User supplies both name and codename:** Use one **OR** group, e.g. `(predicate(fullName) OR predicate(codename))`, so tickets tagged with only one form still match.
3. **JQL escaping:** Escape characters that break JQL inside strings (e.g. `"` → `\"`, and handle `&` inside quoted phrases per Jira rules). Prefer field-scoped clauses over bare `text` when possible to reduce noise.
4. **Zero hits with one form:** Check **`references/jira-jql-patterns.md`** for a maintained **alias** (codename ↔ display name ↔ **account_id**) table; ask the user for the alternate identifier if needed. Any **additional** **`jira_search`** counts toward the **`jira_search` budget** in **`SKILL.md`**—prefer widening **client** tokens **within** the same **HSDLV** branch (still subject to the **8**-call **HSDLV** cap) or use **`jira_search_fields`** (does not count) before burning slots.


---


**Exception — Step 0.1 (Jira readiness) turn:** Covered in **Step 0.1** above — **no** four-line header or HS table in that turn.

**Exception — HS bundle selection turn:** When **HS account bundle selection** applies (**|B| > 1**, see below), **do not** emit the four-line header or ticket body in that turn. **Present** the menu per **Client selection menu** (**Global hard rule**). After the user completes selection / fallback with **one or more** bundle **`id`**s (and **`__none__`** is **not** selected), the **next** output **must** begin with the four-line header, then the **full** report for the **selected** bundles. After **`__none__`**, **empty** selection, or **cancel** in the fallback, the **next** output is **only** **`HS bundle selection — cancelled.`**—**no** report and **no** **`jira_search`**.

**Exception — HS partial match selection turn:** When **HS partial match selection** applies (user input is **not** an **exact HS match** but **at least one** partial candidate exists—see **Exact HS match** and **HS partial match selection** below), **do not** emit the four-line header, **`### HSAccountSettings`**, ticket tables, or JQL. **Present** the menu per **Client selection menu** (**Global hard rule**). After the user completes selection with **one or more** bundle **`id`**s (and **`__none__`** is **not** selected), the **next** output **must** begin with the four-line header, then the **full** report for the **confirmed** identifier(s). After **`__none__`**, **empty** selection, or **cancel**, the **next** output is **only** **`HS bundle selection — cancelled.`**.

**Exception — near-miss / fuzzy client confirmation turn:** When **Client not found — early stop**, **Step A** (Levenshtein near-miss list) yields **at least one** candidate, **do not** emit the four-line report header in that turn. **Present** the confirmation menu per **Client selection menu** (**Global hard rule**; **Step A** shape). After the user completes selection with **one or more** near-miss **`id`**s (and **`__none__`** is **not** selected), the **next** output **must** begin with the four-line header, then the **full** report for the **confirmed** bundle set. After **`__none__`**, **empty** selection, or **cancel** in the fallback, the **next** output is **only** **`Client selection — cancelled.`**—**no** report and **no** **`jira_search`**.

**Exception — environment tier selection turn:** When the **client** (and any HS bundle / partial / fuzzy gates) is **already resolved** for this run **but** **Environment** is still **missing** or **unusably vague** **and** the run **will** use **`<environment_predicate>`** in JQL (**neither** adaptation-focused **nor** explicit BP / business process), **do not** emit the four-line header, **`### HSAccountSettings`**, ticket tables, or JQL in that turn. **Present** **Environment tier selection** per **Global hard rule**; otherwise output **only** that subsection’s fallback prompt. After the user selects **one or more real tiers** or **`__all__`** (structured selection / numbered fallback mapping **only**), the **next** output **must** begin with the four-line header, then the **full** report. After **`__none__`**, **empty** selection, or **cancel** in the fallback, the **next** output is **only** the short **Environment selection — cancelled** line (see **Environment tier selection**)—**no** report and **no** **`jira_search`**.

---


**Resolution order for full name + Account ID alias** (stop when set, or **`Unknown`**):

1. User supplied values.  
2. **`references/jira-jql-patterns.md`** alias row.  
3. **Consensus from Jira search hits** (custom fields on tickets).  
4. **`jira_search_fields`** + **`jira_get_issue`** (`*all` if needed).  
5. **HSAccountSettings** — **full-tree scan** (see below): **Exact HS match** → **`S_exact_initial`**; if empty, **HS partial match selection** when **`|B_partial| ≥ 1`**; else **same-customer expansion** and **folder-name closure** only when **`S_exact_initial` is non-empty** → **`S_full`**; **HS account bundle selection** when **|B| > 1** → final **`S`** for **Account ID alias**, **`### HSAccountSettings`**, and JQL.  
6. Still missing: **`Unknown`** for that slot only.

---


### Client selection menu

**HS account bundle selection**, **HS partial match selection**, and **Client not found — early stop, Step A** (fuzzy near-miss confirmation): follow **Global hard rule** (payload shape here; **no** free-text paths on that turn). If the tool is **not** invokable, emit **one** **numbered markdown list** fallback with the **same** candidates, **same** sort order, **same** **`account_id - client name`** text (Step A uses **Step A — option order** under **Client not found — early stop** below).

**Payload**

- **`questions`:** a **single** question (e.g. **`questions[0].id`** = **`hs_client_selection`**). **`prompt`**: one short line with the same intent as that subsection’s lead-in (several bundles / partial matches / close identifiers). Optional **`title`** (e.g. *Select client account*). **Do not** prepend the four-line report header.
- **`options`:** shape depends on which flow applies:
  - **HS account bundle selection** and **HS partial match selection:** use **HS bundle / partial — option order** below. Each bundle row: **`label`**: **`account_id - client name`**; **`id`**: **`folder_name`** **`f`**. **`allow_multiple`:** **`true`** — user may select **several** bundles; **including every listed row** is equivalent to the old **`__all__`** behavior (**`B_sel = B`** or **`B_sel = B_partial`**). **There is no** **`__all__`** option (select all rows explicitly if needed).
  - **Client not found — Step A** (fuzzy): use **Step A — option order** in **Client not found — early stop** below. Each near-miss row: **`label`**: **`account_id - client name`**; **`id`**: **canonical `account_id`** (left token from **Resolve `account_id`**). **`allow_multiple`:** **`true`** (user may pick **several** near-miss clients for **one** report, or **None**).

**HS bundle / partial — option order (fixed)**

1. **`id`**: **`__none__`**, **`label`**: **`None — exit without a report`** (ends the run: output **`HS bundle selection — cancelled.`** for bundle/partial flows, or **`Client selection — cancelled.`** for Step A fuzzy, then **stop** — **no** four-line header, **no** **`jira_search`**, **no** ticket tables).
2. **Bundle rows** — one entry per distinct **`folder_name`** in **`B`** (bundle) or **`B_partial`** (partial), **alphabetical** by left-hand **`account_id`**. Each **`label`**: **`account_id - client name`**; **`id`**: **`folder_name`** **`f`**.

**After selection returns**

- **Bundle / partial:** If **`__none__`** is among the selected **`id`**s **or** the selection is **empty** → **`HS bundle selection — cancelled.`** then **stop** (**`__none__`** wins even if other bundle **`id`**s were also selected). Else **`B_sel`** = selected **`folder_name`** **`id`**s **minus** **`__none__`**; **dedupe**. If **`B_sel`** is **empty**, treat as cancel → same **cancelled** line. If **`B_sel`** contains **every** **`f`** in **`B`** (or **`B_partial`**), set **`B_sel = B`** (or **`B_sel = B_partial`**). Then apply those subsections’ **Set `S` …** rules with this **`B_sel`**.
- **Step A (fuzzy):** Apply **After Step A selection returns (precedence)** in **Client not found — early stop** below.

**Do not** repeat the full numbered markdown list in the same turn when structured selection succeeded. If the tool fails or returns nothing usable, fall back to one numbered list message for that turn.

**Caps**

Respect the same **15** candidate cap as the prose subsections. If **`|B|`** or **`|B_partial|`** exceeds **15**, the structured list includes **only** the first **15** rows (alphabetical by **`account_id`** as usual). State in **`prompt`** that the list is **truncated** and more bundles exist—**do not** invite pasting an off-list **`account_id`** or any free-text “other” path; the user must either pick from the listed **`id`**s or **send a new client-tickets request** with a string that **exact-matches** HS (or narrows partials to ≤**15**).

### Environment tier selection

When **Step 0.2** requires **Environment** and the run uses **`<environment_predicate>`** (see **`references/phase-jira-aggregation.md`** — Step 2), follow **Global hard rule** (**do not** collect environment via plain prose or free text as the **only** path). The user may choose **None**, **some** tiers, **all** listed tiers, or **several** tiers at once. If the tool is not invokable, use a **numbered markdown list** with the **same** options in the **same order** as below, then reply instructions: **one** line with numbers and/or **`cancel`** / **`all`** keywords as defined in **Fallback mapping** only (**no** open-ended tier names typed in prose as the only path).

**Option order (fixed)** — Build **`options`** in this order (meta rows are **not** Jira tier slugs):

1. **`id`**: **`__none__`**, **`label`**: **`None — exit without a report`** (ends the skill run with **no** tickets and **no** **`jira_search`**).
2. **Tier rows** — one entry per tier the team commonly uses: at minimum **`dev`**, **`impl`**, **`preprod`**, **`production`**, **`production_de`** (when relevant), **`suv`**, **plus** any other tier labels from **`references/jira-jql-patterns.md`** or recent PS-dev usage. Sort **only these** tier rows **alphabetically** by **`id`**.
3. **`id`**: **`__all__`**, **`label`**: **`All listed environment tiers`** (OR **every** tier from step 2 into **`<environment_predicate>`**).

For each **tier** row: **`label`** = human-readable tier name; for **`preprod`**, append **`(includes staging wording in JQL)`**. **`id`** = stable slug (e.g. **`preprod`**, **`production`**).

**Payload**

- **`questions`:** a **single** question (e.g. **`questions[0].id`** = **`jira_environment_tiers`**). **`prompt`**: one short line that states they may pick **several** tiers, **all**, or **cancel** (e.g. *Pick environment tier(s) for this client, all listed tiers, or cancel.*). Optional **`title`** (e.g. *Environment tiers*). **Do not** prepend the four-line report header.
- **`allow_multiple`:** **`true`** — selecting **only** **`__none__`** is valid (ends run). Selecting **`__all__`** together with individual tiers is allowed but **`__all__`** wins (see below).

**After selection returns** (precedence)

1. If **`__none__`** is among the selected **`id`** values **or** the selection is **empty** → **End run** (same outcome): output **exactly one** markdown line — **`Environment selection — cancelled.`** — then **stop**. **No** four-line header, **no** HS table, **no** **`jira_search`**, **no** **Printed JQL**. **Do not** re-prompt unless the tool returned nothing usable (then fall back to one numbered list **once**; if still unresolved, same **cancelled** line).
2. Else if **`__all__`** is among the selected **`id`** values → **Tier set** = **every** tier slug from step 2 above (ignore individual tier ids for JQL size; still **dedupe**). **One** report with **`<environment_predicate>`** = **`(P₁ OR … OR Pₙ)`** over **all** those tiers.
3. Else → **Tier set** = selected tier **`id`**s **minus** **`__none__`** / **`__all__`**; **dedupe**; **drop** unknown ids. If **no** tier ids remain, treat as **empty** selection → step **1**.

**Do not** repeat the full numbered markdown list in the same turn when structured selection succeeded.

**Fallback mapping** (numbered list, same order: **1** = None, **2…k+1** = tiers A–Z, **k+2** = All listed environment tiers)

- User replies **`cancel`**, **`none`**, **`0`**, or **only** line **1** → step **1** above.
- User includes **`all`** or **only** the **All listed** line number → step **2** above.
- Otherwise map numbers to tier **`id`**s → step **3**.

---


### HSAccountSettings — full repository scan

Use whenever you need **`account_id`**, **`company_name`**, or **aliases** — even if Jira already returned a candidate. **Do not** look only under a single environment folder.

#### HS scan index cache (between runs)

**Goal:** **Cache** the **HSAccountSettings** scan **between successive client-tickets runs** (successive resolutions that use HS in the **same** agent / chat context and the **same** resolved repo root). **Do not** re-walk the whole tree and **do not** bulk re-read every **`config.yml`** when **nothing** under **`account_settings/`** changed.

1. **Scope — “runs”:** Each time this skill resolves a client from **HSAccountSettings** counts as using the cache. Applies while **context persists** (same conversation / session, same **`HIREDSCORE_SETTINGS_PATH`** or **`~/HSAccountSettings`**). A **new** chat with **no** retained index **cold-starts** with a **full** scan (or a user-supplied snapshot—out of scope here).  
2. **Index contents (minimum):** environment roots; every **`(environment_root, folder_name)`** tuple; per tuple, file paths and parsed fields needed for **Exact HS match**, **HS partial match**, **same-customer expansion**, and **folder-name closure** (at least the **Files to read** row below). Store **`HEAD`** commit (if git) and/or **per-file mtimes** at build time for comparisons.  
3. **Reuse:** If the index is **valid** (not invalidated), **serve** exact / partial / expansion / closure from the index only — **no** full-tree YAML re-read.  
4. **Invalidate** when **any** holds:  
   - **Git (preferred):** repo has **`.git`** — **`git status --porcelain`** or **`git diff --name-only <indexed_commit>..HEAD -- account_settings`** shows any path under **`account_settings/`**; or **`HEAD`** changed (pull, checkout, merge).  
   - **No git or git insufficient:** compare **mtime** (or platform equivalent) of **indexed** **`config.yml`** / **`account.yml`** (and other YAML you cached) to recorded values; **or** detect **new** / **removed** account directories (lightweight **one-level list** per environment root **only**, diff names against the index — if the set of folder names under any **`R`** changed, invalidate at least that subtree).  
   - **Root path** to the HS clone changed.  
   - **User** requests a **fresh** scan or states HS was updated.  
5. **Re-scan baseline — changed files only:** After invalidation, **do not** default to a blind full re-read of every bundle. **Re-read YAML only** for paths **git** or **mtime** flagged as modified/added, and for **new** **`(R, folder)`** pairs from directory diffs. **Remove** or mark stale index entries for paths **git** reports deleted/renamed or that **disappeared** from disk. If the change set is **unclear** (e.g. merge conflict state, partial clone), **full re-scan** is allowed as fallback.  
6. **Correctness:** after an incremental update, **same-customer expansion** and **folder-name closure** must see a **consistent** view (re-run those passes over the **updated** index if folder names or **`company_name`** values changed).

| Item | Detail |
|------|--------|
| **Repo** | **`HiredScore/HSAccountSettings`** — clone if absent. |
| **Root path** | Environment variable **`HIREDSCORE_SETTINGS_PATH`**, else **`~/HSAccountSettings`**. |
| **Scan scope** | Under **`account_settings/`**, treat **each immediate subdirectory** whose name is **not** a dot-dir as an **environment root** (e.g. **`all_environments`**, **`production`**, **`preprod`**, **`production_de`**, **`suv`**, **`impl`** — whatever exists in the clone). Under **each** such root, list **one level** of account directories (each folder is a candidate **`account_id`** / settings bundle). |
| **Files to read** | Prefer **`config.yml`**; also **`account.yml`** or other YAML the folder uses. Extract at minimum **`_id`**, **`company_name`**, **`company_aliases`** (list or string), **`is_live_client`** when present, and **`cell_id`** if present; also useful: **`route`**, **`display_name`**, or other keys that name the customer. |
| **Exact HS match (`S_exact_initial`)** | **Auto-include** a folder **`(environment_root, folder_name)`** only on **normalized** (trim, case-insensitive) **equality** between the user’s client string **`u`** and **at least one** of: top-level **directory name** (folder), **`_id`**, **`company_name`**, **`route`**, **`display_name`** (and the same-class naming keys you already read from YAML), any **`company_aliases`** entry, or any **`favorite_companies`** entry. **Forbidden for auto-match:** treating **`u`** as a **substring** of a longer field, treating a field as a substring of **`u`** when they are not equal, prefix-only guessing, token-in-phrase matching, or Levenshtein **for inclusion** in **`S_exact_initial`**. (Example: **`cable`** does **not** auto-match folder **`cableone`** or **`company_name`** **`Cable One, Inc.`**.) **Levenshtein distance ≤3** and other fuzzy rules **never** add a row to **`S_exact_initial`**—they belong only under **Client not found — early stop** (Step A) or **HS partial match selection** as below. |
| **Dedup** | **One row per distinct `(environment_root, folder_name)`** for every folder in **`S`**. **Never** merge **different** **`environment_root`** values into a single row (e.g. do **not** collapse `preprod/…` and `production_de/…` into `all_environments`). If two rows share the same **`_id`** / **`company_name`** but **different** roots, they stay **separate** rows so tier-specific **cell_id** and paths stay visible. |

**Example (Exact HS — `company_name` vs folder token):** Client **`capita`** **exact-matches** **`company_name`** **`Capita`** on bundles **`capas`** and **`capas_preprod`** (normalized equality on that field). **Do not** wait for **HS partial match** on folder **`_id`** / path substrings—those folders are **`S_exact_initial`** on **`company_name`** alone. Folders such as **`capita_preprod`** use a **longer** legal **`company_name`** (e.g. **`Capita Business Services Limited`**) and are **not** exact on **`u = capita`** unless **`u`** equals that full string or another listed field; **same-customer expansion** (below) links **`Capita`** and that legal name **after** **`S`** is seeded.

#### HS partial match selection (required when there is no exact match but partial candidates exist)

**Purpose:** If the user’s string is **not** an **exact HS match**, **never** silently map it to a bundle (e.g. **`cable`** → **`cableone`**). Offer **partial** HS hits for an **explicit** choice **before** **`jira_search`** and **before** the four-line **Report header**.

**When to run**

1. **`HSAccountSettings`** is **on disk** and **`S_exact_initial`** from **Exact HS match** is **empty** (no folder qualifies under equality-only rules).  
2. Build **`P`**: every **`(environment_root, folder_name)`** in the **full scan** where **any** compared string **`v`** (same field set as **Exact HS match**, normalized) satisfies **`u ≠ v`** **and** (**`u`** is a **substring** of **`v`** OR **`v`** is a **substring** of **`u`**). **Do not** add tuples already in **`S_exact_initial`**.  
3. Let **`B_partial`** = **sorted** distinct **`folder_name`** values appearing in **`P`**. If **`|B_partial| = 0`**, **skip** this section—continue to **Client not found — early stop** (and its Step A / Step B).  
4. If **`|B_partial| ≥ 1`**, you **must** pause for user choice **before** any **`jira_search`** and **before** the four-line **Report header** (and **before** running **Client not found** diagnostic **`jira_search`**).

**Selection prompt output (this turn only)**

Per **Global hard rule** and **Client selection menu** (`allow_multiple` **`true`**, **HS bundle / partial — option order** — **`__none__`**, then rows; **no** **`__all__`**). **Otherwise:** **only** a short lead-in, a **numbered** list: line **1** = **None — exit without a report**; lines **`2…`** = **`account_id - client name`** in **alphabetical** order by **`account_id`**, then reply instructions (**one** line number for **None**, or **several** bundle line numbers — **no** **`all`** keyword). **Cap** at **15** distinct **`folder_name`** values (see **Caps** under **Client selection menu**). **Do not** emit the **Report header**, **`### HSAccountSettings`**, or ticket tables.

**After the user replies**

Map structured / numbered-fallback replies **only** per **After selection returns** — **Bundle / partial** ( **`HS bundle selection — cancelled.`** when **`__none__`** / empty). Then re-evaluate **Exact HS match** from the selected **`folder_name`** **`id`**s (**`B_sel`**). If **`B_sel`** is the **full** **`B_partial`**, take all **`(R, f) ∈ P`**, then run **same-customer expansion** and **folder-name closure**, then **HS account bundle selection** if **|B| > 1**. Then continue with **`references/phase-jira-aggregation.md`** and **`references/phase-output-formatting.md`** for searches and the user-visible report.

#### Same-customer expansion (required when HS is on disk)

Some customers have **more than one** HS account bundle (different folder / **`_id`**) that share the same **`company_name`**, or use a **short** HS **`company_name`** on one bundle and a **longer legal** name on another (**same** corporate customer). The user may type only one codename; **still** surface **all** sibling bundles **after** an **exact** match anchors **`S_exact_initial`**.

Let **`n(x)`** be **normalized** (trim, **ASCII** lowercasing) for a non-empty string **`x`**.

**`company_name` relatedness** (for expansion **only**, not for **`S_exact_initial`**): two non-empty values **`A`**, **`B`** are **related** iff **`n(A) = n(B)`** **or** all of the following hold: **`s`** = the shorter of **`n(A)`**, **`n(B)`** by length; **`t`** = the longer; **`len(s) ≥ 4`**; **`t`** **starts with** **`s`**; and **either** **`t = s`** **or** the character in **`t`** at index **`len(s)`** is one of **space**, **`,`**, **`-`**, **`(`** (so **`Capita`** ↔ **`Capita Business Services Limited`**, but **not** **`meta`** ↔ **`metastatic…`** where the next character would be **`s`**).

1. After **Exact HS match** produces a **non-empty** initial set **`S_exact_initial`**, set **`S = S_exact_initial`** and **expand** **`S`** to a **fixpoint**: for **every** account folder in the **entire** full scan (every environment root × top-level account directory), read its **`company_name`** from **`config.yml`** (or equivalent). If **`company_name`** is **non-empty** and it is **related** (as above) to the **`company_name`** of **any** folder already in **`S`**, **add** that folder to **`S`**. **Repeat** until no new folders are added.  
2. **Do not** expand using **empty** or missing **`company_name`**.  
3. If **`S_exact_initial` was empty**, **do not** run same-customer expansion from HS here—use **HS partial match selection** or **Client not found** instead.  
4. Treat the **expanded** set (when step 1 ran) as the input to **Folder-name closure** → then **`S_full`**; then apply **HS account bundle selection** when **|B| > 1** to obtain final **`S`**. Use final **`S`** for **`### HSAccountSettings (client matches)`** and **Account ID alias** (presentation: **`references/phase-output-formatting.md`**); build **JQL** per **`references/phase-jira-aggregation.md`**.  
5. **Do not narrow** **`S`** by dropping matched folders only because **`company_name`** differs between rows (e.g. short name vs full legal name). **Only** omit a folder if the user **explicitly** excludes it or you have a **clear** false positive unrelated to the client string—document that rare case under **`### HSAccountSettings`**.

#### Folder-name closure (required after same-customer expansion)

Tier **overlays** under **`production_de`**, **`preprod`**, **`production`**, etc. often **omit** **`company_name`** and **`_id`** in `config.yml`—only flags / **`cell_id`** / **`wd_tenants`** appear. **Same-customer expansion alone will not add them**, which wrongly hides real bundles (e.g. **`production_de/capita_preprod`**, **`preprod/capitapreview`**, **`production_de/capas`**).

1. Let **`F`** be the set of **account folder names** (the **top-level directory name** under **`account_settings/<env>/`**) for **every** tuple already in **`S`**.  
2. Enumerate **every** **environment root** **`R`** under **`account_settings/`** (same list as the full scan). For **each** **`f ∈ F`**, if the path **`account_settings/R/f/`** exists and contains **`config.yml`** or **`account.yml`**, add **`(R, f)`** to **`S`** (if not already present).  
3. **Repeat** step 2 to a fixpoint if adding new folders introduces **new** names into **`F`** (uncommon but safe).  
4. **JQL and header:** **`Account ID alias`** remains **every distinct folder name** in **`S`** (sorted). **`wd_tenants`** slugs and other overlay-only tokens in those YAMLs (e.g. **`capita`**, **`capita7`**) still feed the **client predicate** text/`labels` family—read **each** row’s YAML you list.

**Presentation for overlay rows:** If **`company_name`** (or **`_id`**) is **missing** in that path’s YAML, copy it from **`all_environments/f/config.yml`** when that file exists and defines it; otherwise show **`—`** in the cell and note *overlay — identity from `all_environments/<f>` or JQL tokens only*. If the Workday tenant slug differs from the folder name (e.g. folder **`capas`**, **`wd_tenants`**: **`capita`**), state that in **Aliases & notes** so **every** account id and tenant slug is visible.

#### HS account bundle selection (required when multiple bundles match)

**Purpose:** After **`HSAccountSettings`** discovery, more than one **account bundle** (distinct **folder name** under **`account_settings/<env>/`**) may match. The user must **choose** which bundles to include before **`jira_search`** and before the **full** report.

**When to run**

1. **`HSAccountSettings`** is **on disk** and you have built **`S_full`**: **Exact HS match** → **same-customer expansion** → **folder-name closure** (all tuples **`(environment_root, folder_name)`**).  
2. Let **`B`** = **sorted** list of **distinct** **`folder_name`** values appearing in **`S_full`**.  
3. If **|B| ≤ 1**, set **`S = S_full`** and **skip** this section—continue to **`references/phase-jira-aggregation.md`** then **`references/phase-output-formatting.md`**.  
4. If **|B| > 1**, you **must** pause for user choice **before** any **`jira_search`** and **before** the four-line **Report header**.

**Selection prompt output (this turn only)**

Do **not** emit the **Report header**, **`### HSAccountSettings`**, ticket tables, or JQL.

Per **Global hard rule** and **Client selection menu** (`allow_multiple` **`true`**, **HS bundle / partial — option order** — **`__none__`**, then rows; **no** **`__all__`**). **Otherwise** output **only**:

1. **One short line** — e.g. that several HS account bundles matched the client string and the user should pick which to include (or **None**).  
2. A **numbered list** — line **`1.`** = **None — exit without a report**; lines **`2.`**, **`3.`**, … in **alphabetical order** by **`account_id`** (the token used for the left-hand side below). For **each** distinct **`folder_name`** **`f`** in **`B`**, read **`all_environments/<f>/config.yml`** (or **`account.yml`**) when present. **Each bundle line must be** **`account_id - client name`** (literal **ASCII hyphen** surrounded by single spaces): **`account_id`** = non-empty **`_id`** from that file when set, otherwise **`f`** (folder name); **`client name`** = non-empty **`company_name`** from that file when set, otherwise **`—`**. **Do not** use parentheses for the legal name—only this two-part hyphen form. Examples: `2. accelya - Accelya Global Limited`, `3. jamaica - Johnson & Johnson`, `4. jamaica_wd - Johnson & Johnson`. If **`all_environments/<f>/`** is missing, use **`_id`** / **`company_name`** from any overlay **`config.yml`** for **`f`** that defines them; else **`f - —`**.  
3. **Reply instructions** — the user may answer with **one** line number (**None**), or **multiple** bundle line numbers (commas, spaces, or `and`) — **no** **`all`** keyword (select **every** bundle line explicitly to include all). **Do not** invite pasting off-list **`account_id`**s on this turn. If the reply is ambiguous, ask **once** to clarify.

**After the user replies**

- Parse the choice → subset **`B_sel ⊆ B`** per **After selection returns** — **Bundle / partial** (markdown: line **1** = **None**; bundle lines start at **2**).  
- Set **`S = { (R, f) ∈ S_full : f ∈ B_sel }`**.  
- **Account ID alias** header line: **comma-separated**, **sorted** **`B_sel`**.  
- **`### HSAccountSettings (client matches)`**: **only** rows from **`S`** (every environment root for each selected **`f`**).  
- **JQL** (`client_predicate` tokens): **`references/phase-jira-aggregation.md`** — **Client predicate from final `S`**, combined with environment / work-type rules in **Step 2** of that file.  
- Then run **`references/phase-jira-aggregation.md`** (searches) and **`references/phase-output-formatting.md`** (header → HS table → HSDLV → HSSPT → HSDEV → footnotes → **Printed JQL** when requested).

**Skip / shortcut**

- If **`HSAccountSettings`** is **not** on disk, **skip** this section (no **`B`** from HS).  
- If the user **already** specified an explicit subset of bundle folder names in the **same** conversation and it matches **`B`**, you may use that as **`B_sel`** without re-listing—still set **`S`** accordingly.

---


### Client not found — early stop (mandatory)

When this gate applies, you **do not** run the normal **HSDLV** / **HSSPT** / **HSDEV** ticket **`jira_search`** sequence **until** the user has confirmed a client (after **Step A** near-miss confirmation, if applicable) or you emit a final **not-found** line below.

**Exception — near-miss / fuzzy confirmation turn:** When **Step A** produces **one or more** candidates, **do not** emit the **four-line report header**, the final **not-found** sentences, ticket tables, or JQL—**only** the confirmation prompt (same spirit as **HS account bundle selection**).

**Preconditions — evaluate this gate only when all hold:**

1. **`references/jira-jql-patterns.md`** has **no** alias row that maps the user’s identifier to a known account (if a row matches, **do not** apply this gate—proceed using that alias).
2. The user **did not** supply an **`account_id`** (or other explicit bundle / folder id) in Step 0 that you are treating as the anchor for JQL (if they did, **do not** apply this gate—proceed with the normal workflow using that id).
3. **Either** **(A)** **`HSAccountSettings` is on disk** and **`S_exact_initial` is empty** (no **Exact HS match**) **and** **`|B_partial| = 0`** (no **HS partial match selection** candidates after the full scan), **or (B)** **`HSAccountSettings` is not on disk** or is unreadable (no HS-based **`S_full`**).

#### Step A — Levenshtein near-miss list (before diagnostic; mandatory when preconditions 1–3 hold)

**Purpose:** When the user’s string has **no** exact HS anchor, **no** substring partial candidates to offer (**`|B_partial| = 0`**), but is **close** (Levenshtein) to one or more known identifiers, **never** assume they meant the closest row (e.g. do **not** silently treat `acelya` as `accelya`). They must **confirm** via **Client selection menu** / **Global hard rule** (multi-select, **None**, select **every** near-miss row explicitly to include all) or the **numbered fallback**—**no** free-text “paste correction” on the **same** turn as the menu.

1. **Build candidate set `C`** (distinct strings; skip empty / placeholder tokens like `*(example id)*`):
   - **`HSAccountSettings` on disk:** from the **entire** full-tree scan (every environment root × top-level account folder), collect every **folder name**, **`_id`**, **`company_name`** (full value), each entry in **`company_aliases`**, and each entry in **`favorite_companies`** when that list exists in **`config.yml`** (split list/string sensibly). Also collect any other **human-readable naming** fields on the same YAML objects the team uses for client identity (e.g. **`display_name`**, **`customer_name`**, **`legal_name`**—whatever keys exist in that folder’s files).
   - **Name tokens (required — fuzzy must cover real client names, not only `account_id`):** For **every** non-empty **`company_name`**, **`display_name`** (and the other naming keys above), **Display / legal name** from the alias table, and **`route`** values **longer than 12 characters**, also add **word tokens** by splitting those strings on runs of non-alphanumeric characters, trimming, dropping empties, and keeping segments of **length ≥ 3** only. **Add each token as its own element of `C`** (each token **remembers** which HS bundle / alias row it came from for **Resolve `account_id`** below). **Purpose:** Levenshtein on a full legal phrase rarely helps for short typos (e.g. **`acelya`** vs **`Accelya Global Limited`**); comparing **`u`** to **`Accelya`** does.
   - **`HSAccountSettings` not on disk:** omit the HS bullets above; `C` comes only from the alias table in the next bullet (still apply **Name tokens** to **Display / legal name** strings there).
   - **`references/jira-jql-patterns.md` alias table:** every **Codename**, **Display / legal name**, and **Account ID** cell that looks like a real identifier (skip empty and obvious template placeholders). Apply **Name tokens** to **Display / legal name** cells here too.

2. **Normalize** for comparison: trim, **case-insensitive** (lowercase). Let **`u`** = normalized user client string.

3. For each candidate **`t`** normalized to **`t_n`**, treat **`t`** as a **match** if **Levenshtein distance** between **`u`** and **`t_n`** is **≤ 3** (each insertion, deletion, or substitution counts as **one** difference). **No separate rules** for underscores, hyphens, or prefixes—e.g. `jamaica` → `jamaica_wd` is covered because adding **`_wd`** is **three** insertions (distance **3**). **This step applies equally** to **folder / `_id` / codename strings**, **full `company_name` / display strings**, and **name-derived word tokens** from item 1.

4. **Dedup by owning client (canonical bundle), not by raw `t_n` alone:** Group every matched **`t`** by its **owning HS bundle** (folder / **`_id`**) or, for alias-only rows, by **Account ID** as today. For each group, keep the **minimum** Levenshtein distance among all **`t`** in that group as that client’s **sort distance**. **Cap** the final **numbered list** at **15** distinct clients (15 groups). Sort groups by **ascending** that distance, then alphabetically by **canonical `account_id`** (the left-hand token of each numbered line below).

5. **If there is at least one match:** output **only** (this turn). **Do not** run the diagnostic **`jira_search`**. **Do not** run any main-ticket **`jira_search`**. **Do not** pick the minimum-distance row as the client without the user’s reply.

   **Step A — option order (fixed)** — Build **`options`** in this order (meta rows are **not** canonical **`account_id`** values):

   1. **`id`**: **`__none__`**, **`label`**: **`None — exit without a report`** (ends the run: **no** four-line header, **no** **`jira_search`**, **no** ticket tables).
   2. **Near-miss rows** — one entry per deduped group from item **4**, in that subsection’s **sort order** (ascending Levenshtein distance, then alphabetical **`account_id`**). Each: **`label`** = **`account_id - client name`**; **`id`** = **canonical `account_id`** (left token from **Resolve `account_id`** / **`client name`** rules below). **No** **`__all__`** row — selecting **every** near-miss option explicitly is equivalent to including all.

   - Structured selection per **Client selection menu** with **`allow_multiple`:** **`true`** for Step A — **Global hard rule**. **`prompt`:** e.g. that there is **no exact** HS match, the list shows **close** identifiers (optional: *within three insertions, deletions, or substitutions*), and they may pick **several** or **None** (pick **all** rows to include every listed match). **Do not** use only free-text for this step. **Do not** claim Jira has or lacks tickets in this turn.
   - **If the tool is not invokable:** a **numbered list** in the **same** order: line **1** = **None — exit without a report**; lines **`2…k+1`** = near-miss rows (**`account_id - client name`**). Same **Resolve `account_id`** / **`client name`** rules on each near-miss row:
     - **Resolve `account_id` (left):** Prefer the HS bundle **folder** **`f`** / **`_id`** that **owns** the matched string (folder name, **`_id`**, **`company_name`**, a **name-derived word token** from that bundle’s YAML, **`company_aliases`**, **`favorite_companies`**, **`route`**, or other naming keys from item 1). If the match came **only** from **`references/jira-jql-patterns.md`** and the row has a non-placeholder **Account ID**, use that **Account ID** as **`account_id`** when it corresponds to an HS folder on disk; if HS is missing that folder, still use the table’s **Account ID** as the left token.
     - **`client name` (right):** Read **`all_environments/<account_id>/config.yml`** when present (else overlay **`config.yml`** for **`f`** = **`account_id`**). **Default:** use the bundle’s full **`company_name`** when set (even when the user’s near-miss was against a **smaller word token** of that name—**e.g.** `acelya` → token **`Accelya`** still lists **`accelya - Accelya Global Limited`**). If the fuzzy match **`t`** (normalized) equals **`company_name`**, **`_id`**, or folder **`f`**, use **`company_name`** or **`—`**. If **`t`** is a **different** string (e.g. a **`company_aliases`** / **`favorite_companies`** hit, **Codename** from the alias table, or a token that is **not** the primary display form) and **`company_name`** is empty or missing, use **`t`** as the right-hand label so the line stays recognizable (**e.g.** `scranton - Acelity`).
     - **Genuinely unresolved token** (no HS folder and no alias **Account ID**): **`token - —`** only.

   **After Step A selection returns** (precedence)

   1. If **`__none__`** is among the selected **`id`** values **or** the selection is **empty** → output **exactly one** markdown line — **`Client selection — cancelled.`** — then **stop** (**`__none__`** wins even if other near-miss **`id`**s were also selected). **No** four-line header, **no** HS-driven ticket report, **no** **`jira_search`**. **Do not** re-prompt unless the tool returned nothing usable (then fall back to one numbered list **once**; if still unresolved, same **cancelled** line).
   2. Else → **`B_sel_a`** = selected **`id`**s **minus** **`__none__`**; **dedupe**; **drop** unknown ids. If **`B_sel_a`** is **empty**, treat as **empty** selection → step **1**.

   **Continue the run** (not after cancel): Build **`S_seed`** = every tuple **`(environment_root, folder_name)`** from the **full HS scan** where **`folder_name`** ∈ **`B_sel_a`** **or** the folder’s **`_id`** (from its **`config.yml`**) matches an element of **`B_sel_a`**. Treat **`S_seed`** as the starting set for **same-customer expansion** and **folder-name closure** (same fixpoint rules as elsewhere in this file when an exact anchor exists—**do not** skip expansion). Then **HS account bundle selection** if **|B| > 1** distinct folder names remain. Set final **`S`**, then continue with **`references/phase-jira-aggregation.md`** and **`references/phase-output-formatting.md`**. **Client identifier** for JQL literals may remain the user’s original string **plus** all tokens implied by **`S`** per the **Client identifier** rules in **Step 0.2**.

   **Fallback mapping** (numbered list: **1** = None, **`2…k+1`** = near-miss rows)

   - **`cancel`**, **`none`**, **`0`**, or **only** line **1** → precedence step **1** above.
   - Otherwise map line numbers to **`account_id`**s → step **2** above (**several** numbers allowed; **every** near-miss line number = full **`B_sel_a`**).

   **New user message (not a substitute for the menu):** A **later** chat message with a **different** client string is a **new** run from **Step 0**—**do not** merge free-text replies into the **current** selection-only turn as an “off-menu” pick.

6. **If there are zero matches:** continue to **Step B** (diagnostic).

#### Step B — Diagnostic `jira_search` (only when Step A found zero Levenshtein matches)

Run **at most one** diagnostic **`jira_search`** (read-only), **unless** Jira MCP is unavailable **or** this run is **HS-only** after **Step 0.1** **`yes`** (no Jira searches for the run). The diagnostic query **must** be a **single** call, e.g. `project in (HSDLV, HSSPT, HSDEV) AND (text ~ "<token1>" OR text ~ "<token2>")` using the user’s primary client string(s) only (minimal ORs; no environment / work-type filters). This call **does not** count toward the **Jira `jira_search` budget** in this skill.

**If the diagnostic returns `total > 0`:** **Exit this gate** and continue the **normal** client-tickets workflow for the rest of the run. Build **`client_predicate`** from the user’s **literal** strings plus any read-only disambiguation you already have—**do not** swap in a different HS **`account_id`** / folder name unless the user confirmed it in **Step A** (including **multi-select** / selecting **every** listed near-miss) or supplied it explicitly. **`Account ID alias`** may stay **`Unknown`** when HS still has no row for the literal; omit **`### HSAccountSettings`** if there are still no HS rows. The main ticket searches then count toward the usual **`jira_search` budget** (main **`SKILL.md`**: **HSDLV** ≤**8**, **HSSPT**/**HSDEV** **1** each, **≤10** combined).

**If the diagnostic returns `total = 0`** (or the probe errored before a usable **`total`**): emit the applicable line from **Messages** below (still **no** four-line header). **Do not** run a second diagnostic.

**Messages (use the exact wording — only when Step A had zero Levenshtein matches and Step B diagnostic `total = 0` or could not run):**

| Situation | Output (exact) |
|-----------|----------------|
| **(A)** HS on disk, **`S_full` empty**, and the diagnostic **`jira_search` was **not** run (e.g. Jira MCP unavailable or probe error before a usable **`total`**) | `No such client has been found with the current HSAccountSettings version` |
| **(A)** HS on disk, **`S_full` empty**, diagnostic ran, **`total = 0`**; **or** **(B)** HS missing/unreadable and (diagnostic **`total = 0`** **or** diagnostic could not run) | `No such client has been found in HSAccountSettings or JIRA` |

