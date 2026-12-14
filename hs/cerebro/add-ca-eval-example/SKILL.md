---
name: add-ca-eval-example
description: Add CA Skill-Selection Eval Examples. Use this skill when adding or editing examples in the CA skill-selection evaluation dataset.
---

# Add CA Skill-Selection Eval Examples

Use this skill when adding or editing examples in the CA skill-selection evaluation dataset.

Each example asserts that for a given agent state + user message, the CA agent (a) selects the correct skill and (b) calls the correct tools with correct arguments.

---

## How to add examples

**Read the dataset file first** to understand the existing patterns — states, helpers, pre-built sequences, and which list to add to:

```
src/brain_agents_service/evaluation/ca/create_ca_skill_selection_dataset.py
```

The file is self-documenting. It contains:
- Pre-built state fixtures (two fictional companies, A and B, with variants for missing fields)
- Helper functions for building expected tool call sequences
- Four list constants — one per prompt node — to append examples to
- Inline comments explaining the tuple format and arg conventions

After reading it you will know exactly which list to add to, which state to reuse or create, which skill to expect, and which tool call helpers to use.

**After editing**, recreate the LangSmith dataset:

```bash
pdm run python src/brain_agents_service/evaluation/ca/create_ca_skill_selection_dataset.py
```
