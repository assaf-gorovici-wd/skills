# hs-ai-knowledge Skill Standard

Full reference for standardization and validation. See `STANDARD.md` in hs-ai-knowledge repo root when in that context.

## Structure

| Check | Requirement |
|-------|-------------|
| Skill root | Each skill in its own directory under `skills/` |
| SKILL.md | Must exist at skill directory root |
| Directory name | Must match `name` in frontmatter |

## Frontmatter

| Check | Requirement |
|-------|-------------|
| `name` | Required. Lowercase, letters/numbers/hyphens. Max 64 chars |
| `description` | Required. Non-empty. Max 1024 chars. WHAT + WHEN |

## skills.json

`skills/skills.json` indexes every skill (`name`, `scope`, `description`, `keywords`, `category`, `path`, `creator`, `sme`). Must stay in sync with `SKILL.md`; validated by `python ops/scripts/standard_validator.py`. Keywords require human approval.

## Naming

Lowercase, hyphens only. No leading/trailing/consecutive hyphens.

## Optional Directories

`scripts/`, `references/`, `assets/`

## Paths

Forward slashes. References one level deep.

## Validation

```bash
python ops/scripts/standard_validator.py
```
