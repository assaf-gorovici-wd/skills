# Alpaca Publisher & Rotation Mechanics

> **Sources**: [Dynamic Certificate Reload and Rotation (SPD)](https://confluence.workday.com/pages/viewpage.action?pageId=4291330776), [Monitoring Alpaca Publisher Secrets](https://confluence.workday.com/pages/viewpage.action?pageId=4188470929), [Alpaca Publisher Uptake Guide](https://confluence.workday.com/pages/viewpage.action?pageId=1665803670)

---

## Two-Layer Architecture

Understanding rotation requires knowing that **two independent layers** are involved. People often conflate them.

```
┌─────────────────────────────────────────────────────────────┐
│  LAYER 1: Alpaca Publisher  (Workday SPPR — external)       │
│                                                             │
│  • Generates new leaf certs weekly (Sunday 00:00 UTC)       │
│  • Writes fresh cert data to the SAME AWS Secrets ARNs      │
│  • Leaf cert default validity: 15 days (max 31 days)        │
│  • Truststore roots renewed twice/year: Jul 1 and Nov 1     │
└─────────────────────┬───────────────────────────────────────┘
                      │ writes new cert VALUE to same ARN path
                      ▼
┌─────────────────────────────────────────────────────────────┐
│  AWS Secrets Manager                                        │
│  ARN: .../dev/0000/brain/alpaca/keystore-1n5f4R  ← fixed   │
│  ARN: .../dev/0000/brain/alpaca/truststore-VbTuFa ← fixed  │
│                                                             │
│  Value: [updated weekly with new cert material]             │
└─────────────────────┬───────────────────────────────────────┘
                      │ fetched at startup + every rotation.duration
                      ▼
┌─────────────────────────────────────────────────────────────┐
│  LAYER 2: Dovah Sidecar  (runs in your pod)                 │
│                                                             │
│  • Reads the ARNs at startup                                │
│  • Re-reads the SAME ARNs every rotation.duration           │
│  • Loads fresh cert into in-memory keystore                 │
│  • No restart required                                      │
└─────────────────────────────────────────────────────────────┘
```

---

## Rotation Schedule

| Who | What | When |
|-----|------|------|
| **Alpaca Publisher** (SPPR) | Writes new leaf certificates to your secret ARN | Every Sunday at 00:00 UTC |
| **Alpaca Publisher** (SPPR) | Updates truststore roots | Jul 1 and Nov 1 each year |
| **Dovah Sidecar** | Re-reads secrets from the same ARNs | Every `rotation.duration` (HiredScore: `4h`; WD default: `1d`) |

> **Safety margin**: Leaf certs are valid for 15 days. Alpaca Publisher renews them every 7 days. The sidecar re-fetches every 4h (HiredScore config). Worst-case gap before a renewed cert is picked up: ~4h after Alpaca Publisher refreshes. Since validity is 15 days, there is ample buffer even if re-fetch is delayed.

---

## Do the ARNs Change? No.

**The ARN is a fixed pointer. Only the secret's VALUE changes.**

Alpaca Publisher writes new certificate material to the **exact same ARN path** every week. The path never changes:

```
arn:aws:secretsmanager:us-west-2:703671905811:secret:dev/0000/brain/alpaca/keystore-1n5f4R
```

What changes inside AWS Secrets Manager:
- The certificate content (new private key + new leaf cert in the chain)
- The `LastChangedDate` / `LastAccessedDate` timestamp on the secret
- The leaf cert's serial number and `not-after` validity date

### Cert Chain Structure

A keystore secret contains **4 certificates**:

| Position | Type | Validity | Changes on renewal? |
|----------|------|----------|----------------------|
| `cert[0]` | Leaf cert | 15 days from renewal date | **Yes — every Sunday** |
| `cert[1]` | Intermediate CA | ~2 years | No |
| `cert[2]` | Intermediate CA | ~3 years | No |
| `cert[3]` | Root CA | ~8–10 years | No (Jul 1 / Nov 1 only) |

---

## What Happens During Rotation (Sidecar Side)

Per the Confluence CLM docs:
1. Certificates are fetched from Secrets Manager **at sidecar startup**
2. A rotation scheduler **re-fetches at the configured interval** (`rotation.duration`)
3. If a certificate is **already expired**, rotation triggers **immediately** regardless of schedule
4. The new cert loads into the in-memory keystore — **no service restart required**

---

## Verifying Rotation is Working

### Option 1 — `service_cert_expiry_millis` metric

After a rotation, the `cert_serial_number` label changes. You can track this in Grafana/Pharos:

```
service_cert_expiry_millis{cert_serial_number="<new-serial>",cert_subject="wd.com"} 1209600000
```

`1209600000` = 14 days in milliseconds. A freshly rotated cert will typically show ~14 days remaining.

### Option 2 — Check `LastChangedDate` in AWS

```bash
aws secretsmanager describe-secret \
  --secret-id "dev/0000/brain/alpaca/keystore-1n5f4R" \
  --region us-west-2 \
  --query '{LastChanged: LastChangedDate, LastAccessed: LastAccessedDate}'
```

If `LastChanged` is more than 10 days ago, Alpaca Publisher may have missed its renewal run.

### Option 3 — Inspect cert content directly

```bash
aws secretsmanager get-secret-value \
  --secret-id "dev/0000/brain/alpaca/keystore-1n5f4R" \
  --region us-west-2 \
  --query 'SecretString' --output text | \
  python3 -c "
import sys, json, base64
from cryptography import x509
from cryptography.hazmat.backends import default_backend
data = json.loads(sys.stdin.read())
# inspect PEM or JKS depending on secret format
print(data.keys())
"
```

---

## What Can Go Wrong

Alpaca Publisher is an **external SPPR-managed process**. If it misses its weekly renewal:
- Leaf certs eventually expire (~15 days after the last successful renewal)
- The sidecar continues trying to load the expired cert from the same ARN
- JWT creation fails → inbound/outbound authentication breaks → service outage

**Past incidents** (from Confluence): Alpaca Publisher has silently skipped renewal in FedRAMP environments for 2–6 weeks before detection, causing complete service degradation. After these incidents, SPPR added Slack notifications to `#sppr-external-ap-monitoring`.

### CA Partitions (fault boundaries)

Alpaca Publisher runs per CA partition. A failure in one does not affect others:

| Partition | Environments |
|-----------|-------------|
| `internal` | PlatSec dev and testing |
| `eng` | Workday dev and SVT |
| `fedramp-cust` | FedRAMP |
| `il4-east` | US GovCloud |
| `prod` | All other customer-facing environments |

---

## Support & Escalation

| Channel | Use for |
|---------|---------|
| **`#clm-office-hours`** (Slack) | General rotation questions, exception requests |
| **SPPR team** | Alpaca Publisher renewal failures, force-rotation requests |
| **`#sppr-external-ap-monitoring`** | Automated renewal run notifications (SPPR-internal) |
| Office hours | Every Wednesday 4:00–4:45 PM IST / 8:00–8:45 AM PT |
