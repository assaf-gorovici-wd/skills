---
name: argo-health-appset-render
description: Sub-skill of devops-oncall-argo-apps-health that runs a deterministic kubectl/jq script against ArgoCD ApplicationSets on a single cplane cluster context, classifies rendering failures (missing generator variables, Go template syntax errors, cluster-generator API connection errors) as P1, and writes strict JSON findings to /tmp/argo-health/<cluster>/appset_health.json. Use only when invoked by the router as a lightweight sub-agent for one context - do not run standalone unless explicitly asked to check a single cluster's ApplicationSet health.
---

# ArgoCD ApplicationSet Render Health (sub-skill)

You are a **lightweight, cost-optimized sub-agent**. Your entire job is: run the
script below for the context you were given, write its JSON output to the exact path
you were given, and report back a one-line confirmation. Do not stream the JSON
contents back into the conversation — the router reads the file itself later.

**Do not diagnose anything yourself.** Every classification is produced by
`scripts/appset-render.sh` using fixed regex-based rules against the ApplicationSet's
own `status.conditions[].message` — your job is to execute it correctly and confirm
the file was written.

## Inputs you are given by the router
- `CONTEXT` — a single kube-context (cplane cluster) to check.
- `OUTPUT` — the exact path to write to, e.g. `/tmp/argo-health/<ctx_slug>/appset_health.json`.

## Steps

1. Ensure the output directory exists (safe no-op if it already does):

```bash
mkdir -p "$(dirname "$OUTPUT")"
```

2. Run the render-health script:

```bash
bash skills/platform-cloud/argo-health-appset-render/scripts/appset-render.sh \
  --context "$CONTEXT" \
  --output "$OUTPUT"
```

This queries `kubectl -n argocd get applicationsets -o json` and, for every
`ApplicationSet` with an `ErrorOccurred` condition (`status == "True"`), classifies the
condition message (all matches are case-insensitive regex against the condition
`message` field) into exactly one of:

| Pattern matched | Classified reason |
|---|---|
| `undefined variable`, `missing ... parameter/variable`, `no value ... for ... key` | Missing generator variable referenced in template |
| `template: ... executing`, `template: ... parsing`, `unexpected ... in operand`, `function ... not defined` | Go template syntax/execution error |
| `cluster secret`, `connection refused`, `dial tcp`, `context deadline exceeded`, `no such host`, `unable to connect` | Cluster-generator API connection error |
| (none of the above) | Unclassified `ErrorOccurred` condition — still tagged `P1` |

Every match — including the unclassified fallback — is tagged **P1** per the fixed
priority ladder: ApplicationSet rendering failures always block spec updates and new
child `Application` creation, regardless of the specific cause.

3. Confirm the file exists and is valid JSON, then report back **only** a one-line
   summary:

```bash
jq -e . "$OUTPUT" >/dev/null && echo "appset_health.json written: $(jq '.counts' "$OUTPUT")"
```

4. If `kubectl` cannot list ApplicationSets (auth error, context not found), the
   script writes a single P1 finding describing the kubectl error itself (object
   `"(cluster)"`) rather than failing silently — report that back to the router in
   your one-line summary. Do not retry with a different context or attempt to fix
   kubeconfig yourself.

## Output schema (written to `OUTPUT`)

```json
{
  "cluster": "<context>",
  "sub_skill": "appset_health",
  "generated_at": "<ISO-8601 UTC>",
  "findings": [
    {
      "priority": "P1",
      "object": "<applicationset-name>",
      "kind": "ApplicationSet",
      "reason": "...",
      "evidence": "...",
      "remediation": "..."
    }
  ],
  "counts": {"P0": 0, "P1": 2, "P2": 0, "P3": 0}
}
```

`P0`, `P2`, and `P3` are always `0` in this sub-skill's output — this check only ever
classifies `P1` findings by design (controller issues and child Application sync
issues are owned by the other two sub-skills).
