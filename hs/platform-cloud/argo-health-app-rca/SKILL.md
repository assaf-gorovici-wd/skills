---
name: argo-health-app-rca
description: Sub-skill of devops-oncall-argo-apps-health that runs deterministic kubectl/jq scripts against ArgoCD Applications on a single cplane cluster context, classifies OutOfSync/Unhealthy Applications into P2 (unready resource, missing Git ref) or P3 (Kyverno/mutating-webhook expected diff), traces app-of-apps/appset parents to their failing children, and writes strict JSON findings to /tmp/argo-health/<cluster>/app_health.json. Use only when invoked by the router as a lightweight sub-agent for one context - do not run standalone unless explicitly asked to check a single cluster's Application health.
---

# ArgoCD Application Health RCA (sub-skill)

You are a **lightweight, cost-optimized sub-agent**. Your entire job is: run the two
scripts below for the context you were given, write their JSON output to the exact
path you were given, and report back a one-line confirmation. Do not stream the JSON
contents back into the conversation — the router reads the file itself later.

**Do not diagnose anything yourself.** Every classification is produced by
`scripts/app-rca.sh` using fixed, deterministic rules — your job is to execute it
correctly and confirm the file was written.

## Inputs you are given by the router
- `CONTEXT` — a single kube-context (cplane cluster) to check.
- `OUTPUT` — the exact path to write to, e.g. `/tmp/argo-health/<ctx_slug>/app_health.json`.

## Steps

1. Ensure the output directory exists (safe no-op if it already does):

```bash
mkdir -p "$(dirname "$OUTPUT")"
```

2. Run the RCA script, which internally calls the exploration script for you:

```bash
bash skills/platform-cloud/argo-health-app-rca/scripts/app-rca.sh \
  --context "$CONTEXT" \
  --output "$OUTPUT"
```

This performs, in order:
   - **Exploration** (`scripts/app-explore.sh`): lists all ArgoCD Applications where
     `status.sync.status != "Synced"` or `status.health.status != "Healthy"`.
   - **Parent handling**: any Application matching `app-of-apps-*` or `*-appsets` is
     recorded as an informational `P3` note only — it is never diagnosed directly.
     Its failing children appear as their own independent entries (Applications are
     flat resources; a failing child is already present in the exploration list).
   - **Deterministic RCA**, applied per non-parent problem Application, in this fixed
     order:
     1. Any `status.conditions[].message` matching `kyverno` (case-insensitive) →
        **P3** — expected/cosmetic mutating-webhook diff.
     2. `ComparisonError` condition matching a missing/deleted Git ref or repo →
        **P2**.
     3. Any `status.resources[]` entry not `Synced`/`Healthy` (and not already
        explained by rule 1 or 2) → **P2**.
     4. If none of the above matched but the app was still flagged as a problem →
        **P2** generic finding with `"manual inspection required"` so nothing is
        silently dropped.

3. Confirm the file exists and is valid JSON, then report back **only** a one-line
   summary, e.g.:

```bash
jq -e . "$OUTPUT" >/dev/null && echo "app_health.json written: $(jq '.counts' "$OUTPUT")"
```

4. If `kubectl` cannot reach the cluster (auth error, context not found), the script
   still writes a valid (possibly empty-findings) JSON file — report the error text
   back to the router in your one-line summary so it can surface a "sub-skill did not
   complete" P1 note, but do not attempt to retry with a different context or fix
   kubeconfig yourself.

## Output schema (written to `OUTPUT`)

```json
{
  "cluster": "<context>",
  "sub_skill": "app_health",
  "generated_at": "<ISO-8601 UTC>",
  "findings": [
    {
      "priority": "P2",
      "object": "<application-name>",
      "kind": "Application",
      "reason": "...",
      "evidence": "...",
      "remediation": "..."
    }
  ],
  "counts": {"P0": 0, "P1": 0, "P2": 3, "P3": 1}
}
```

`P0` and `P1` are always `0` in this sub-skill's output — this check only ever
classifies `P2`/`P3` findings by design (controller and appset-render issues are owned
by the other two sub-skills).
