# Phase: Jira aggregation (client-tickets)

Field discovery, **JQL** construction, **`jira_search`** execution, and **header lines** derived from returned **HSDLV** issues (**Implementers** / **Latest Assigned**). Runs after **`references/phase-account-environment-selection.md`** when the flow is not cancelled and client-not-found did not end the run.

**Skip this file entirely** when the run is **HS-only** after **Step 0.1** **`yes`** (**`references/phase-account-environment-selection.md`** — **Step 0.1**): **no** **`jira_search`** and **no** ticket aggregation per this file (HS-only output only).

---

## Client predicate from final `S`

**JQL:** From **every** tuple in **`S`** (after **HS account bundle selection** when **|B| > 1**), build the **client predicate** by **OR**-ing **two families** whenever both exist for those bundles: (**1**) **Account identifiers** — every distinct folder name, **`_id`**, and slug-like variant (e.g. separate preprod folder names) deduped; (**2**) **Company names** — every distinct **`company_name`** and each **`company_aliases`** entry that is not already covered. **Always include both families** in JQL when HS supplies both (e.g. `text ~ "account_slug" OR text ~ "\"Legal Name Inc\""` — patterns and fields are examples only; use discovered Jira fields when available). Omit redundant duplicate strings only. If **`S`** contains **multiple distinct** `company_name` values for the same user token, say so briefly under **`### HSAccountSettings`** and still **OR every** id token and **every** distinct name/alias string into JQL—**do not** exclude related bundles to reduce noise.


---


**Resolution order for implementers**

For **adaptation-focused** or **explicit BP / business process** runs (no environment clause in JQL), **implementers** still use **every** issue from that **HSDLV** search (same pagination rule).

1. **Explicit names in Jira** — custom fields (implementation manager, IM, delivery lead, etc.), **`jira_get_issue`** kickoff / description table **`IM Name:`** when **non-empty**, or parent-epic metadata if it clearly names the lead — **only** from **HSDLV** issues that are **not** **`potential_only`**.  
2. **Reporters (required input)** — collect **`reporter.display_name`** (or equivalent) from **every HSDLV issue** that is **not** **`potential_only`** (**`references/phase-jira-aggregation.md`** — **Primary surface vs potential-only**) returned across **all** successful **HSDLV** branch **`jira_search`** calls for the run (main **`SKILL.md`** — **Jira `jira_search` budget**), merged and deduped by issue **key**. Add each distinct human identity to the **implementers** list. **Do not** use HSSPT or HSDEV issues here.  
3. **Human assignees** — if **implementers** would still be empty or only service accounts, add distinct **assignee** display names from those same **non-`potential_only`** issues **excluding** obvious service accounts (e.g. `svc hs-defassignee`, generic `svc-` bots).  
4. **Ordering** — if step 1 produced names, list them first, then any additional reporters/assignees not already listed (alphabetical by last name is fine).  
5. **Zero HSDLV issues after all allowed HSDLV searches** — **`Implementers: Unknown`**. Do **not** add **`jira_search`** beyond the **HSDLV** budget.  
6. **Service-only identities** — if every reporter/assignee is a service account, set **implementers** to the best available display string Jira returns and add a brief note `(service accounts only on tickets)` rather than inventing a person.

**Resolution for Latest Assigned**

Use the **same HSDLV** issue set you use for **implementers**—all **HSDLV** issues from **all** successful **`jira_search`** calls for **HSDLV** this run that are **not** **`potential_only`**, merged and deduped by issue key. Do **not** invent people or tickets.

1. **Eligibility** — Keep issues that have a **non-empty assignee** and treat the assignee as **PS-dev** using **`references/jira-jql-patterns.md`** (PS-dev assignee detection). If that section is still empty, use the **non-service-account** rule only and add one optional footnote that the filter is heuristic.  
2. **Ordering (proxy for “last assigned”)** — Jira search does not expose assignment history in the default field set; use **`updated` descending** on eligible issues (most recently **touched** issue that still has that assignee). If your MCP exposes **assignee change** time, prefer that over **`updated`** and say so once.  
3. **Pick** — Take the **first** issue after sorting; output **`assignee.display_name` (or equivalent)** and **`[<KEY>](browse-url)`** on the **Latest Assigned** line. Example: `Latest Assigned: Jane Doe — [HSDLV-1234](https://…/browse/HSDLV-1234)`.  
4. **Tie-break** — If **`updated`** ties, prefer the **lexicographically greater issue key** (or any deterministic rule); mention if you had to tie-break.  
5. **None eligible** — **`Latest Assigned: Unknown`** (e.g. no assignee, only service accounts, or no issue matches PS-dev detection).

---

## Primary surface vs potential-only (output routing and header)

JQL (especially **`text ~`** and broad **`OR`** groups) can return issues whose **summary** and **description** never mention the client, while another field, comment history, or indexed text still matches. Those issues **must not** appear in the normal **HSDLV** / **HSSPT** / **HSDEV** sections, **`### Flagged tickets (F)`**, or drive misleading header signals. **`references/phase-output-formatting.md`** applies the split below after all **`jira_search`** results for the run are merged.

### Build **`client_surface_tokens`** (for the surface check only)

Derive from the **same** client identity material used for **`<client_predicate>`** on this run: final **`S`** (after bundle selection), the user’s **client identifier** string(s), and any **alias** strings from **`references/jira-jql-patterns.md`** that were **OR’d into `client_predicate`**. Collect **distinct** non-empty strings after trim:

- Every **folder name**, **`_id`**, and **`wd_tenants`** slug from **`S`**
- Every **`company_name`** and each **`company_aliases`** entry from **`S`**
- The user’s literal client token(s) from **Step 0.2**

**Derived short tokens (required for legal names):** For each **`company_name`** (trimmed), also add: **(a)** the **first whitespace-delimited word** when the name contains a space and that word has length **≥ 2** (e.g. `Walmart Inc.` → add `Walmart`); **(b)** the leading substring **before** the first **`,`**, **`(`**, or **`-`** when that substring is **non-empty**, **shorter** than the full name, and length **≥ 2** (e.g. `Acme, LLC` → add `Acme`). **Dedupe** case-insensitively against other tokens.

**Drop** any token whose trimmed length is **`< 2`**. **Do not** add environment-tier words, adaptation-only JQL fragments, or **`<work_type_predicate>`** keywords to this list—they are not client identity.

### **`primary_surface_match`**

Let **`Suf`** = issue **`summary`** and **`Des`** = issue **`description`** as returned by the MCP (plain text; strip simple HTML/XML wrappers if the payload is markup-heavy, then compare). Normalize for comparison: **Unicode case-fold** (or ASCII lower if that is all the toolchain supports) on **both** sides.

**`primary_surface_match` = true** iff **any** token in **`client_surface_tokens`** appears as a **contiguous substring** of **`Suf`** **or** of **`Des`**.

**Missing field:** If **`description`** is **missing** or **null** from the payload, treat **`Des`** as empty for this check (do **not** **`jira_get_issue`** solely to classify). If **`summary`** is missing, treat as non-match unless **`Des`** matches.

### **`negative_client_reference_surface`** (after **`primary_surface_match`**)

Some issues mention the client only as a **counterexample**, **non-affected tenant**, or **place where the reported problem was not reproduced**—for example *Unable to replicate on: ADEN V2, Athens_wd, Utah, Cancun_orc.* on a ticket whose **subject** is another account. Those hits are **not** meaningful client work for this report and **must** route to **`### Potential Matches (P)`** like other false positives.

**When to set `negative_client_reference_surface` = true**

1. **`primary_surface_match`** is **true** (at least one token appears in **`Suf`** or **`Des`**).
2. **Enumerate** every **contiguous substring occurrence** of **each** **`client_surface_token`** in the case-folded **`Suf`** and **`Des`** (search each field separately, then merge mentally; overlapping occurrences count as one occurrence per start index).
3. For **each** occurrence, take the text **before** the match **up to 220 characters** (stop earlier at a **sentence boundary** if you hit **`. `**, **`.\n`**, **`? `**, or **`! `** before 220 chars—then extend only within that sentence for the lead-in search). Call this the **lookback window** for that occurrence.
4. **`negative_lead_in`** — the lookback window contains (case-insensitive, as substring) **at least one** of:
   - **`unable to replicate on`** · **`unable to replicate`** · **`not reproduced on`** · **`cannot reproduce on`** · **`could not reproduce on`** · **`does not reproduce on`**
   - **`not affecting`** · **`does not affect`** · **`not impacted`** · **`no impact on`** · **`not observed on`** · **`not seen on`**
   - **`not limited to`** only when the client token appears in an **enumerated list of tenants/examples** that the prose frames as **outside** the defect’s scope (use judgment; when ambiguous, **do not** treat as negative).
5. **Coverage rule:** **`negative_client_reference_surface` = true** only when **every** enumerated occurrence (step 2) has **`negative_lead_in` = true** for that occurrence. If **any** occurrence lacks a qualifying lead-in, the issue has a **meaningful** client mention → **`negative_client_reference_surface` = false**.

**URL / log noise:** Occurrences that lie **only** inside a single **`http://` or `https://` URL** or **`mailto:`** (no narrative lead-in in the same field before the URL) **do not** count as **meaningful** positive mentions by themselves; they also **do not** satisfy **`negative_lead_in`**. **Ignore** them when deciding steps **2–5** if removing them leaves **no** remaining occurrences—then fall back to **`primary_surface_match`** as if those URL-only hits were absent (may restore **`potential_only`** from token absence, or leave only negative-list mentions).

**Examples**

- Description contains *Unable to replicate on: ADEN V2, Athens_wd, Utah, Cancun_orc.* and the **only** narrative client token hits are **`Cancun_orc`** and/or **`Utah`** / **`utah`** (and variants) inside that clause → **`negative_client_reference_surface` = true** for a run whose **`client_surface_tokens`** include that token (same **Coverage rule**—every occurrence must have **`negative_lead_in`**).
- Summary is **`(cancun_orc / Production) Duplicate channels…`** → token in title as subject → **no** negative lead-in for that occurrence → **`negative_client_reference_surface` = false**.

### **`potential_only`**

For an issue returned by **any** **HSDLV** branch (including **Flagged / impediment supplement**), **HSSPT**, or **HSDEV** **`jira_search`** on this run:

- **`potential_only` = true** iff **`primary_surface_match` is false** **OR** **`negative_client_reference_surface` is true**.
- Otherwise **`potential_only` = false** (issue counts as **meaningful primary-surface** for main sections, **Implementers** / **Latest Assigned**, and **`### Flagged tickets (F)`** eligibility).

**Synonym:** In **`references/phase-output-formatting.md`**, treat **“primary-surface”** and **non-`potential_only`** in row counts (**K**, section caps, Flagged) as issues with **`potential_only` = false** under this definition.

When **`primary_surface_match`** is **false**, skip **`negative_client_reference_surface`**; **`potential_only` = true** from the first disjunct alone.

### Header (**Implementers** / **Latest Assigned**)

When resolving **Implementers** and **Latest Assigned**, use **only** **HSDLV** issues that are **not** **`potential_only`** (same merge/dedupe rules as today, but **filter out** **`potential_only`** keys **before** reporter/assignee collection). **Do not** use **HSSPT** / **HSDEV** for those two lines (unchanged).

---

## Step 1 — Discover how client and environment are stored

Jira schemas differ by project. Before building final JQL:

1. **Projects (fixed):** Main implementation tickets are **`project = HSDLV`** only. **Support** = **`HSSPT`**; **related dev** = **`HSDEV`**. Prefer **`HSAccountSettings`** and **`references/jira-jql-patterns.md`** before **`jira_search_fields`**; if field discovery is needed, **`jira_search_fields`** does **not** count toward the **`jira_search`** budget. Reuse the **same client predicate** text for HSSPT/HSDEV unless hits prove a different field pattern.
2. **Field discovery:** Use **`jira_search_fields`** with keywords such as `client`, `account`, `account id`, `customer`, `tenant`, `environment`, `env`, `tier`, `deployment`. Pick fields that PS-dev actually fills for client implementation work and for **account_id** / display name on tickets.
3. **Issue types:** **HSDLV** uses **split-query** JQL (see **Step 3**) — **`issuetype = Epic`** on the **Epic** branch and **`issuetype != Epic`** on **Done** / **Open** / **In progress** branches only. **Do not** add **`issuetype`** filters to **HSSPT** or **HSDEV** JQL unless the user explicitly asks. Use returned **`issuetype`** from results for table columns and output routing. **`references/jira-jql-patterns.md`** documents **`statusCategory`** / split-query notes.

If project or field choices were non-obvious, add **one short line** in an optional footnote after the ticket sections (keep the body concise).

---

## Step 2 — Build JQL

### Base predicate (both modes)

Combine for the **HSDLV** main query:

- **Project scope:** **`project = HSDLV`** — **always**; do not query other projects for the main implementation sections.
- **Client constraint:** Use the discovered field(s)—examples only; replace with real names or IDs. **When `HSAccountSettings` matched:** build the OR group from **final** **`S`** (after **HS account bundle selection**): **all** distinct **account-id** tokens and **`wd_tenants`** slugs from those YAMLs, **and** **all** distinct **`company_name` / `company_aliases`** on rows in **`S`**. **Never** use only account ids **or** only company name when **both** exist for the **selected** bundles. **Also OR** the user’s literal string(s) and alias rows from **`references/jira-jql-patterns.md`**. For **full name + codename** from the user, **OR** the clauses for each identifier they gave (or alias pairs from the reference):
  - Codename-style: `labels in ("jamaica_wd", "client-jamaica_wd")` or `labels = "jamaica_wd"` (exact patterns depend on team convention)
  - Display name: prefer a single phrase on the account/customer field, e.g. `"Account Name" ~ "\"Johnson & Johnson\""` (verify Jira syntax for your instance; escape `&` if required)
  - `cf[xxxxx] ~ "Acme"` (prefer named fields when Jira exposes them)
  - Text fallback (noisier): `text ~ "\"ClientName\""` or `text ~ "jamaica_wd"` only if the user agrees or fields are missing
- **`<environment_predicate>`** (when the run uses environment—**neither** adaptation-focused **nor** explicit BP / business process): match the field(s) the team uses, e.g. `"Environment" = production`, `Environment ~ "preprod"`, or labels. **Normalize** spelling with the user if values are inconsistent (`Production` vs `production`). This is the **tier-only** clause (**preprod**, **production**, etc.) — **not** yet the full **`AND`** group handed to **Step 3**.
  - **Single tier:** Build **one** constraint block for that tier (same shape as historically for one environment).
  - **Multiple tiers:** Build **`(P₁ OR P₂ OR … OR Pₖ)`** where each **`Pᵢ`** is the **same** single-tier block you would use if **only** that tier were selected—**OR** the blocks together at the **top** level. **Deduplicate** identical tiers. **Do not** merge unrelated tiers into one keyword pile (e.g. **do not** fold **`production`** tokens into the **preprod/staging** sub-predicate).
- **Production ↔ prod (always inside the production sub-predicate `P_production`):** For the **production** environment tier, **Production** and **Prod** (any casing) are **interchangeable** in PS-dev ticket language. When building **`P_production`**, **OR** **`production`/`Production`**-style matches with **`prod`/`Prod`/`PROD`**-style matches across the same fields you use for that tier (see **`references/jira-jql-patterns.md`** — **Environment dimension**) so a summary like *`… - PROD - …`* satisfies the same tier as *`… Production …`*. **Do not** require the literal substring **`production`** in **`summary` alone** if the ticket only uses **`PROD`/`prod`** in the title.
- **Preprod ↔ staging (always inside the preprod sub-predicate, to save queries):** When **preprod** is **among** the selected tiers (or the user said **staging** meaning that tier), the corresponding **`P_preprod`** **must** **OR** **both** families of wording—e.g. combine `preprod` / `Preprod` with `staging` / `Staging` / `Workday Staging` / `UAT Staging` / `IAT Staging` across the relevant Jira fields and `summary`/`text` clauses you use for environment. **Hard rule:** include those tokens in **`summary`** / **`description`** (and controlled **`text`** if needed), **not** only on the system **`environment`** field—many tickets encode tier only in the **title** (e.g. *Workday Staging Integration Activation* on a **`Task`**). **Do not** run a second full search only to swap the word “staging” for “preprod” unless a single OR’d clause is impossible (then note why once).
- **`<environment_scope_predicate>`** (same runs as the bullet above — **tier-scoped** implementation-track): After **`<environment_predicate>`** is built, set **`((<environment_predicate>) OR (<adaptation_general_predicate>))`** per **`references/jira-jql-patterns.md`** — **General adaptation work (cross-tier — with tier selection)**. **Data / Req / Application adaptation** issues must match **any** user-selected tier(s) **without** carrying **preprod** / **production** in the title. **Step 3** **`B_env`** and **HSSPT** / **HSDEV** JQL use **`<environment_scope_predicate>`** in place of a bare **`<environment_predicate>`** **`AND`**.

### Adaptation — and BP / business process — all tiers (omit environment in JQL)

Some work is tracked **without** a reliable environment field on every issue. For these runs, **omit** the **environment** predicate from **HSDLV**, **HSSPT**, and **HSDEV** JQL so **one** report lists **all** matching tiers (preprod, production, staging wording in titles, etc.).

**A) Adaptation-focused** — When the user is asking for **adaptation** work—e.g. the word **adaptation** / **adaptations**, **Adaptation** issue type, or typical PS-dev titles (**Req Adaptations**, **Application Adaptations**, **Data Adaptations**, etc.)—treat the slice as **adaptation-focused**.

**B) Explicit BP / business process** — When **`explicit work-type`** is **BP** or **business process** (see **Explicit work-type slice** below—e.g. *BP tickets*, *business process tickets*), treat the run the **same as adaptation-focused for environment:** **no** environment clause on **HSDLV**, **HSSPT**, or **HSDEV**, even if the user also said *preprod* or *production*.

**Shared rules (A and B)**

1. **JQL:** Build **`project = HSDLV`** + **client** (+ **`work_type_predicate`** when **B** applies) **without** any **environment** clause. Run **HSDLV** **split-query** branches (**Step 3**) so matches can span tiers. Run **HSSPT** and **HSDEV** with **client** (+ **`work_type_predicate`** when **B**) and **no** environment clause — **one** `jira_search` each, **`limit` = 50**, **`ORDER BY updated DESC`**.  
2. **Output:** Use the **same** HSDLV section layout and **seven-column** tables as for any other run (Recently closed → Closed → Open → In progress → Epics), then **Support (HSSPT)** and **Related dev (HSDEV)** as below.  
3. **Disclaimers:** **Do not** apologize or caveat that a ticket “does not say production/preprod” or that environment is missing from summary/description—present the list **as-is**.

**Neither A nor B:** Build **`<environment_predicate>`** from the user’s **Environment** input (**one or more** tiers—natural language, comma lists, or structured tier selection per **Global hard rule** in **`references/phase-account-environment-selection.md`**). Apply **preprod ↔ staging** expansion **only** inside the **`P_preprod`** sub-predicate when **preprod** is selected. Then set **`<environment_scope_predicate>`** = **`((<environment_predicate>) OR (<adaptation_general_predicate>))`** per **`references/jira-jql-patterns.md`** — **General adaptation work (cross-tier — with tier selection)**. Use **`<environment_scope_predicate>`** on **HSDLV** / **HSSPT** / **HSDEV** in **Step 3** (including auxiliary queries)—**never** **`AND`** only **`<environment_predicate>`** without the **OR** **`<adaptation_general_predicate>`** wrapper on those tier-scoped runs.

### Explicit work-type slice (**only** when the user requests a specific ticket / work type)

When the user **explicitly** narrows the ask to one kind of PS-dev work—e.g. *BP tickets*, *business process* tickets, *integration* tickets, *export* tickets, *RPA* tickets, *adaptation* tickets (as a **named** slice, not the default implementation-track mix)—treat that as an **`explicit work-type`** run.

**Detect (non-exhaustive):** natural phrases such as *BP*, *business process*, *integration* / *integration activation*, *export*, *RPA*, *adaptation* when tied to *tickets*, *issues*, *work*, or clear intent to filter (e.g. *only integrations*). **Do not** infer an explicit type from vague wording; **do not** add this when the user only gives client + environment.

**Hard rules**

1. **HSDLV tables** — Include **only** issues that match **both** the **client predicate** and the **work-type predicate** for this run. **Epics** in section 5 must also satisfy the work-type predicate unless the epic title/summary clearly parents only that work (if ambiguous, exclude from the report or include only when the issue itself matches the predicate—prefer **exclude** over noise).  
2. **HSSPT and HSDEV** — Apply the **same** **work-type predicate** together with **`client_predicate`**. **Environment:** **omit** the environment clause when the run is **adaptation-focused** **or** when the slice is **BP** / **business process** (same rule as **Adaptation — and BP / business process** above); otherwise **AND** the **same** **`<environment_scope_predicate>`** as **HSDLV** (tier **`(P₁ OR …)`** **plus** general adaptation **OR** — **Step 2**). **Do not** return unrelated client tickets in aux sections: if the user asked for **BP** only, support/dev tables must be **BP-related** (or **empty** / exact *No … found.* lines).  
3. **JQL** — AND a **`work_type_predicate`** onto **HSDLV**, **HSSPT**, and **HSDEV** queries. **Do not** use **`issuetype`** in **`work_type_predicate`** (or anywhere in client-tickets JQL) unless the user **explicitly** asks to filter by Jira issue type—use **`summary`**, **`description`**, and controlled **`text`** only. Examples (patterns only—tune to live Jira):  
   - **BP / business process:** `(summary ~ "BP" OR summary ~ "Business Process" OR summary ~ "Job Application BP")` plus common PS-dev title tokens as needed.  
   - **Integration:** `(summary ~ "Integration" OR summary ~ "Integration Activation" OR summary ~ "Integration Setup")` (avoid matching unrelated “integration” noise where possible).  
   - **Export:** summary/title patterns the team uses (*Data Export*, *Workday … Export*, etc.).  
   - **RPA / Adaptation:** summary / description keywords the team uses (e.g. *Adaptation*, *RPA*, *Req Adaptations*).  
4. **Zero-hit widen (explicit work-type, per branch)** — If a branch returns **zero** hits, you may use **one** follow-up **`jira_search`** for that branch only: relax **client** tokens or fix invalid JQL, but **you must not** drop the **`work_type_predicate`**. Each widen **counts** toward the **HSDLV** **8**-call cap. **Do not** add an **environment** clause on widen when this run **omits** environment (**adaptation-focused** or **BP** / **business process** explicit slice). If still empty, show **empty** sections for that branch—**do not** fill tables with off-type issues.  
5. **Header (Implementers / Latest Assigned)** — Derive **only** from **HSDLV** issues that **match** the **work-type predicate** **and** are **not** **`potential_only`** among issues returned across **all** HSDLV branch searches (merged). If none match, **Implementers** / **Latest Assigned** follow normal rules on that filtered set (may be **Unknown**).  
6. **Printed JQL** — When the user explicitly asks for JQL (see **`references/phase-output-formatting.md`** — **Printed JQL**), the labeled blocks must include the **`work_type_predicate`** so they can reproduce the slice.

**Interaction with other modes:** **`explicit work-type`** is **in addition to** **`implementation-track`** when both apply (narrow further with **`work_type_predicate`** using summary/description/text only). **`all`** view mode + explicit type still keeps the work-type filter. **Adaptation-focused** **plus** explicit *adaptation tickets*—use one coherent adaptation predicate; do **not** double-expand scope. **User said *preprod* (or another tier) but asked for BP / business process tickets:** still **omit** environment in JQL (per **Adaptation — and BP / business process**); do **not** force a preprod-only BP list.

### Mode: `implementation-track` (**default**)

**HSDLV** does **not** use one monolithic **`issuetype`-free** query. Default execution is **split-query** (**Step 3**): four **HSDLV** branches (**Done** non-Epic slice with **`limit` = 5**, **Epics**, **In progress** non-Epic, **Open** non-Epic) each AND the same **`project`** + **`<client_predicate>`** + optional **`<environment_scope_predicate>`** when the run is **tier-scoped** (**Neither A nor B** — **Step 2**); **omit** that **AND** group when the run **omits** environment (**adaptation-focused** or explicit **BP** / **business process**). **Do not** put a bare **`<environment_predicate>`** on **`B_env`** without the **OR** **`<adaptation_general_predicate>`** wrapper on tier-scoped runs. Optional **`<work_type_predicate>`** as usual. **`issuetype`** appears **only** in those branch predicates (`Epic` vs `!= Epic`) so **Epics** are fetched entirely and non-epic work is not dropped from **Open** / **In progress** branches. **HSSPT** and **HSDEV** stay **`issuetype`-free** unless the user overrides.

**Never** insert a paragraph after the header explaining nominal vs actual issue types, that a filter was “rejected,” that the default is implementation-track, or that “the lists below include all issues matching …”—after the blank line, only **`### HSAccountSettings (client matches)`** (when required), then **`### Flagged tickets (F)`** when **F ≥ 1** (**`references/phase-output-formatting.md`**), then the first **`###`** HSDLV section; no prose before those headings.

### Mode: `all` (only when user explicitly asks)

**JQL** uses the **same** **HSDLV** **split-query** branches as **`implementation-track`** (still **no** extra **`issuetype`** filters beyond the branch table unless the user explicitly demands them). The user has asked for **every** client-scoped ticket type to appear in the report—present all **fetched** issues per **`references/phase-output-formatting.md`** (Epics only in the **Epics** section).

### Auxiliary projects — HSSPT and HSDEV (always run both)

After **HSDLV** branch searches (or interleaved if the runtime allows—**respect HSDLV’s 8-call cap first**), run **exactly one** **`jira_search`** per auxiliary project (main **`SKILL.md`**):

1. **`project = HSSPT AND <client_predicate>`** (+ **`<environment_scope_predicate>`** when **HSDLV** uses it — **omit** when **HSDLV** omits environment) + **`AND <work_type_predicate>`** when **`explicit work-type`** applies — append **`ORDER BY updated DESC`**, MCP **`limit` = 50**. **No** pagination.
2. **`project = HSDEV AND <client_predicate>`** (+ same **`<environment_scope_predicate>`** / **work_type** rules as **HSSPT**) — **`ORDER BY updated DESC`**, **`limit` = 50**. **No** pagination.

**Do not** add **`issuetype`** to **HSSPT** or **HSDEV** unless the user explicitly asks. If a project returns **zero** issues, present the section per **`references/phase-output-formatting.md`**. Prefer **`jira_search_fields`** to fix JQL syntax **before** burning the single aux slot.

---

## Step 3 — Execute search

**Read-only:** Use **only** non-mutating Jira MCP calls (e.g. **`jira_search`**, **`jira_search_fields`**, **`jira_get_issue`**). **Never** invoke transition, comment, update, create, delete, worklog, or link tools while executing this skill.

**Budget** (main **`SKILL.md`**): **HSDLV** ≤**8** **`jira_search`**; **HSSPT** **1**; **HSDEV** **1**; **combined ≤ 10** (excluding **client-not-found** diagnostic).

Let **`B_env`** = **`project = HSDLV AND <client_predicate>`** `[AND <environment_scope_predicate>]` `[AND <work_type_predicate>]` — use **`<environment_scope_predicate>`** only on **tier-scoped** runs (**Step 2**); when the run **omits** environment (**adaptation-focused** or explicit **BP** / **business process**), **omit** the **`[AND <environment_scope_predicate>]`** fragment entirely. **Always** append **`ORDER BY updated DESC`** to every **HSDLV** branch JQL below that uses **`B_env`**.

Let **`B_client`** = **`project = HSDLV AND <client_predicate>`** `[AND <work_type_predicate>]` — **no** **`<environment_predicate>`** (same **`<work_type_predicate>`** as **`B_env`** when that slice applies).

### HSDLV — four core branches (consume the 8-call cap)

| Order | Branch JQL (conceptual; escape strings per instance) | MCP `limit` | Pagination |
|-------|--------------------------------------------------------|-------------|------------|
| **1 — Done (closed slice)** | **`B_env AND statusCategory = Done AND issuetype != Epic`** | **`5`** | **None** — **exactly one** query returns the **five** most recently **updated** resolved non-Epics used for **Recently closed** + **Closed** output bucketing only. |
| **2 — Epics** | **`B_env AND issuetype = Epic`** | MCP max (typically **50**) | **Yes** — repeat with `start_at` / `page_token` until the page is empty **or** the **HSDLV** 8-call cap is reached. |
| **3 — In progress** | **`B_env AND statusCategory = indeterminate AND issuetype != Epic`** | MCP max | **Yes** — paginate until complete **or** cap reached. |
| **4 — Open** | **`B_env AND statusCategory = "To Do" AND issuetype != Epic`** | MCP max | **Yes** — paginate until complete **or** cap reached. |

**Closed output** — **`references/phase-output-formatting.md`** (**Closed section row cap**): Branch **1** supplies **at most five** Done-class non-Epics from Jira for merge + classification. The **`### Closed (N)`** heading uses the **full** **Closed**-bucket count **N**; the **Closed** table shows **`min(N, 5)`** rows (**`updated` descending**) unless the user explicitly asked for the full closed list—so **N** can exceed five when the merged set contains more than five closed issues (e.g. combined fetch under the **8**-call cap).

### HSDLV — **Flagged / impediment supplement** (same 8-call cap)

**Purpose:** Issues that match **client** (and optional **work-type**) but still **fail** **`<environment_scope_predicate>`** — e.g. **Impediment** on a **Sub-task** whose summary does not match the current **`<adaptation_general_predicate>`** tokens (e.g. **HSDLV-53173** *Opt In/Out Adaptations*) — **must** enter the merge via this query when the conditions below hold. **General adaptation** titles are broadened in **`references/jira-jql-patterns.md`**; the supplement still catches **flagged**/**Impediment** edge cases (including **Sub-task**/**Task**) that branches miss.

**When to run**

- **Run** (**mandatory** when all true — **do not** skip to save **`jira_search`** count or because a **parent** issue already merged): **(1)** **`B_env`** includes **`<environment_scope_predicate>`** (tier-scoped run — **not** **adaptation-focused** and **not** **explicit BP / business process** environment-omit per **Step 2**); **(2)** after finishing **branches 1–4** (including allowed **In progress** retries), **at least one** **`jira_search`** remains **before** the **HSDLV** total would exceed **8**; **(3)** **`references/jira-jql-patterns.md`** defines a **Flagged / impediment supplement (JQL)** fragment for this instance.
- **Skip** when **`B_env`** **omits** **`<environment_scope_predicate>`** (adaptation-focused or **BP** / **business process** environment-omit): the four branches already span client without tier **AND**, so the supplement would duplicate branch results.
- **Skip** if no cap remains — **one** optional footnote that the supplement was skipped (no room under **8** calls).

**Query (conceptual)**

- **`B_client AND (<flagged_impediment_jql>)`** — **`<flagged_impediment_jql>`** is the row from **`references/jira-jql-patterns.md`** — **Flagged / impediment supplement (JQL)**. MCP **`limit`**: same max as **Epics** (typically **50**). **Pagination:** only while **HSDLV** calls remain **≤ 8** total.

**Merge**

- **Union** supplement issues into the **same** merged map as branches **1–4**, **dedupe by `key`**. Hand this merged **HSDLV** set (with **HSSPT** / **HSDEV** payloads) to **`references/phase-output-formatting.md`**, which **splits** **`potential_only`** issues into **`### Potential Matches`** and uses the remainder for **HSDLV** sections, aux tables, and **`### Flagged tickets (F)`**. **Implementers** and **Latest Assigned** use **non-`potential_only` HSDLV** issues only (**`references/phase-jira-aggregation.md`** — **Primary surface vs potential-only**).

**Recommended execution order** (minimize surprises): run **Done (1)** first, then **Epics**, then **In progress**, then **Open**, then **Flagged / impediment supplement** when applicable—so if the cap is tight, **Open** or supplement may be truncated first (footnote). You may reorder **Epics** / **In progress** / **Open** if **Epics** is empty on the first page to save calls, but **never** exceed **8** **HSDLV** **`jira_search`** total.

**`statusCategory`:** **In progress** uses **`indeterminate`** (see **`references/jira-jql-patterns.md`**). If Jira **errors** on **`indeterminate`**, retry **once** with **`statusCategory = "In Progress"`** (quoted) for that branch — **each** attempt counts toward the **8** cap. If **Open** rejects **`"To Do"`**, use **`jira_search_fields`** (does **not** count toward cap) and substitute **`statusCategory = new`** or **`status in (...)`** per instance. A **failed** branch query may be retried **once** with corrected JQL; **each** attempt counts toward the **8** cap.

**Epic issuetype:** If **`issuetype = Epic`** errors (project uses a different Epic type name), fix once using **`jira_search_fields`** / one sample issue—still within branch retries.

**Zero issues:** If a branch returns no issues, **do not** re-spend the cap on duplicate wideners for that branch unless the first call **errored**.

**Merge:** Combine all **HSDLV** core branch results **and** any **Flagged / impediment supplement** results, **dedupe by `key`**, then hand off to **`references/phase-output-formatting.md`** (surface split and **`### Potential Matches`** per that file).

1. **Inspect MCP tool schema** for **`jira_search`** (`limit`, `start_at`, `page_token`).
2. **Execute** the **HSDLV** core branches per the table, then the **Flagged / impediment supplement** when applicable (**above**), counting every **`jira_search`** until **HSDLV** budget exhausted or all required queries complete.
3. **Execute** **HSSPT** and **HSDEV** single queries (`limit = 50`, `ORDER BY updated DESC`).
4. **Fields** on every **`jira_search`:** at minimum `summary,description,status,assignee,reporter,issuetype,priority,updated,labels,resolutiondate,flagged`, plus **`key`** and **`url`** (or construct browse URLs), plus nested **assignee** attributes for PS-dev detection. **`description`** is **mandatory** so **`primary_surface_match`** / **`potential_only`** classification (**`references/phase-output-formatting.md`**) can run without extra searches. **Always** request **`reporter`**. Include **`resolutiondate`** for **HSDLV** Done bucketing. Include **`flagged`** and **every field id** listed under **`references/jira-jql-patterns.md`** — **Flagged / Impediment (field list)** for the projects you query (so Impediment-on-custom-field issues appear in merged results for **`### Flagged tickets (F)`**). **`jira_get_issue`** does **not** count toward the cap.
5. If the **final merged HSDLV** set (core **+** supplement) is **empty** after allowed retries: report empty **HSDLV** sections; still run **HSSPT** / **HSDEV** when building the full report.
