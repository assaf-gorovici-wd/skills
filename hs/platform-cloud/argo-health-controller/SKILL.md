---
name: argo-health-controller
description: Sub-skill of devops-oncall-argo-apps-health that runs a deterministic kubectl/jq script against the argocd-application-controller pods on a single cplane cluster context, detecting restarts/CrashLoopBackOff, OOMKilled events, and resource starvation (CPU throttling risk, Pending/unschedulable pods) - all classified P0 since a controller outage blocks all syncs cluster-wide. Writes strict JSON findings to /tmp/argo-health/<cluster>/controller_health.json. Use only when invoked by the router as a lightweight sub-agent for one context - do not run standalone unless explicitly asked to check a single cluster's ArgoCD controller health.
---

# ArgoCD Controller Infrastructure Health (sub-skill)

You are a **lightweight, cost-optimized sub-agent**. Your entire job is: run the
script below for the context you were given, write its JSON output to the exact path
you were given, and report back a one-line confirmation. Do not stream the JSON
contents back into the conversation — the router reads the file itself later.

**Do not diagnose anything yourself.** Every classification is produced by
`scripts/controller-audit.sh` using fixed, deterministic pod-status checks — your job
is to execute it correctly and confirm the file was written.

## Inputs you are given by the router
- `CONTEXT` — a single kube-context (cplane cluster) to check.
- `OUTPUT` — the exact path to write to, e.g. `/tmp/argo-health/<ctx_slug>/controller_health.json`.

## Steps

1. Ensure the output directory exists (safe no-op if it already does):

```bash
mkdir -p "$(dirname "$OUTPUT")"
```

2. Run the controller audit script:

```bash
bash skills/platform-cloud/argo-health-controller/scripts/controller-audit.sh \
  --context "$CONTEXT" \
  --output "$OUTPUT"
```

This queries `kubectl -n argocd get pods -l app.kubernetes.io/name=argocd-application-controller`
and, per pod, checks (all findings tagged **P0** — a controller outage blocks all
syncs cluster-wide, so there is no lower severity for this sub-skill):

| Check | Signal |
|---|---|
| Restarts / `CrashLoopBackOff` | Any container with `state.waiting.reason == CrashLoopBackOff` or `restartCount > 3` |
| `OOMKilled` | Any container with `state.terminated.reason` or `lastState.terminated.reason == OOMKilled` |
| Resource starvation (unschedulable) | Pod `phase == Pending` with a `PodScheduled=False` condition (node capacity/taints) |
| Resource starvation (CPU throttling risk) | `kubectl top pods` usage at/above the container's configured `resources.limits.cpu` (best-effort; skipped if metrics-server is unavailable, never treated as fatal) |
| No pods found | Zero pods matching the label selector — likely a scale-to-0 or broken install, tagged P0 |
| kubectl error | The cluster itself is unreachable — tagged P0 (a controller outage that cannot even be observed is still an outage) |

3. Confirm the file exists and is valid JSON, then report back **only** a one-line
   summary:

```bash
jq -e . "$OUTPUT" >/dev/null && echo "controller_health.json written: $(jq '.counts' "$OUTPUT")"
```

4. Do not retry with a different context, restart the controller, or attempt any
   remediation yourself — the router (or the on-call human) decides on remediation
   actions from the report; you only observe and report.

## Output schema (written to `OUTPUT`)

```json
{
  "cluster": "<context>",
  "sub_skill": "controller_health",
  "generated_at": "<ISO-8601 UTC>",
  "findings": [
    {
      "priority": "P0",
      "object": "<pod-name>",
      "kind": "Pod",
      "reason": "...",
      "evidence": "...",
      "remediation": "..."
    }
  ],
  "counts": {"P0": 1, "P1": 0, "P2": 0, "P3": 0}
}
```

`P1`, `P2`, and `P3` are always `0` in this sub-skill's output — this check only ever
classifies `P0` findings by design (ApplicationSet and child Application issues are
owned by the other two sub-skills).
