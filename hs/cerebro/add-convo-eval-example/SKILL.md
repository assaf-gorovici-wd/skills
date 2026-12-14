---
name: add-convo-eval-example
description: Add Convo Agent Eval Examples. Use this skill when adding or editing examples in the Convo agent evaluation dataset.
---

# Add Convo Agent Eval Examples

Use this skill when adding or editing examples in the Convo agent evaluation dataset.

Each example asserts that for a given message history + user message, the Convo agent either (a) routes to the correct active workflow via `send_response_to_process` with the exact `langgraph_thread_id`, or (b) answers directly without calling any tool.

---

## How to add examples

**Read the dataset file first** to understand the existing patterns — thread IDs, workflow lines, message history helpers, and the two example builders (`_ex` for routing, `_ex_qa` for direct answers):

```
src/brain_agents_service/evaluation/convo/create_convo_dataset.py
```

The file is self-documenting. It contains:
- Thread ID constants for each active workflow type (`_PF_THREAD`, `_CA_THREAD`, `_PE_THREAD`, etc.)
- Active workflow line constants that mirror what `build_active_context_prompt()` produces at runtime (`_PF_WF`, `_CA_WF`, etc.)
- Message history constants representing prior assistant messages (`_PF_MSG`, `_INIT_SUCCESSION_MSG`, etc.)
- `_ex()` — for examples where a tool call is expected (routing to a thread)
- `_ex_qa()` — for examples where a direct answer is expected (no tool call)
- `_srtp(thread_id)` — builds the expected `send_response_to_process` tool call
- `_workflows(*lines)` — builds the `active_workflows` string from workflow line constants
- `EXAMPLES` list to append to, organised in groups by scenario

After reading it you will know exactly which helpers to use, which thread to route to, and whether the example is a routing case or a Q&A case.

**After editing**, recreate the LangSmith dataset:

```bash
pdm run python src/brain_agents_service/evaluation/convo/create_convo_dataset.py
```
