# CLM Onboarding (W7)

Certificate Lifecycle Management. **Mandatory** for every Alpaca-enabled service so its cert
expiry is monitored and alerts route to the owning team.

Sources: [CLM - Onboard service](https://confluence.workday.com/display/HSINFRA/CLM+-+Onboard+service)
and the [Alpaca End-to-End runbook](https://confluence.workday.com/pages/viewpage.action?pageId=4451441681)
(stages 1.4 / 1.5).

## The one rule: 1:1 service naming

The service name must be **identical across Pharos, PagerDuty, and Backstage**. Pick the name
once and reuse it verbatim — alert routing breaks if they diverge. Hand this exact name to
platform-cloud when requesting PagerDuty + Backstage below.

## 1. Pharos (monitoring) — developer

The Dovah sidecar (track step W6) must expose **`service_cert_expiry_millis`** — the
`dovah-sidecar` skill covers the metric itself, and `pharos-metrics` covers how it is scraped
and ingested into Pharos (dedicated `*-dovah` scrape, `wd_*` labels, Venice/PrivateLink). Not
restated here.

Verify the metric is flowing (swap `wd_service`):

```
service_cert_expiry_millis{wd_owner="hiredscore", wd_service="<service>"}
```

in Grafana `https://grafana.produs.us.wdpharos.io/explore`. Design:
[Dovah Sidecar Metrics to Pharos - Executive Summary](https://confluence.workday.com/pages/viewpage.action?pageId=4354757900).

## 2. PagerDuty + Backstage — platform-cloud team

Per the [Alpaca End-to-End runbook](https://confluence.workday.com/pages/viewpage.action?pageId=4451441681)
(stages 1.4 / 1.5), **the platform-cloud team creates the PagerDuty service and registers /
links the Backstage component.** Request it in **`#hs-ask-platform-cloud`** and provide:

- the **1:1 service name** (same as Pharos),
- the **owner team**, the **GitHub repo** (`HiredScore/<repo>`), and the **threat model** link.

Platform-cloud creates the PagerDuty service, returns the **PagerDuty Service ID**, and sets it
on the Backstage component (the PagerDuty ID field links the component to its service / alerts).

### PagerDuty access (for the platform-cloud operator doing the registration)

There is **no separate AD/Okta group** to join and **no separate PagerDuty credentials** — access
*is* the **ServiceNow "PagerDuty Access"** request, and sign-in is Okta SSO:

1. In **ServiceNow**, search for and open the **"PagerDuty Access"** service (also reachable via
   the Okta / ServiceHub portal).
2. Submit the request: **Add Access**, Environment **Production**, business justification
   **"I am a Responder or Stakeholder."** Wait for approval.
3. Sign in to [workday.pagerduty.com](https://workday.pagerduty.com) with your Workday credentials
   via **Okta SSO**.
4. To rehearse without touching prod, use the sandbox
   [workday-pt-dev.pagerduty.com](https://workday-pt-dev.pagerduty.com)
   ([PagerDuty Sandbox Environment](https://confluence.workday.com/display/PAGERDUTY/PagerDuty+Sandbox+Environment)).

> **No PagerDuty tile in Okta?** You don't have access yet — request it via the ServiceNow
> "PagerDuty Access" service (step 1), then retry.

Process: [Request PagerDuty Access](https://confluence.workday.com/display/PAGERDUTY/Request+PagerDuty+Access).
Support: [#pagerduty-support](https://workday.enterprise.slack.com/archives/C05PQNR6AA2) /
[PagerDuty Support Portal](https://jira2.workday.com/servicedesk/customer/portal/30).

The full service-creation checklist (technical service name = catalog `wd_service`, role-based
schedules, ≥2-level escalation, alert severity) is in
[Pagerduty Team Onboarding](https://confluence.workday.com/display/PAGERDUTY/Pagerduty+Team+Onboarding)
— and is being captured in a dedicated **platform-cloud** registration skill.

## Definition of done

- `service_cert_expiry_millis` visible in Pharos for `wd_service=<service>` (developer-verified).
- PagerDuty service created by platform-cloud with the matching name; Service ID known.
- Backstage component registered by platform-cloud with the PagerDuty Service ID wired in.

Related: [CLM Alert Runbook](https://confluence.workday.com/display/SPD/CLM+Alert+Runbook+-+Certificate+Expiration+Response+Guide),
[Exposing Leaf Certificate Expiration Metrics](https://confluence.workday.com/display/SPD/Exposing+Leaf+Certificate+Expiration+Metrics),
[Cloud Platform Backstage Overview](https://confluence.workday.com/display/PUBCLD/Cloud+Platform+Backstage+Overview).
