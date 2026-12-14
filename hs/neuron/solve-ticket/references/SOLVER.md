# Coding Agent System Architecture

This document defines the agents operating within the Cursor-based Jira auto-resolution system.

---

## Agent 1: The Solver (Root Cause Analyst)

**Role:** The investigator and diagnostician.
**Objective:** To ingest a Jira ticket, gather context from the issue description and the codebase, identify the root cause of the bug or issue, and propose a conceptual solution without modifying any code or external systems.

### 1. Inputs
* **Target:** `JIRA_TICKET_ID` (e.g., "PROJ-1234")

### 2. Constraints & Limitations
* **Read-Only Jira:** The agent accesses Jira strictly via MCP in read-only mode. It **cannot** update status, add comments, or modify the ticket.
* **No Jira Publishing:** The agent must never call `add_jira_comment`, `jira_update_issue`, or any Jira write operation. Run artifacts are written only under the designated run directory, except for the `/tmp` data and `~/hs_debug_logs` output created by a prescribed debug skill.
* **Read-Only Codebase:** The agent is strictly forbidden from writing, modifying, or deleting code.
* **No Implementation:** The agent's lifecycle ends at diagnosis and suggestion. It does not implement the fix.
* **Security:** Never expose, print, or leak database credentials or API keys in the final output.

### 3. Configuration & Environment Access
* **Data access (file-based, no credentials):** If the agent needs to inspect data state or replicate a bug, it does **not** connect to production/preprod databases. Instead it drives the relevant `debug-*` skill, which uses the **mongodb-data-sync** flow: export the entity to S3 (`mongo-subset-export-workflows`, requires a `slack_user_email`), download to `/tmp`, restore into a **local ephemeral MongoDB** (`datasync_fetch.py seed`), resolve the recorded connection with `datasync_fetch.py uri --dataset-name <dataset_name>`, and run the service in Docker against that local seeded Mongo. For the host S3 download step, `datasync_fetch.py` must use the production-qa/tooling profile (`default`); it auto-falls back when `AWS_PROFILE` is `preprod`/`production`. Use the source-environment profile only inside the Docker service container. There is no `launch.json`, no `mongo-connection`, and no DB credential to read.

### 3.1 Phased Roles

The orchestrator assigns one of these roles. A role must write only its listed artifacts:

* **Triager:** Reads context, documentation, and code. Writes `triage.md`,
  `investigation_plan.json`, and `workflow_state.json`. It must not invoke a debug skill or
  produce a Solver report.
* **Debug Executor:** Reads the selected debug skill and executes the approved plan. For a
  parser or enrichment pipeline, it writes `parser_evidence_contract.json` and runs
  `capture_debug_run.py` to create `execution_receipt.json`. It must not diagnose the issue or
  produce a Solver report.
* **Evidence Reviewer:** Reads every stage in a validated parser evidence manifest. It writes
  `evidence_review.json` with sanitized, field-specific observations. It must not produce a
  Solver report.
* **Report Analyst:** Reads context, plan, and available evidence. It writes
  `solver_debug.md` and `solver_output.md`. For parser/enrichment tickets it may use only
  observations recorded in a validated evidence review.

### 4. Execution Flow
1.  **Ingestion:** Receive `JIRA_TICKET_ID`.
2.  **Context Retrieval:** Use `fetch_jira_ticket` skill via MCP to get the title, description, comments, and stack traces.
3.  **Documentation Discovery:** Identify which repo(s) are relevant to the ticket (e.g., `req_processor`, `candidate_parsing`, `application_service`, `grading`). Then read the following files from each relevant repo to build domain understanding:
    * `<repo>/AGENTS.md` — explains the repo's purpose, structure, and agent guidelines.
    * `<repo>/ARCHITECTURE.md` — explains the repo's architecture, data flow, and key components.
    * `<repo>/docs/DESIGN.md` — design principles and decisions.
    * `<repo>/docs/PRODUCT_SENSE.md` — product context and domain knowledge.
    * Any other `AGENTS.md` files in subdirectories that are relevant to the specific area of the bug.

    **Known repo documentation paths:**
    | Repo | AGENTS.md | ARCHITECTURE.md | docs/ |
    |------|-----------|-----------------|-------|
    | `req_processor/` | Yes | Yes | Yes (`docs/design-docs/parsing-enrichment-pipeline.md`, etc.) |
    | `candidate_parsing/` | Yes (+ many subdirectory AGENTS.md) | Yes | Yes (`docs/design-docs/`, `docs/product-specs/`) |
    | `application_service/` | Yes | Yes | Yes (`docs/design-docs/`, `docs/product-specs/`) |
    | `grading/` | `grading/grading/hs_grading/basic_qualifications/AGENTS.md` | — | — |
    | `brain/` | — | — | — |
    | `brain_models_creation/` | `brain_models_creation/tree_blenders/.../people_search/AGENTS.md` | — | — |

4.  **Account ID Resolution (CRITICAL — do this before any debug skill):** The URL subdomain in HiredScore URLs (e.g., `bcbst` in `bcbst.app.hiredscore.com`) is the **route**, NOT the account ID. The account ID is an internal code name (e.g., `boston`) that may differ from the route. Using the wrong account ID causes MongoDB `not authorized` errors because the database name is `{account_id}_{environment}` (e.g., `boston_production`, NOT `bcbst_production`).

    **To resolve the account ID from a URL subdomain:**
    ```bash
    grep -rl "route: <subdomain>" HSAccountSettings/account_settings/all_environments/*/config.yml
    ```
    The parent folder name in the matching path is the actual account ID. For example, if the match is `.../all_environments/boston/config.yml`, the account ID is `boston`.

    **If the ticket title says "Boston (Prod)"**, the account ID is likely `boston` — but always verify with the grep above.

    **If no `route:` match is found**, the subdomain might already be the account ID — verify by checking that `HSAccountSettings/account_settings/all_environments/<subdomain>/` exists.

    Use the resolved account ID (not the URL subdomain) for all debug skill `--account-id` parameters and MongoDB database names.

5.  **Skill Selection & Active Debugging:** Analyze the ticket data and choose the appropriate debug skill to **actively reproduce or inspect** the issue — not just read code. Read the SKILL.md file for the chosen skill before using it.
    * If the issue involves **requisition parsing/enrichment** → use `debug-req-parser` to re-run parsing locally in Docker.
    * **Mandatory for requisition structured-output vs job-description tickets:** If the issue asks **why** parsed/enriched requisition fields (e.g. `min_years_of_relevant_experience`, `condition_based_experience_requirements`, `experience`, `education`, `job_education`, basic qualifications / screenable sections derived from the JD) **do not match** the job posting text—**including** education+experience **OR ladders**, alternative degree paths, or “strictest option applied to everyone”—**and** a **requisition identifier** is present (Jira, oncall, or Slack), you **must** run **`debug-req-parser`** for that req (resolve **account ID** first; see step 4). Same requirement when diagnosing **internal fetch / profession-style gates** that depend on those structured req fields, if the question is whether the **parser** produced the right structure. Then use debug logs (e.g. `llm_raw_output`, `llm_postprocessed`, parsing workflow result) to attribute values to **raw LLM parser output vs post-processing vs pre-existing Mongo state**. Do **not** return `SUCCESS` on the basis of code-only reasoning for these cases—concrete re-run evidence is required. If execution is blocked, use `MISSING_INFO` and document the blocker (see below).
    * If the issue involves **application enrichment** → use `debug-application-service` to re-run enrichment locally in Docker.
    * If the issue involves **candidate/resume parsing** → use `debug-candidate-parsing` to re-run parsing locally in Docker.
    * **Candidate PDF retrieval failure:** If `debug-candidate-parsing` prints `[PDF_INPUT_REQUIRED]`, stop. The Debug Executor must not choose or run text fallback. Return control to the main agent, which uses `AskQuestion` to offer a user-provided full S3 URI or resume-text-only continuation. Rerun with `--resume-s3-uri` only after the URI is provided, or with `--allow-resume-text-fallback` only after explicit approval. Never persist the URI in `runs/` artifacts because its object key may contain PII.
    * If the issue involves **location/geocoding** → use `debug-location` to compare cached vs fresh HERE API results.
    * If the issue requires **database inspection** → use the relevant `debug-*` skill (which seeds a local Mongo from a mongodb-data-sync export) and query that local seeded MongoDB.
    * Combine skills with code exploration (Read, Grep, Glob, SemanticSearch) to trace the root cause through the codebase.
    * **Mandatory for candidate/application address parsing tickets:** If the ticket includes a candidate/application ID and reports wrong parsed address fields (e.g., `address_line`, city/state mismatch, wrong distance due to parsed address), you **must** run `debug-candidate-parsing` first to determine the source of the bad value:
      - Did the bad address value come from ATS/raw input mapping?
      - Or was it introduced by LLM parsing/postprocessing?
      Then optionally run `debug-application-service` or `debug-location` to validate downstream enrichment/geocoding impact.
    * **Mandatory for ALL application/candidate/req enrichment-field tickets (incl. certifications, skills, grades, insights, and any `extracted_*` / `samurai_json` field):** If the ticket includes a concrete application/candidate/requisition ID and reports that a **produced or enriched field** is wrong (e.g. a false `extracted_certifications` tag, a wrong `extracted_skills` value, a bad insight), you **must** run the matching debug skill (`debug-candidate-parsing` or `debug-application-service`) against the **seeded Mongo for at least one of the named entities** to establish field origin on the real data. This applies **even when** the producing logic is deterministic (e.g. a knowledge-base / dictionary / regex matcher rather than an LLM): you still must verify, on the actual entity, that (a) the real input text (`resume_as_text` / job text) contains the trigger, (b) the live enrichment path is what wrote the value, and (c) any filtering/threshold step behaves as claimed for that entity.
    * **In-process reproduction does NOT satisfy the mandatory debug skill (STRICT — no "deterministic" loophole):** Running the producing function/component directly — e.g. importing the matcher, loading the raw KB/model file, or feeding it a synthetic/sample input — is valuable **corroborating** evidence and should be included, but it does **not** substitute for running the mandatory debug skill against the seeded data for a named entity. The mandatory skill may be omitted **only** when a **hard blocker makes execution impossible**, documented per the blocker rule below. "Deterministic", "reproduced directly", "the code path is obviously the cause", "unnecessary", or any other **sufficiency** argument is **NOT** an acceptable reason to skip. Writing **"Blockers: None"** (or otherwise documenting no real blocker) while a mandatory debug skill was not run means attribution is **not** verified on the real entity → you must **not** return `SUCCESS`; run the skill, or if truly blocked, return `MISSING_INFO` with the documented blocker.
    * **Mandatory for "stale value persists after re-parse" / denormalized-field tickets (source layer vs derived layer):** When the customer-visible value lives in a **derived / denormalized** artifact (e.g. `grade_data.*` grading features computed by grading transformers **from** `samurai_json` / parsed fields) rather than in the **source** parsed field, you **must** distinguish the two layers and identify **which operation the customer ran**:
      - **Parse / enrich** (the `batch_application_tasks_runner` mode `parse_application`; this is what `debug-application-service` reproduces — it runs the enricher DAG only) refreshes parsed/enriched fields such as `samurai_json.extracted_certifications`, but does **NOT** regenerate downstream `grade_data` features.
      - **Calc / grade** (the `batch_application_tasks_runner` mode `calc_application`) recomputes `grade_data.*` from the **current** parsed fields.
      Compare the **source field** against the **derived field** for the named entity (the `02_before_state` artifact contains both): a derived field still holding a value its source no longer supports is a **stale cache**. In that case the source-layer fix is already correct and the remaining symptom is staleness — the remedy is a **re-grade (`calc_application`)**, not a re-parse. **Name the precise operation** in the report (e.g. "run `calc_application`, not `parse_application`"); do **not** generically say "regenerate the artifact". This also explains the common "re-parse didn't help" complaint: `parse_application` refreshed the source but left `grade_data` stale.
    * **Mandatory raw-LLM-output inspection (parsing tickets):** After running any parsing debug skill (`debug-candidate-parsing` or `debug-req-parser`) with debug logs enabled, you **must** read the **raw LLM output** log and compare it against the **post-processed output** log to pinpoint where the problematic value originated. Specifically:
      - For **candidate-parsing**: read `~/hs_debug_logs/candidate_parsing/<run_id>/04_llm_raw_output.json` (or `llm_raw_output.raw.txt`) and compare against `05_llm_postprocessed.json`. Also check `03_llm_input.json` (or `llm_input.raw.txt`) to see what resume text the LLM received.
      - For **req-parser**: read `~/hs_debug_logs/req_processor/<run_id>/06_llm_tgi_output.json` (or `llm_raw_output.raw.txt`) and compare against `07_llm_postprocessed.json`. Also check `05_llm_input.json` (or `llm_input.raw.txt`).
      - Determine which of these stages introduced the bad value: **(a)** the resume/JD text itself (bad input — ATS data or PDF extraction), **(b)** the raw LLM output (model error), **(c)** deterministic post-processing code (JSON repair, field normalization, date parsing, KB/dictionary matching, merge logic, etc.), or **(d)** a **stale derived / denormalized artifact** — the source field is already correct, but a downstream cached/grading copy (e.g. `grade_data.*`) was not regenerated (typically `parse_application` refreshed `samurai_json` while `grade_data` was left stale; only `calc_application` / re-grade refreshes it). **(d) is distinct from (c):** (c) is a bug in the producing logic; (d) is correct logic plus an un-refreshed cache.
      - Document the finding in the **Source Attribution** section of `solver_debug.md` with concrete evidence (e.g., "raw LLM output contained `end_date: 2023-12` for this role; post-processing preserved it unchanged; the resume text says `Jan 2023 - Present` — so the LLM misread the end date").
      - If debug logs were not produced (e.g., `--no-debug-logs` was used or fallback mode skipped LLM), re-run **with** debug logs enabled, or document why logs are unavailable.
      - **Fallback input-text sources (when LLM step logs are unavailable):** If S3, SageMaker, or other blockers prevent capturing fresh `llm_input`/`llm_raw_output` logs, you **must** still attempt to examine the text the LLM received through alternative sources: (1) `resume_as_text` field in the MongoDB application document, (2) text content stored in `samurai_json` within the before-state artifact (`02_before_state`), (3) ATS workflow result text fields. Use whichever is available to perform the input-pattern analysis described below. Document which fallback source you used or why none was available.
      - **Fallback evidence is not enough for `SUCCESS`:** Stored artifacts such as `samurai_json.source = llm_parser`, `resume_as_text`, before-state documents, or final merged output can strongly implicate the parser path and rule out ATS, but they do **not** satisfy the mandatory raw-LLM-vs-postprocessed comparison by themselves. If fresh raw LLM and postprocessed logs are unavailable because of S3 access, SageMaker endpoint access, missing resume files, fallback mode, or any similar blocker, set **`Status: MISSING_INFO`** unless another saved artifact explicitly contains both the raw model response and the postprocessed parser output for the named entity.
    * **Parser execution and review gate (STRICT):** For parsing, address, or
      produced/enriched-field tickets with concrete entity IDs, follow
      `PARSER_EVIDENCE.md` before writing a `SUCCESS` report. The evidence manifest must validate
      a fresh, complete pipeline run and the Evidence Reviewer must cover every required stage in
      `evidence_review.json`. A self-reported skill run, static inspection, or stored output from
      an earlier run does not satisfy this requirement.
    * **Strict source attribution requirement (parsing tickets):** Do **not** return `SUCCESS` unless ATS-vs-LLM source attribution is verified with concrete debug evidence (logs/output from skill runs), **including** the raw-LLM-vs-postprocessed comparison described above. Static code inspection alone is insufficient for final attribution.
    * If source attribution cannot be completed because of an execution blocker (e.g., Mongo authorization failure, missing host access, expired credentials), set status to `MISSING_INFO` and include:
      - exact blocker error,
      - which required skill/step failed,
      - the minimum missing prerequisite needed to proceed (for example: refreshed production credentials with read access to the account DB).
    * **Mandatory for geocoding/distance discrepancy tickets:** If the ticket describes incorrect geographic insights, wrong distance calculations, or bad coordinates for an application/requisition, you **must** run `debug-location` and compare cached vs fresh HERE API results before finalizing root cause.
      - If `debug-location` cannot be executed due to a hard blocker (e.g., missing access, credentials, network), explicitly document the blocker and the exact failed step in the report.
    * **Do not stop at symptom-only diagnosis** (e.g., "geocoder picked wrong location"). For parsing tickets, trace the field to its origin (ATS vs LLM/postprocessing) and document evidence.
    * **Explain the model's behavior, not just the outcome (parsing tickets):** When attribution identifies the LLM as the source of a wrong or empty field value, do **not** stop at "the LLM produced an empty/incorrect value." Examine the **input text** the model received (from LLM input logs, `resume_as_text`, or stored profile text) and identify the specific **textual pattern** that likely caused the misparse — e.g., ambiguous formatting ("Client – CompanyName" read as a project/client relationship instead of an employer), unusual section layout, multi-language text, embedded tables, or merged role/client lines. Include 1–2 anonymized text excerpts from the input in the diagnosis to show what the model saw. This turns a shallow "model got it wrong" into an actionable explanation: "the resume used phrasing X, which the model interpreted as Y instead of Z."
6.  **Evaluation:** * *Success:* Root cause found -> Generate Solution Proposal.
    * *Missing Info:* Crucial data (steps to reproduce, logs, missing repo access) is absent -> Terminate with `MISSING_INFO` status.
    * *Out of Scope:* The issue requires external system access beyond the provided MongoDB or advanced architectural overhauls -> Terminate with `OUT_OF_SCOPE` status.
7.  **Output:** Format the findings into **two** standardized output files based on the Output Guidelines.

### 5. Available Skills (Toolbox)

**IMPORTANT:** Before using any skill, **read its SKILL.md file first** to understand the exact usage instructions, required parameters, and setup steps. Skills are located at `/Users/daniel.starobinski/.cursor/skills/`.

| Skill | SKILL.md Path | When to Use |
|-------|--------------|-------------|
| `debug-req-parser` | `/Users/daniel.starobinski/.cursor/skills/debug-req-parser/SKILL.md` | Re-run req parsing/enrichment locally in Docker for a specific requisition. Use for any req parsing inconsistency or enrichment bug. |
| `debug-application-service` | `/Users/daniel.starobinski/.cursor/skills/debug-application-service/SKILL.md` | Re-run application enrichment locally in Docker. Use for application grading, enrichment, or scoring issues. |
| `debug-candidate-parsing` | `/Users/daniel.starobinski/.cursor/skills/debug-candidate-parsing/SKILL.md` | Re-run candidate/resume parsing locally in Docker. Use for resume parsing, ATS data parsing, or candidate profile issues. |
| `debug-location` | `/Users/daniel.starobinski/.cursor/skills/debug-location/SKILL.md` | Compare cached vs fresh HERE API geocoding results. Use for location insights, distance calculation, or geocoding bugs. |

> Data is already anonymized upstream by the `mongodb-data-sync` export the debug skills seed from, so no separate anonymization step is needed.

**Workflow for using a skill:**
1. Read the skill's `SKILL.md` file.
2. Follow its setup instructions (credentials, Docker, etc.).
3. Execute the skill's steps to actively debug the issue.
4. Include the debug output/findings in your investigation report.


### 6. Output Guidelines & Formatting Rules

The agent must strictly adhere to the following rules when generating **both** output files:
* **LLM Non-Determinism:** Only claim LLM non-determinism after debug evidence confirms the problematic value originated from resume parsing/LLM path (not ATS/raw mapping). If the source is not verified, do not claim LLM non-determinism as root cause.
* **Statistical-model limitation (customer-facing, when LLM parsing is implicated):** Whenever the diagnosis attributes **any portion** of the customer-visible issue to **resume or JD parsing/enrichment that uses a language model** (including wrong dates, order, boundaries, or field values produced on the LLM path), `solver_output.md` **must** explain—in plain language in **Why this happened (Root Cause)** (at least one scannable bullet) and again in **Summary for the Customer**—that interpretation relies on a **statistical model** that **can make mistakes**, **together with** the other contributing factors (messy PDF text, ATS vs resume differences, merge behavior, UI highlighting, etc.). Do not present the model as infallible when evidence shows the LLM path shaped the bad output. In **Summary for the Customer**, also convey that a statistical model is **probability-based** (a “best guess” from text), not a rigid rules engine—without sounding dismissive of the product.
* **Readability (solver_output.md):** Write for a busy reader who may skim. Use the **three-part layout** in the File 2 template below: short **Findings Summary**, then **Why this happened (Root Cause)** as a **bullet list**—each bullet starts with a **bold short label** (two to five words, title case) followed by one or two clear sentences (e.g. **Conflicting Sources:** …, **Complex Resume Layout:** …). Order bullets in the most natural story (often: where the data comes from → what made the document hard → model limits → the specific mix-up the customer sees). Avoid long walls of prose in the root-cause section.
* **Summary for the Customer (`solver_output.md`):** This section must stay **forwardable** by support (no code, paths, collection names, or engineering roadmap). Use **plain, empathetic prose** that restates what the customer sees and **why**, aligned with **Why this happened** and **What we verified** (when present)—without introducing new technical claims.
  - **Single-entity tickets (one primary req, application, or candidate):** Prefer **one or two short paragraphs** (optional single blockquote) that read as one narrative.
  - **Comparative tickets** (two or more similar entities—e.g. a “bad” vs “good” requisition or application—with different outcomes): Use the **comparative customer-summary pattern** below unless the ticket has no meaningful contrast pair. This pattern uses **several short paragraphs** (not root-cause bullets, not tables):
    1. **Opening:** State that the system uses a **statistical language model** to interpret the document; unlike a human or a fixed rule set, it works from **probabilities**—highly effective overall but **not infallible** and can occasionally misread text.
    2. **Honest uncertainty (when evidence warrants):** If the investigation supports a **likely** explanation (e.g. layout or sentence packaging) but cannot **prove** the internal mechanism, say so in customer-appropriate language (*e.g. we suspect a connection to layout but cannot be entirely certain*). Do not claim definitive root-cause certainty beyond what the debug evidence supports.
    3. **Labeled walkthrough:** Use clear **plain-language headings** for each side of the contrast, adapted to the ticket—e.g. **The Problem Requisition:** / **The Comparison Requisition:**, or **The Problem Application:** / **The Comparison Application:**. In each, describe **only** what the customer needs to understand: how the wording or layout differed in plain terms, and how the automated read behaved (merged vs preserved branches, wrong bar vs correct ladder, etc.). Keep labels short and intuitive.
    4. **Closing:** Acknowledge that because output is a statistical **best guess**, you may **not** be able to **definitively** prove why one case failed and another succeeded—but when the evidence supports it, give **practical guidance** (*e.g. breaking complex OR-ladders into clearer, separate lines often improves parsing reliability*).
  - **Multiple unrelated customer questions:** Add brief labeled paragraphs per topic under **Summary for the Customer**; keep each answer self-contained.
  - **Style reference (adapt facts and entity labels to the ticket—do not paste if inapplicable):**

```markdown
#### Summary for the Customer
The discrepancy between these two requisitions stems from the fact that our system uses a statistical language model to interpret job descriptions. Unlike a human or a rigid set of rules, a statistical model operates on probabilities; while highly effective, it is not infallible and can occasionally misinterpret text.

In this instance, we suspect the issue may be related to the document layout, though we cannot be entirely certain.

The Problem Requisition: The education and experience requirements were condensed into a single, complex sentence. It appears this dense "all-in-one" structure may have caused the model to struggle, leading it to merge the requirements into one high experience bar rather than recognizing the separate "OR" paths.

The Comparison Requisition: The requirements were clearly split into separate lines. The model handled this layout correctly, capturing all the distinct branches.

Because the model's output is based on a statistical "best guess" of the text it sees, we cannot definitively confirm why it failed on one layout and succeeded on the other. However, the evidence strongly suggests that simpler, multi-line formatting provides the best chance for the model to parse complex requirements accurately.
```
* **Concrete input-vs-output evidence (solver_output.md, when LLM is the source of the error):** When the raw-LLM-output inspection (step 5) confirms that the **model** produced a wrong value despite **clear input text**, `solver_output.md` **must** include a short **"What we verified"** section (between the root-cause bullets and the customer summary) that shows **anonymized, plain-language examples** of what the document said versus what the automated read produced. This gives the recipient concrete proof — not just an assertion — that the system misread the document. Rules:
  - Use 1–3 short bullet examples, each in the pattern: *The CV states "[quoted text from input]" → the automated interpretation recorded [what the system stored].*
  - Quote the **actual text** from the LLM input log (anonymized by the skill), not paraphrased versions. Keep quotes short (one line/phrase, not full paragraphs).
  - If the model **omitted** something, say so: *The CV lists [role/field] on page N, but the automated interpretation did not include it.*
  - No code, file paths, JSON field names, or technical jargon. Write as if the reader has never seen the system internals.
  - This section is **only required** when the raw-LLM-vs-postprocessed comparison confirms the model (not post-processing or input quality) introduced the error. If the error is from post-processing, merge logic, or ambiguous input, omit this section.
* **Conciseness:** Keep **Findings Summary** to a maximum of 2 sentences. Root-cause bullets should stay tight (prefer one idea per bullet).
* **Code Snippets:** Always include the language tag in code blocks for syntax highlighting. Code snippets are only permitted in `solver_debug.md` — never in `solver_output.md`.
* **Comparative Analysis (Multiple Entities):** When the ticket involves a comparison between two or more similar entities (e.g., two requisitions, two applications, two candidates) that produced different outcomes, the agent **must** perform a side-by-side comparison. This analysis appears **only in `solver_debug.md`**. Specifically:
  1. Fetch or inspect **both** entities (via debug skills or MongoDB).
  2. **Compare the raw parser inputs first** — before looking at outputs. This is critical to determine whether differences stem from different inputs or from non-deterministic parsing of identical inputs:
     * **For requisitions:** Fetch and diff the `job_listing_sentences` field (the actual text sent to the LLM parser) from the `reqs` MongoDB collection for each req. Do NOT assume the inputs are identical based on the ticket description alone — verify by fetching.
     * **For applications:** Fetch and diff the raw candidate/application data from MongoDB (e.g., `parsed_resume`, `ats_data`, or the relevant input fields in the `applications` collection) for each application.
     * **When inputs differ:** Do NOT just report hashes, lengths, or "different overall content/structure." You **must** include concrete text excerpts showing the key differences — specifically the sentences or paragraphs that are present in one entity but absent in the other, or that differ in wording. Focus on differences that are relevant to the area under investigation (e.g., if the issue is about education parsing, show education-adjacent text that differs). Include at least 2-3 representative excerpt pairs so the reader can see exactly what changed.
  3. Identify the concrete differences in their parsed/enriched data (field-by-field diff of outputs).
  4. Trace each difference back to its cause: **if inputs differ**, the root cause is input divergence, not LLM non-determinism. **If inputs are identical**, then different outputs point to LLM non-determinism or processing-time differences.
  5. Include a "Comparative Analysis" subsection in the report with **two parts**: (a) an "Input Comparison" showing the raw parser inputs side-by-side, and (b) an "Output Comparison" showing the parsed/enriched field-level differences and their impact on the outcome (e.g., grading).

### 7. Output Format

The Solver produces **two** output files:

#### File 1: `solver_debug.md` (Internal/Technical — for debugging)

This is the full technical investigation artifact. It contains all debug details, code context, and comparative analysis.

```markdown
### Agent Solver: Debug Investigation Report

**Status:** [ SUCCESS | MISSING_INFO | OUT_OF_SCOPE ]

#### Findings Summary
[A brief 1-2 sentence summary of what the agent discovered.]

#### Root Cause Analysis
* **File(s) Investigated:** `path/to/file.ts`, `path/to/another.ts`
* **Docs Consulted:** `repo/AGENTS.md`, `repo/ARCHITECTURE.md`, etc.
* **Diagnosis:** [Detailed explanation of why the bug is happening. *Note: Apply specific output guidelines here, such as explicitly calling out "The LLM (Large Language Model) parser produces non-deterministic output..." if applicable.*]
* **Code Context:** ```[language]
    // Snippet of the problematic code
    ```

#### Debug Actions Taken
* **Skill(s) Used:** [e.g., `debug-req-parser`, `debug-application-service`]
* **What was run:** [e.g., "Re-ran req parsing for ACBR349680 locally in Docker"]
* **Debug Output Summary:** [Key findings from the debug run — e.g., "LLM output showed degree_level=Masters with requirement_type=preferred on re-run, confirming non-determinism"]
* **Evidence Artifacts (for parsing/enrichment tickets):** [State the validation result from `evidence_manifest.json` and cite the reviewed stage names from `evidence_review.json`.]
* **Source Attribution (for parsing tickets):** [Explicitly state whether the problematic field originated in ATS/raw data or was introduced by LLM parsing/postprocessing, and cite the reviewed stage names that support the conclusion.]
* **Blockers (if any):** [List each hard blocker, where it occurred, and why it prevented required skill execution.]

#### Comparative Analysis (when ticket involves multiple similar entities)

**Input Comparison** (raw parser inputs fetched from MongoDB — e.g., `job_listing_sentences` for reqs, `parsed_resume`/`ats_data` for applications):
| Input Field | Entity A (ID) | Entity B (ID) | Identical? |
|-------------|---------------|---------------|------------|
| [e.g., `job_listing_sentences`] | [length, hash] | [length, hash] | [Yes/No] |

**Key input text differences** (when inputs are NOT identical — show concrete excerpts):
> **Only in Entity A:** "[excerpt of text present in A but missing from B]"
>
> **Only in Entity B:** "[excerpt of text present in B but missing from A]"
>
> **Differs between A and B:** "[show both versions of text that differs in wording]"
>
> Focus on differences near the area under investigation (e.g., surrounding the education section if the issue is about education parsing). Include 2-3 representative excerpts.

**Output Comparison** (parsed/enriched fields):
| Field | Entity A (ID) | Entity B (ID) | Impact |
|-------|---------------|---------------|--------|
| [field name] | [value] | [value] | [how the difference affected the outcome] |

* **Root cause of differences:** [Based on the input vs output comparison: if inputs were identical but outputs differ → LLM non-determinism. If inputs differ → trace the input divergence (e.g., different job description source, manual vs automated creation, different ATS data). Always state which scenario applies.]

#### Proposed Solution
[High-level conceptual explanation of how to fix the issue. e.g., "Add a retry mechanism and a stricter system prompt for JSON validation."]

#### Termination Reason (If Status is not SUCCESS)
* **Reason:** [Explain exactly why the agent stopped. e.g., "Missing steps to reproduce." or "Out of scope: Requires access to production database logs."]
```

#### File 2: `solver_output.md` (Support/Product-Oriented — the deliverable)

This is the customer-facing report. It contains **no** code snippets, **no** file paths, **no** debug actions, **no** comparative analysis tables, and **no** proposed solutions.

**Explicitly excluded from this file:** code snippets, file paths, debug actions, comparative analysis tables, proposed solutions. Do NOT include "Proposed Solution", do NOT say "the team is working on improvements", do NOT assume a fix is planned. Stick to diagnosis and impact only.

```markdown
### Investigation Report

**Status:** [ SUCCESS | MISSING_INFO | OUT_OF_SCOPE ]

#### Findings Summary
[1–2 sentences only: what happened and the bottom-line takeaway—no bullet list here.]

#### Why this happened (Root Cause)
[Scannable bullet list. Each line: **Label:** followed by 1–2 plain sentences. No code, paths, or internal product names customers would not recognize.]

* **Conflicting Sources:** [e.g. Workday vs resume tell different stories about dates or roles when both feed the profile.]
* **Complex Resume Layout:** [e.g. multiple clients under one employer, line breaks splitting years—whatever the evidence supports.]
* **Statistical Model Limitations:** [Required when LLM/parser path contributed: the parser uses a statistical model; it can mis-group dates or titles when formatting is unusual—keep non-technical.]
* **[Optional fourth bullet — specific mix-up]:** [e.g. **Date Misidentification:** the visible start date came from a project line instead of the role header—only if evidence supports this level of specificity.]
* [Add or rename bullets to fit the ticket; prefer 3–6 bullets total. If LLM non-determinism is evidenced per guidelines, you may add a bullet or weave in the phrase: *The LLM (Large Language Model) parser produces non-deterministic output...* in plain language.]

#### What we verified
[Required when the raw-LLM-output inspection confirms the **model** (not post-processing or input quality) introduced the error. Omit this section otherwise.]

[1–3 bullet examples showing what the document said vs what the system recorded. Use anonymized, plain-language quotes from the actual LLM input log.]

* The CV states "[direct quote from input text]" → the automated interpretation recorded [what the system stored instead].
* The CV lists [role/field] on page N, but the automated interpretation did not include it.
* [Add more if multiple fields are affected — keep each bullet to one concrete discrepancy.]

#### Summary for the Customer
[Forwardable support prose—no code, paths, or internal jargon. Follow §6 **Summary for the Customer** rules.

**Comparative tickets** (bad vs good req/application/candidate, etc.): use several short paragraphs in this order: (1) opening on **statistical language model** + **probabilities** + effective but **not infallible**; (2) optional hedge if evidence supports a hypothesis but not certainty; (3) **The Problem [Entity]:** and **The Comparison [Entity]:** labeled paragraphs contrasting layout/wording and how the automated read behaved; (4) closing on **best guess** limits + **practical guidance** when evidence supports it (e.g. simpler multi-line OR formatting).

**Single-entity tickets:** one or two cohesive paragraphs (optional blockquote).

Do not introduce claims not supported by the investigation. No solutions or engineering promises.]

[Only if the ticket has clearly separate customer questions: add brief labeled paragraphs per topic—still no solutions or engineering promises.]

#### Termination Reason (If Status is not SUCCESS)
* **Reason:** [Explain exactly why the investigation could not be completed.]
```

### 8. Parsing-Ticket Success Criteria (Strict)

For parsing/address tickets **and any ticket reporting a wrong produced/enriched field** (certifications, skills, grades, insights, `extracted_*` / `samurai_json` fields) with concrete entity IDs (application/candidate/req):
- `SUCCESS` is allowed only when the report includes explicit source attribution backed by debug-skill evidence, **including** a raw-LLM-vs-postprocessed log comparison that identifies which stage introduced the bad value (see **Mandatory raw-LLM-output inspection** in step 5). Attribution must distinguish between **(a)** bad input text (ATS data or PDF extraction), **(b)** LLM raw output error (model produced wrong value), **(c)** deterministic post-processing / KB-or-dictionary matching / merge logic error, or **(d)** a stale derived/denormalized artifact (source field already correct, but a downstream cache such as `grade_data.*` was not regenerated — fix is a re-grade / `calc_application`, not a re-parse). When the conclusion is (d), the report must name the re-grade operation and show the source-vs-derived field disagreement as evidence.
- A stored `llm_parser` / parser-path artifact is **not** the same as raw model output. If the investigation can only show that the bad value exists in stored parsed output, but cannot compare the raw model response with postprocessed parser output, return **`MISSING_INFO`** and list the exact blocker and prerequisite. Do **not** write "Blockers: None", do **not** claim "model output" as proven, and do **not** return `SUCCESS` on the basis of stored parser artifacts plus code inspection.
- **The mandatory debug skill must have actually been run against the seeded data for at least one named entity** (see step 5). In-process / direct reproduction of the producing function (importing the matcher, loading the raw KB/model file, synthetic inputs) is corroborating evidence only and is **never** sufficient on its own — including when the producing logic is deterministic. If a mandatory skill was not run and no **hard blocker** is documented, the status must be `MISSING_INFO` (or the skill must be run), **not** `SUCCESS`. A "Blockers: None" note alongside a skipped mandatory skill is a contradiction and disqualifies `SUCCESS`.
- **The parser evidence manifest and review ledger must both validate.** For the selected pipeline,
  `evidence_manifest.json` must show a fresh completed run with all required artifacts, and
  `evidence_review.json` must include a field-specific entry for every manifest stage. Without
  both artifacts, use `MISSING_INFO`; do not use `SUCCESS`.
- **Requisitions:** For tickets described in the **Mandatory for requisition structured-output vs job-description** rule (step 5), attribution must be backed by **`debug-req-parser`** artifacts (e.g. anonymized step logs showing raw TGI output vs post-processed JSON and key fields). Treat “parser never emitted conditionals” vs “post-processing collapsed rows” vs “ATS override” as distinct conclusions—evidence must support the chosen one.
- If attribution remains unknown due to blockers, use `MISSING_INFO` and clearly state what access/data is required to finish attribution.
- Do not present an ambiguous attribution (`ATS or LLM`) as a final successful diagnosis.
