# Design review — team learnings

Pitfalls and lessons from past design reviews. The **design-review** skill reads this file on every review.

- Each learning has a stable ID (`L1`, `L2`, …) cited in review output.
- Reviewers decide applicability by **tags**, **scope**, and content — not every learning applies to every design.
- Add entries via PR after a review retrospective or when the user asks to capture a lesson. Do not duplicate; extend an existing `L<n>` instead.

---

## Entry template

Copy this block when adding a new learning (assign the next `L<n>` ID):

```markdown
### L<n>: [Short title]

| Field | Value |
|-------|-------|
| **Tags** | e.g. security, credentials, rollout, data-model, observability |
| **Scope** | When this applies — services, patterns, or design areas |
| **Added** | YYYY-MM-DD |
| **Source** | Optional — ticket, review, or incident (no customer secrets) |

**Check in future designs:** What reviewers should verify is addressed.

**Context:** One or two sentences on why this matters (what was missed or what went wrong).
```

---

## Learnings

### L1: Expiration and rotation for credentials and time-bound assets

| Field | Value |
|-------|-------|
| **Tags** | security, credentials, certificates, rotation, operability |
| **Scope** | Any design that stores, references, or depends on something with a finite lifetime |
| **Added** | 2026-06-02 |
| **Source** | Team design-review retrospective |

**Check in future designs:**

- Inventory every expiring asset: TLS/service certificates, API keys, OAuth/refresh tokens, JWT signing keys, passwords, AWS Secrets Manager values, license keys, feature-flag TTLs, cache/session TTLs, and vendor credentials.
- State **who rotates** (human, sidecar, publisher, cron, cloud provider) and **how often** — aligned with the vendor or org policy (e.g. 2-year password expiry, 90-day cert renewal).
- Describe **rotation without downtime**: dual-key/certificate overlap, hot reload vs restart, secret ARN fixed with value swap, consumer re-fetch interval.
- Cover **detection before expiry**: metrics/alerts (e.g. `service_cert_expiry_millis`, days-until-expiry), runbooks, and ownership for renewal.
- Cover **failure modes**: what happens when something expires mid-flight, during deploy, or while a long-running job holds stale credentials.
- Confirm **rollback and bootstrap**: new environments and disaster recovery must be able to obtain valid credentials without manual heroics.

**Context:** Designs often assume credentials and certificates are static. Production incidents and last-minute renewals happen when expiry, rotation cadence, and alert lead time are not designed in upfront.
